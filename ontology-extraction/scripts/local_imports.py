"""Bounded static intra-repository import and route-handler call graph extraction.

Reads source syntax only (Python `ast`, JS/TS ESM + CommonJS + tsconfig paths, Go
module imports) without executing repository code or resolving third-party packages.
Only files participating in intra-repository imports produce `source_module` nodes,
keeping manifest-only and single-file topologies unchanged.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import quote

MAX_MODULE_NODES = 256
MAX_SYMBOL_NODES = 128
MAX_IMPORT_EDGES = 768

JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
PY_EXT = ".py"
GO_EXT = ".go"

_JS_COMMENT_OR_STR = re.compile(
    r"""(?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)"""
    r"""|(?P<block>/\*[\s\S]*?\*/)|(?P<line>//[^\n]*)"""
)
_JS_ESM_IMPORT = re.compile(
    r"""(?m)^[ \t]*(?:import|export)[ \t]+(?:type[ \t]+)?(?:(?P<clause>[^;\n'"{}*]+|\*(?:[ \t]+as[ \t]+\w+)?|\{[^}]*\}(?:[ \t]*,[ \t]*\w+)?|\w+[ \t]*,[ \t]*\{[^}]*\})[ \t]+from[ \t]+)?['"](?P<spec>[^'"\n]{1,200})['"]"""
)
_JS_CJS_PROP = re.compile(
    r"""\b(?:const|let|var)[ \t]+(?P<alias>[A-Za-z_$][\w$]*)[ \t]*=[ \t]*require\(\s*['"](?P<spec>[^'"\n]{1,200})['"]\s*\)\s*\.\s*(?P<prop>[A-Za-z_$][\w$]*)"""
)
_JS_CJS_DESTRUCT = re.compile(
    r"""\b(?:const|let|var)[ \t]+\{(?P<fields>[^}]+)\}[ \t]*=[ \t]*require\(\s*['"](?P<spec>[^'"\n]{1,200})['"]\s*\)"""
)
_JS_CJS_VAR = re.compile(
    r"""\b(?:const|let|var)[ \t]+(?P<alias>[A-Za-z_$][\w$]*)[ \t]*=[ \t]*require\(\s*['"](?P<spec>[^'"\n]{1,200})['"]\s*\)(?!\s*\.)"""
)
_JS_CJS_BARE = re.compile(
    r"""\brequire\(\s*['"](?P<spec>[^'"\n]{1,200})['"]\s*\)"""
)
_JS_EXPORT_DEF = re.compile(
    r"""(?m)^[ \t]*(?:export[ \t]+(?:default[ \t]+)?(?:async[ \t]+)?function[ \t]+(?P<fn>[A-Za-z_$][\w$]*)|export[ \t]+(?:const|let|var|class)[ \t]+(?P<val>[A-Za-z_$][\w$]*)|(?:module\.)?exports\.(?P<cjs>[A-Za-z_$][\w$]*)[ \t]*=|function[ \t]+(?P<plain>[A-Za-z_$][\w$]*)[ \t]*\()"""
)
_GO_IMPORT_SINGLE = re.compile(r"""(?m)^[ \t]*import[ \t]+(?:(?P<alias>[A-Za-z_]\w*|\.)[ \t]+)?"(?P<spec>[^"\n]+)" """)
_GO_IMPORT_BLOCK = re.compile(r"""import[ \t]*\((?P<body>[\s\S]*?)\)""")
_GO_IMPORT_LINE = re.compile(r"""^[ \t]*(?:(?P<alias>[A-Za-z_]\w*|\.)[ \t]+)?"(?P<spec>[^"\n]+)" """, re.M)


def _strip_js_comments(text: str) -> str:
    def repl(match: re.Match) -> str:
        if match.group("str") is not None:
            return match.group("str")
        raw = match.group(0)
        return "\n" * raw.count("\n")

    return _JS_COMMENT_OR_STR.sub(repl, text)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _strip_jsonc(raw: str) -> str:
    cleaned = _strip_js_comments(raw)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def _discover_python_roots(known: set[str]) -> list[str]:
    roots = {""}
    for rel in known:
        p = PurePosixPath(rel)
        if p.name in ("pyproject.toml", "setup.py", "setup.cfg"):
            parent = p.parent.as_posix()
            roots.add("" if parent == "." else parent)
        elif p.name == "__init__.py" and len(p.parts) >= 3:
            # e.g. `backend/app/__init__.py` -> `backend` is an import root for `import app...`
            top_parent = p.parts[0]
            if f"{top_parent}/__init__.py" not in known:
                roots.add(top_parent)
    return sorted(roots, key=lambda r: (len(r), r))


def _resolve_py_module(importer: str, module: str | None, level: int, py_files: set[str], py_roots: list[str]) -> str | None:
    parts = [p for p in (module or "").split(".") if p]
    if level > 0:
        imp_parts = list(PurePosixPath(importer).parent.parts)
        up = level - 1
        if up > len(imp_parts):
            return None
        base_parts = imp_parts[: len(imp_parts) - up] + parts
        if not base_parts:
            return None
        prefix = "/".join(base_parts)
        for cand in (f"{prefix}.py", f"{prefix}/__init__.py"):
            if cand in py_files and cand != importer:
                return cand
        return None

    if not parts:
        return None
    rel_mod = "/".join(parts)
    imp_top = PurePosixPath(importer).parts[0] if "/" in importer else ""
    ordered_roots = sorted(py_roots, key=lambda r: (0 if r and r == imp_top else 1, len(r), r))
    for root in ordered_roots:
        prefix = f"{root}/{rel_mod}" if root else rel_mod
        for cand in (f"{prefix}.py", f"{prefix}/__init__.py"):
            if cand in py_files and cand != importer:
                return cand
    return None


def _load_js_configs(repo: Path, skip_dirs: set[str]) -> tuple[list[tuple[str, str, list[tuple[str, str]]]], dict[str, str]]:
    """Return tsconfig path alias rules and package.json directory entrypoints."""
    ts_rules: list[tuple[str, str, list[tuple[str, str]]]] = []
    pkg_Mains: dict[str, str] = {}
    config_files: list[str] = []
    for root, dirs, files in __import__("os").walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not (Path(root) / d).is_symlink())
        for fname in sorted(files):
            if fname in ("tsconfig.json", "jsconfig.json", "package.json"):
                full = Path(root) / fname
                if not full.is_symlink() and full.stat().st_size <= 256 * 1024:
                    config_files.append(full.relative_to(repo).as_posix())
    for rel in config_files:
        name = PurePosixPath(rel).name
        if name in ("tsconfig.json", "jsconfig.json"):
            try:
                data = json.loads(_strip_jsonc((repo / rel).read_text("utf-8", "replace")))
            except (OSError, ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            opts = data.get("compilerOptions")
            if not isinstance(opts, dict):
                continue
            cfg_dir = PurePosixPath(rel).parent.as_posix()
            cfg_dir = "" if cfg_dir == "." else cfg_dir
            base_url = opts.get("baseUrl", ".")
            base_dir = posixpath.normpath(posixpath.join(cfg_dir or ".", str(base_url)))
            base_dir = "" if base_dir == "." else base_dir
            paths = opts.get("paths")
            pairs: list[tuple[str, str]] = []
            if isinstance(paths, dict):
                for pat, targets in paths.items():
                    if isinstance(pat, str) and isinstance(targets, list) and targets and isinstance(targets[0], str):
                        pairs.append((pat, targets[0]))
            ts_rules.append((cfg_dir, base_dir, pairs))
        elif name == "package.json":
            try:
                data = json.loads((repo / rel).read_text("utf-8", "replace"))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(data, dict):
                entry = data.get("module") or data.get("main")
                if isinstance(entry, str) and entry.strip():
                    pkg_dir = PurePosixPath(rel).parent.as_posix()
                    pkg_dir = "" if pkg_dir == "." else pkg_dir
                    resolved = posixpath.normpath(posixpath.join(pkg_dir or ".", entry.strip()))
                    pkg_Mains[pkg_dir] = resolved
    ts_rules.sort(key=lambda item: -len(item[0]))
    return ts_rules, pkg_Mains


def _resolve_js_candidate(base: str, js_files: set[str], pkg_mains: dict[str, str]) -> str | None:
    norm = posixpath.normpath(base)
    if norm == ".":
        norm = ""
    if norm.startswith("../") or norm == "..":
        return None
    if norm in pkg_mains:
        pkg_target = pkg_mains[norm]
        if pkg_target in js_files:
            return pkg_target
        for ext in JS_EXTS:
            if pkg_target + ext in js_files:
                return pkg_target + ext
    candidates = []
    if norm:
        candidates.append(norm)
        # TypeScript ESM often imports `./foo.js` for `./foo.ts`
        if norm.endswith((".js", ".mjs", ".cjs")):
            stem = norm.rsplit(".", 1)[0]
            candidates.extend([stem + ".ts", stem + ".tsx"])
        for ext in JS_EXTS:
            candidates.append(norm + ext)
        for ext in JS_EXTS:
            candidates.append(f"{norm}/index{ext}")
    else:
        for ext in JS_EXTS:
            candidates.append(f"index{ext}")
    for cand in candidates:
        if cand in js_files:
            return cand
    return None


def _resolve_js_spec(
    importer: str,
    spec: str,
    js_files: set[str],
    ts_rules: list[tuple[str, str, list[tuple[str, str]]]],
    pkg_mains: dict[str, str],
) -> str | None:
    if not spec or "?" in spec or "#" in spec or "\0" in spec:
        return None
    imp_dir = PurePosixPath(importer).parent.as_posix()
    imp_dir = "" if imp_dir == "." else imp_dir
    if spec.startswith("."):
        joined = posixpath.normpath(posixpath.join(imp_dir or ".", spec))
        found = _resolve_js_candidate(joined, js_files, pkg_mains)
        return found if found != importer else None

    for cfg_dir, base_dir, pairs in ts_rules:
        if cfg_dir and not (importer.startswith(cfg_dir + "/") or importer == cfg_dir):
            continue
        for pat, target_pat in pairs:
            if pat.endswith("*"):
                prefix = pat[:-1]
                if spec.startswith(prefix):
                    rest = spec[len(prefix):]
                    mapped = target_pat[:-1] + rest if target_pat.endswith("*") else target_pat
                    joined = posixpath.normpath(posixpath.join(base_dir or ".", mapped))
                    found = _resolve_js_candidate(joined, js_files, pkg_mains)
                    if found and found != importer:
                        return found
            elif spec == pat:
                joined = posixpath.normpath(posixpath.join(base_dir or ".", target_pat))
                found = _resolve_js_candidate(joined, js_files, pkg_mains)
                if found and found != importer:
                    return found
    return None


def _scan_py_symbols_and_imports(
    rel: str,
    text: str,
    py_files: set[str],
    py_roots: list[str],
    file_routes: list[dict],
) -> tuple[dict[str, tuple[int, int]], list[dict]]:
    """Return `{symbol_name: (start_line, end_line)}` and resolved intra-repo dependency records."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}, []

    defs: dict[str, tuple[int, int]] = {}
    fn_spans: list[tuple[int, int, int, set[str], set[tuple[str, str]]]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            defs[node.name] = (node.lineno, end_line)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                dec_start = min((d.lineno for d in node.decorator_list), default=node.lineno)
                names: set[str] = set()
                attrs: set[tuple[str, str]] = set()
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name):
                        names.add(sub.id)
                    elif isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name):
                        attrs.add((sub.value.id, sub.attr))
                fn_spans.append((dec_start, node.lineno, end_line, names, attrs))

    route_handlers: list[tuple[str, set[str], set[tuple[str, str]]]] = []
    for r in file_routes:
        rline = r["line"]
        matched = None
        for dec_start, fn_line, end_line, names, attrs in fn_spans:
            if dec_start <= rline <= end_line:
                matched = (r["node_id"], names, attrs)
                break
        if matched is not None:
            route_handlers.append(matched)

    # Collect imports: (local_alias, target_file, imported_symbol_or_None, import_line)
    bindings: list[tuple[str, str, str | None, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = _resolve_py_module(rel, alias.name, 0, py_files, py_roots)
                if target:
                    local = alias.asname or alias.name.split(".")[0]
                    bindings.append((local, target, None, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            base_target = _resolve_py_module(rel, node.module, node.level, py_files, py_roots)
            for alias in node.names:
                if alias.name == "*":
                    if base_target:
                        bindings.append(("*", base_target, None, node.lineno))
                    continue
                sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
                sub_target = _resolve_py_module(rel, sub_mod, node.level, py_files, py_roots)
                local = alias.asname or alias.name
                if sub_target:
                    bindings.append((local, sub_target, None, node.lineno))
                elif base_target:
                    bindings.append((local, base_target, alias.name, node.lineno))

    records: list[dict] = []
    for local, target, sym, line in bindings:
        if file_routes and route_handlers and local != "*":
            matched_any_route = False
            for route_id, names, attrs in route_handlers:
                if sym is not None:
                    if local in names:
                        records.append({
                            "source_kind": "route",
                            "source_id": route_id,
                            "importer": rel,
                            "target": target,
                            "symbol": sym,
                            "line": line,
                            "relation": "CALLS",
                        })
                        matched_any_route = True
                else:
                    called_syms = sorted({attr for base, attr in attrs if base == local})
                    if called_syms:
                        for csym in called_syms:
                            records.append({
                                "source_kind": "route",
                                "source_id": route_id,
                                "importer": rel,
                                "target": target,
                                "symbol": csym,
                                "line": line,
                                "relation": "CALLS",
                            })
                        matched_any_route = True
                    elif local in names:
                        records.append({
                            "source_kind": "route",
                            "source_id": route_id,
                            "importer": rel,
                            "target": target,
                            "symbol": None,
                            "line": line,
                            "relation": "CALLS",
                        })
                        matched_any_route = True
            if not matched_any_route:
                records.append({
                    "source_kind": "module",
                    "importer": rel,
                    "target": target,
                    "symbol": sym,
                    "line": line,
                    "relation": "DEPENDS_ON",
                })
        else:
            records.append({
                "source_kind": "module",
                "importer": rel,
                "target": target,
                "symbol": sym,
                "line": line,
                "relation": "DEPENDS_ON",
            })
    return defs, records


def _scan_js_symbols_and_imports(
    rel: str,
    text: str,
    js_files: set[str],
    ts_rules: list[tuple[str, str, list[tuple[str, str]]]],
    pkg_mains: dict[str, str],
    file_routes: list[dict],
) -> tuple[dict[str, tuple[int, int]], list[dict]]:
    cleaned = _strip_js_comments(text)
    defs: dict[str, tuple[int, int]] = {}
    def_matches = list(_JS_EXPORT_DEF.finditer(cleaned))
    total_lines = cleaned.count("\n") + 1
    for idx, m in enumerate(def_matches):
        sym = m.group("fn") or m.group("val") or m.group("cjs") or m.group("plain")
        if not sym:
            continue
        start_ln = _line_of(cleaned, m.start())
        next_ln = _line_of(cleaned, def_matches[idx + 1].start()) - 1 if idx + 1 < len(def_matches) else total_lines
        defs.setdefault(sym, (start_ln, max(start_ln, min(next_ln, start_ln + 80))))

    bindings: list[tuple[str | None, str, str | None, int]] = []
    seen_offsets: set[int] = set()

    for m in _JS_ESM_IMPORT.finditer(cleaned):
        target = _resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if not target:
            continue
        ln = _line_of(cleaned, m.start())
        clause = (m.group("clause") or "").strip()
        if not clause:
            bindings.append((None, target, None, ln))
            continue
        if "{" in clause and "}" in clause:
            brace_inner = clause[clause.find("{") + 1: clause.rfind("}")]
            for part in brace_inner.split(","):
                part = part.strip()
                if not part:
                    continue
                if part.startswith("type "):
                    part = part[5:].strip()
                if " as " in part:
                    orig, alias = [x.strip() for x in part.split(" as ", 1)]
                else:
                    orig = alias = part
                if orig and alias:
                    bindings.append((alias, target, orig, ln))
            before = clause[:clause.find("{")].strip().rstrip(",").strip()
            if before and before.isidentifier():
                bindings.append((before, target, None, ln))
        elif clause.startswith("* as "):
            alias = clause[5:].strip()
            if alias:
                bindings.append((alias, target, None, ln))
        else:
            alias = clause.split(",")[0].strip()
            if alias:
                bindings.append((alias, target, None, ln))

    for m in _JS_CJS_PROP.finditer(cleaned):
        seen_offsets.add(m.start("spec"))
        target = _resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if target:
            bindings.append((m.group("alias"), target, m.group("prop"), _line_of(cleaned, m.start())))

    for m in _JS_CJS_DESTRUCT.finditer(cleaned):
        seen_offsets.add(m.start("spec"))
        target = _resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if not target:
            continue
        ln = _line_of(cleaned, m.start())
        for part in m.group("fields").split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                orig, alias = [x.strip().split("=")[0].strip() for x in part.split(":", 1)]
            else:
                orig = alias = part.split("=")[0].strip()
            if orig and alias:
                bindings.append((alias, target, orig, ln))

    for m in _JS_CJS_VAR.finditer(cleaned):
        if m.start("spec") in seen_offsets:
            continue
        seen_offsets.add(m.start("spec"))
        target = _resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if target:
            bindings.append((m.group("alias"), target, None, _line_of(cleaned, m.start())))

    for m in _JS_CJS_BARE.finditer(cleaned):
        if m.start("spec") in seen_offsets:
            continue
        target = _resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if target:
            bindings.append((None, target, None, _line_of(cleaned, m.start())))

    lines = cleaned.splitlines()
    ordered_routes = sorted(file_routes, key=lambda r: r["line"])
    route_slices: list[tuple[str, str]] = []
    for idx, r in enumerate(ordered_routes):
        start_i = max(0, r["line"] - 1)
        end_i = ordered_routes[idx + 1]["line"] - 1 if idx + 1 < len(ordered_routes) else len(lines)
        route_slices.append((r["node_id"], "\n".join(lines[start_i:max(start_i + 1, end_i)])))

    records: list[dict] = []
    for alias, target, sym, ln in bindings:
        # Also detect `alias.methodName` references across the file when imported as a module object
        used_props: list[str] = []
        if alias and sym is None:
            used_props = sorted(set(re.findall(rf"\b{re.escape(alias)}\s*\.\s*([A-Za-z_$][\w$]*)", cleaned)))

        if route_slices and alias:
            pat = re.compile(rf"\b{re.escape(alias)}\b")
            matched_route = False
            for route_id, body in route_slices:
                if pat.search(body):
                    r_props = sorted(set(re.findall(rf"\b{re.escape(alias)}\s*\.\s*([A-Za-z_$][\w$]*)", body))) if sym is None else [sym]
                    if r_props:
                        for p in r_props:
                            records.append({
                                "source_kind": "route",
                                "source_id": route_id,
                                "importer": rel,
                                "target": target,
                                "symbol": p,
                                "line": ln,
                                "relation": "CALLS",
                            })
                    else:
                        records.append({
                            "source_kind": "route",
                            "source_id": route_id,
                            "importer": rel,
                            "target": target,
                            "symbol": None,
                            "line": ln,
                            "relation": "CALLS",
                        })
                    matched_route = True
            if matched_route:
                continue

        if sym is not None:
            records.append({
                "source_kind": "module",
                "importer": rel,
                "target": target,
                "symbol": sym,
                "line": ln,
                "relation": "DEPENDS_ON",
            })
        elif used_props:
            for p in used_props[:8]:
                records.append({
                    "source_kind": "module",
                    "importer": rel,
                    "target": target,
                    "symbol": p,
                    "line": ln,
                    "relation": "DEPENDS_ON",
                })
        else:
            records.append({
                "source_kind": "module",
                "importer": rel,
                "target": target,
                "symbol": None,
                "line": ln,
                "relation": "DEPENDS_ON",
            })
    return defs, records


def attach_local_imports(
    repo: Path,
    chosen_files: list[str],
    nodes: list[dict],
    edges: list[dict],
    evidence: list[dict],
    ids: set[str],
    evidence_ids: set[str],
    digests: dict[str, str],
    owner_fn,
) -> dict[str, int]:
    """Attach `source_module` nodes and `CALLS` / `DEPENDS_ON` edges for intra-repo imports."""
    py_files = {r for r in chosen_files if r.endswith(PY_EXT)}
    js_files = {r for r in chosen_files if r.endswith(JS_EXTS)}
    if not py_files and not js_files:
        return {"source_modules_added": 0, "import_edges_added": 0}

    ev_path = {e["id"]: e.get("path") for e in evidence}
    routes_by_file: dict[str, list[dict]] = {}
    for n in nodes:
        if n.get("kind") == "api_route":
            p = ev_path.get(n.get("evidence_id"))
            if isinstance(p, str) and isinstance(n.get("source_line"), int):
                routes_by_file.setdefault(p, []).append({
                    "node_id": n["id"],
                    "line": n["source_line"],
                    "label": n.get("label", ""),
                })

    skip_dirs = {".git", ".hg", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", "target",
                 "vendor", ".next", ".nuxt", ".tox", ".mypy_cache", "site-packages", "bower_components", ".cache",
                 "coverage", "__snapshots__", "testdata", "fixtures", ".turbo", ".svelte-kit", "out"}
    py_roots = _discover_python_roots(set(chosen_files)) if py_files else []
    ts_rules, pkg_mains = _load_js_configs(repo, skip_dirs) if js_files else ([], {})

    all_defs: dict[str, dict[str, tuple[int, int]]] = {}
    all_records: list[dict] = []

    for rel in sorted(py_files | js_files):
        try:
            text = (repo / rel).read_text("utf-8", "replace")
        except OSError:
            continue
        f_routes = routes_by_file.get(rel, [])
        if rel in py_files:
            defs, recs = _scan_py_symbols_and_imports(rel, text, py_files, py_roots, f_routes)
        else:
            defs, recs = _scan_js_symbols_and_imports(rel, text, js_files, ts_rules, pkg_mains, f_routes)
        if defs:
            all_defs[rel] = defs
        all_records.extend(recs)

    if not all_records:
        return {"source_modules_added": 0, "import_edges_added": 0}

    module_budget = MAX_MODULE_NODES
    symbol_budget = MAX_SYMBOL_NODES
    edge_budget = MAX_IMPORT_EDGES
    modules_added = 0
    edges_added = 0
    seen_edges: set[tuple[str, str, str]] = set()

    def ensure_evidence(rel: str, tag: str, line: int | None = None) -> str:
        if rel not in digests:
            digests[rel] = hashlib.sha256((repo / rel).read_bytes()).hexdigest()
        ev_id = hashlib.sha256(f"{rel}\0{line or 0}\0{tag}".encode()).hexdigest()
        if ev_id not in evidence_ids:
            evidence_ids.add(ev_id)
            evidence.append({
                "id": ev_id,
                "path": rel,
                "sha256": digests[rel],
                "source_kind": "CODE_SYNTAX_EXTRACTED",
                "authenticity": "UNVERIFIED",
            })
        return ev_id

    def ensure_module(rel: str) -> str | None:
        nonlocal module_budget, modules_added
        mod_id = f"discovery:source_module:{quote(rel, safe='/-._~')}"
        if mod_id in ids:
            return mod_id
        if module_budget <= 0 or len(mod_id) > 1024:
            return None
        ev_id = ensure_evidence(rel, f"source_module:{rel}")
        ids.add(mod_id)
        module_budget -= 1
        modules_added += 1
        nodes.append({
            "id": mod_id,
            "kind": "source_module",
            "label": rel,
            "state": "SOURCE_SYNTAX_CANDIDATE",
            "evidence_id": ev_id,
        })
        parent = owner_fn(rel)
        dec_key = (parent, mod_id, "DECLARES")
        if dec_key not in seen_edges:
            seen_edges.add(dec_key)
            edges.append({
                "source": parent,
                "target": mod_id,
                "relation": "DECLARES",
                "evidence_id": ev_id,
                "state": "SOURCE_SYNTAX_CANDIDATE",
            })
        return mod_id

    def ensure_symbol(target_rel: str, sym: str) -> str | None:
        nonlocal symbol_budget
        span = all_defs.get(target_rel, {}).get(sym)
        if span is None:
            return None
        mod_id = ensure_module(target_rel)
        if mod_id is None:
            return None
        sym_id = f"discovery:source_module:{quote(target_rel, safe='/-._~')}:{quote(sym, safe='-._~')}"
        if sym_id in ids:
            return sym_id
        if symbol_budget <= 0 or len(sym_id) > 1024:
            return None
        start_ln, end_ln = span
        ev_id = ensure_evidence(target_rel, f"source_symbol:{target_rel}:{sym}", start_ln)
        ids.add(sym_id)
        symbol_budget -= 1
        nodes.append({
            "id": sym_id,
            "kind": "source_module",
            "label": f"{target_rel}::{sym}",
            "state": "SOURCE_SYNTAX_CANDIDATE",
            "evidence_id": ev_id,
            "source_line": start_ln,
            "source_end_line": end_ln,
        })
        dec_key = (mod_id, sym_id, "DECLARES")
        if dec_key not in seen_edges:
            seen_edges.add(dec_key)
            edges.append({
                "source": mod_id,
                "target": sym_id,
                "relation": "DECLARES",
                "evidence_id": ev_id,
                "state": "SOURCE_SYNTAX_CANDIDATE",
                "source_line": start_ln,
            })
        return sym_id

    def add_rel(src: str, dst: str, relation: str, importer_rel: str, line: int) -> None:
        nonlocal edge_budget, edges_added
        if edge_budget <= 0 or src == dst:
            return
        key = (src, dst, relation)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edge_budget -= 1
        edges_added += 1
        ev_id = ensure_evidence(importer_rel, f"import:{src}->{dst}:{relation}", line)
        edges.append({
            "source": src,
            "target": dst,
            "relation": relation,
            "evidence_id": ev_id,
            "state": "SOURCE_SYNTAX_CANDIDATE",
            "source_line": line,
        })

    for rec in all_records:
        if edge_budget <= 0:
            break
        target_rel = rec["target"]
        importer_rel = rec["importer"]
        target_mod_id = ensure_module(target_rel)
        if target_mod_id is None:
            continue

        if rec["source_kind"] == "route":
            src_id = rec["source_id"]
        else:
            src_mod = ensure_module(importer_rel)
            if src_mod is None:
                continue
            src_id = src_mod

        sym = rec.get("symbol")
        sym_id = ensure_symbol(target_rel, sym) if sym else None
        if sym_id is not None:
            add_rel(src_id, sym_id, "CALLS" if rec["source_kind"] == "route" else rec["relation"],
                    importer_rel, rec["line"])
        add_rel(src_id, target_mod_id, rec["relation"], importer_rel, rec["line"])

    return {"source_modules_added": modules_added, "import_edges_added": edges_added}

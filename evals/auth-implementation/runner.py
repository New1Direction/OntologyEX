#!/usr/bin/env python3
"""Logged source, edit, and check tools for the OntologyEX implementation pilot.

The wrapper restricts its own operations. Fresh agents additionally follow an
instruction-only boundary; this is not an OS sandbox or a full host audit.
"""
from __future__ import annotations

import argparse
import difflib
import fcntl
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

PACKAGE = Path(__file__).resolve().parent
KIT = PACKAGE.parents[1]
ROOT = PACKAGE  # Replaced by configure() before a run.
BASE = ROOT / "source"
PYTHON = Path(sys.executable)
sys.path.insert(0, str(KIT / "ontology-extraction/scripts"))
import agent_tools

MAX_OPERATIONS = 36
MAX_RESULT_CHARS = 24000
MAX_INITIAL_CHARS = 48000
MAX_CHECKS = 5
QUERY_NAMES = (
    "search_entities", "get_entity_context", "explain_relationship",
    "analyze_impact", "analyze_change", "check_answerable",
)
SKIP = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "dist", "build"}


def configure(work_dir):
    """Select one prepared, external workspace; no dependency on the caller cwd."""
    global ROOT, BASE, PYTHON
    ROOT = Path(work_dir).resolve()
    config = json.loads((ROOT / "run-config.json").read_text())
    BASE = ROOT / "source"
    PYTHON = Path(config["runtime_python"])
    if not PYTHON.is_absolute() or not PYTHON.is_file():
        raise ValueError("runtime_python must name an existing absolute interpreter path")


def utc():
    return datetime.now(timezone.utc).isoformat()


def verify_inputs():
    protocol = json.loads((ROOT / "protocol.json").read_text())
    mismatches = []
    for key, directory in (("sha256", ROOT), ("code_sha256", PACKAGE), ("kit_sha256", KIT)):
        for name, expected in protocol[key].items():
            path = directory / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                mismatches.append(key + ":" + name)
    if mismatches:
        raise RuntimeError("Frozen inputs changed: " + ", ".join(mismatches))
    from benchmark import check_source
    check_source(BASE, json.loads((ROOT / "source-manifest.json").read_text()), exact=True)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def restricted_path(repo, name, *, write=False):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("path must be relative to this candidate repository")
    path = (repo / relative).resolve()
    if not path.is_relative_to(repo.resolve()):
        raise ValueError("path is outside candidate repository")
    if any(part in SKIP for part in relative.parts) or any(part in SKIP for part in path.relative_to(repo.resolve()).parts):
        raise ValueError("path is excluded")
    if write and any(part.is_symlink() for part in (repo / relative, *(repo / relative).parents) if part.is_relative_to(repo)):
        raise ValueError("writes through symlinks are excluded")
    if write and (relative.parts[:2] != ("backend", "app") or path.suffix != ".py"):
        raise ValueError("only backend/app/**/*.py may be written")
    return path


def source_files(repo):
    return sorted(p for p in repo.rglob("*") if p.is_file()
                  and not any(x in SKIP for x in p.relative_to(repo).parts)
                  and not p.is_symlink())


def environment(repo):
    # Only synthetic local test configuration is supplied to candidate code.
    return {
        "PATH": str(PYTHON.parent) + os.pathsep + os.defpath,
        "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONPATH": str(repo / "backend") + os.pathsep + str(ROOT / "public"),
        "ONTOLOGY_CANDIDATE_ROOT": str(repo),
        "PROJECT_NAME": "OntologyEX local auth evaluation",
        "SECRET_KEY": "ontologyex-evaluation-current-key-local-only-2026",
        "DATABASE_URL": "postgresql://eval:local-test@127.0.0.1:1/eval",
        "FIRST_SUPERUSER": "eval@example.com",
        "FIRST_SUPERUSER_PASSWORD": "local-evaluation-password-only",
    }


def run_tests(repo, test_path, *, timeout=60):
    command = [str(PYTHON), "-m", "pytest", "-q", "--tb=short",
               "-p", "no:cacheprovider", str(test_path)]
    started = time.perf_counter()
    try:
        result = subprocess.run(command, cwd=repo, env=environment(repo),
                                capture_output=True, text=True, timeout=timeout)
        return {"exit_code": result.returncode, "output": result.stdout + result.stderr,
                "elapsed_seconds": round(time.perf_counter() - started, 3)}
    except subprocess.TimeoutExpired as exc:
        def decode(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else (value or "")
        return {"exit_code": None, "timed_out": True,
                "output": decode(exc.stdout) + decode(exc.stderr),
                "elapsed_seconds": round(time.perf_counter() - started, 3)}


def patch_for(repo):
    names = sorted({p.relative_to(BASE).as_posix() for p in (BASE / "backend/app").rglob("*.py")}
                   | {p.relative_to(repo).as_posix() for p in (repo / "backend/app").rglob("*.py")})
    chunks, changed = [], []
    for name in names:
        before_path, after_path = BASE / name, repo / name
        before = before_path.read_text() if before_path.exists() else ""
        after = after_path.read_text() if after_path.exists() else ""
        if before != after or before_path.exists() != after_path.exists():
            changed.append(name)
            if not before_path.exists() and after == "":
                chunks.append(f"diff --git a/{name} b/{name}\nnew file mode 100644\nindex 0000000..e69de29\n")
                continue
            if not after_path.exists() and before == "":
                chunks.append(f"diff --git a/{name} b/{name}\ndeleted file mode 100644\nindex e69de29..0000000\n")
                continue
            chunks.append(f"diff --git a/{name} b/{name}\n")
            if not before_path.exists():
                chunks.append("new file mode 100644\n")
            elif not after_path.exists():
                chunks.append("deleted file mode 100644\n")
            delta = difflib.unified_diff(
                before.splitlines(keepends=True), after.splitlines(keepends=True),
                fromfile="a/" + name if before_path.exists() else "/dev/null",
                tofile="b/" + name if after_path.exists() else "/dev/null",
            )
            for line in delta:
                chunks.append(line)
                if not line.endswith("\n"):
                    chunks.append("\n\\ No newline at end of file\n")
    return "".join(chunks), changed


def _invoke(run_id, requests):
    config = json.loads((ROOT / "run-config.json").read_text())
    assignment = config["runs"][run_id]
    task = json.loads((ROOT / "tasks-public.json").read_text())[assignment["task_id"]]
    run_dir = ROOT / "runs" / run_id
    repo = run_dir / "repo"
    if not repo.is_dir():
        raise ValueError("candidate checkout has not been prepared")
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {
        "run_id": run_id, "started_at": utc(), "start_epoch": time.time(),
        "operations": 0, "checks": 0, "returned_chars": 0, "init_chars": 0,
        "truncations": 0, "initialized": False, "submitted": False,
    }
    ontology = None
    if assignment["arm"] == "ontology":
        policy = {**agent_tools.load_policy(None), "allow_tools": list(QUERY_NAMES)}
        ontology = agent_tools.Tools(
            agent_tools.Source(None, ROOT / "context/bundle.json"), policy,
            agent_tools.Audit(run_dir / "ontology-audit.jsonl", run_id, "local-evaluation"), None)
    results = []
    for request in requests:
        op, args = request.get("op"), request.get("args", {})
        counted = False
        previous_checks = state["checks"]
        started = time.perf_counter()
        try:
            if state["submitted"]:
                raise ValueError("run already submitted")
            if op == "init":
                if state["initialized"]:
                    raise ValueError("initial context already delivered")
                result = {
                    "task": task,
                    "source_commit": config["source_commit"],
                    "max_evidence_edit_check_operations": MAX_OPERATIONS,
                    "max_check_calls": MAX_CHECKS,
                    "max_result_chars": MAX_RESULT_CHARS,
                    "tools": {
                        "list_files": {"folder": "optional repository-relative directory"},
                        "read_file": {"path": "repository-relative path", "start_line": "optional integer", "end_line": "optional integer"},
                        "search_text": {"pattern": "case-insensitive regular expression", "glob": "optional path or basename glob"},
                        "replace_text": {"path": "backend/app Python file", "old": "exact text", "new": "replacement text", "count": "optional required occurrence count, default 1"},
                        "write_file": {"path": "backend/app Python file", "content": "complete file content"},
                        "read_checks": {"path": "filename under the public check directory"},
                        "run_checks": {},
                        "submit": {"summary": "what changed", "limitations": ["remaining limits or uncertainty"]},
                    },
                    "instructions": "Implement the requested behavior in backend/app Python files. Public regression checks execute actual candidate code against synthetic local inputs. Hidden behavior checks are withheld. Use source evidence; do not claim checks were run unless run_checks returned them. Context, if supplied, describes the pinned baseline and does not automatically refresh after edits.",
                    "public_check_files": [x.name for x in (ROOT / "public").glob("*.py")],
                }
                if assignment["arm"] == "markdown":
                    result["initial_context"] = {"kind": "CURATED_STATIC_GUIDE", "text": (ROOT / "context/guide.md").read_text()}
                if ontology is not None:
                    response = ontology.call("get_entity_context", {"id": config["context_root_id"]})
                    result["initial_context"] = {"kind": "NATIVE_ONTOLOGYEX_CONTEXT", "tool": "get_entity_context", "arguments": {"id": config["context_root_id"]}, "response": response}
                    result["tools"]["query"] = {"name": "one of the available query names", "arguments": "JSON object matching its input"}
                    result["query_tools"] = [{"name": n, "description": agent_tools.TOOLS[n]["description"], "input": agent_tools.TOOLS[n]["input"]} for n in QUERY_NAMES]
                state["initialized"] = True
            elif not state["initialized"]:
                raise ValueError("call init first")
            elif op == "submit":
                if not isinstance(args.get("summary"), str) or not args["summary"].strip():
                    raise ValueError("submit needs a nonempty summary")
                patch, changed = patch_for(repo)
                (run_dir / "patch.diff").write_text(patch)
                write_json(run_dir / "answer.json", {**args, "changed_files": changed})
                state.update(submitted=True, finished_at=utc(), wall_seconds=round(time.time() - state["start_epoch"], 3))
                result = {"accepted": True, "changed_files": changed, "patch_sha256": hashlib.sha256(patch.encode()).hexdigest()}
            elif state["operations"] >= MAX_OPERATIONS:
                raise ValueError("operation budget exhausted; submit current work")
            else:
                state["operations"] += 1
                counted = True
                if op == "list_files":
                    prefix = args.get("folder", "").rstrip("/")
                    result = [x.relative_to(repo).as_posix() for x in source_files(repo)
                              if not prefix or x.relative_to(repo).as_posix().startswith(prefix + "/")]
                elif op == "read_file":
                    path = restricted_path(repo, args["path"])
                    lines = path.read_text().splitlines()
                    first = max(1, int(args.get("start_line", 1)))
                    last = min(len(lines), int(args.get("end_line", first + 199)))
                    result = "\n".join(f"{i}: {lines[i-1]}" for i in range(first, last + 1))
                elif op == "search_text":
                    pattern = re.compile(args["pattern"], re.IGNORECASE)
                    glob = args.get("glob", "*")
                    matches = []
                    for path in source_files(repo):
                        name = path.relative_to(repo).as_posix()
                        if not (fnmatch.fnmatch(name, glob) or fnmatch.fnmatch(path.name, glob)) or path.stat().st_size > 1_000_000:
                            continue
                        try:
                            for i, line in enumerate(path.read_text().splitlines(), 1):
                                if pattern.search(line):
                                    matches.append(f"{name}:{i}:{line}")
                        except UnicodeDecodeError:
                            continue
                    result = "\n".join(matches)
                elif op == "replace_text":
                    path = restricted_path(repo, args["path"], write=True)
                    original = path.read_text()
                    old, new, count = args["old"], args["new"], int(args.get("count", 1))
                    if not old or count < 1 or original.count(old) != count:
                        raise ValueError("old text occurrence count does not match; no edit made")
                    path.write_text(original.replace(old, new))
                    result = {"edited": args["path"], "replacements": count}
                elif op == "write_file":
                    path = restricted_path(repo, args["path"], write=True)
                    if len(args["content"]) > 150_000:
                        raise ValueError("file content too large")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(args["content"])
                    result = {"written": args["path"], "characters": len(args["content"])}
                elif op == "read_checks":
                    name = args["path"]
                    if Path(name).name != name or not name.endswith(".py"):
                        raise ValueError("public check filename required")
                    result = (ROOT / "public" / name).read_text()
                elif op == "run_checks":
                    if state["checks"] >= MAX_CHECKS:
                        raise ValueError("public check budget exhausted")
                    state["checks"] += 1
                    result = run_tests(repo, ROOT / "public/test_auth_smoke.py")
                    write_json(run_dir / f"public-check-{state['checks']}.json", result)
                elif op == "query" and ontology is not None and args["name"] in QUERY_NAMES:
                    result = ontology.call(args["name"], args.get("arguments", {}))
                else:
                    raise ValueError("operation unavailable")
        except Exception as exc:
            result = {"error": type(exc).__name__, "detail": str(exc)[:2000]}
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        limit = MAX_INITIAL_CHARS if op == "init" else MAX_RESULT_CHARS
        truncated = len(text) > limit
        if truncated:
            text = text[:limit - 100] + "\n[TRUNCATED: narrow the next request.]"
            state["truncations"] += 1
        if op == "init":
            state["init_chars"] += len(text)
        elif counted:
            state["returned_chars"] += len(text)
        row = {"at": utc(), "request": request, "response": text,
               "counted": counted, "returned_chars": len(text), "truncated": truncated,
               "check_executed": state["checks"] > previous_checks,
               "operation_seconds": round(time.perf_counter() - started, 6)}
        with (run_dir / "trace.jsonl").open("a") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        write_json(state_path, state)
        results.append({"op": op, "result": text, "operations_used": state["operations"],
                        "operations_left": MAX_OPERATIONS - state["operations"]})
    return results


def invoke(run_id, requests):
    verify_inputs()
    config = json.loads((ROOT / "run-config.json").read_text())
    if run_id not in config["runs"]:
        raise ValueError("unknown run")
    run_dir = ROOT / "runs" / run_id
    if not (run_dir / "repo").is_dir():
        raise ValueError("candidate checkout has not been prepared")
    with (run_dir / "runner.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            return _invoke(run_id, requests)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    parser.add_argument("--work-dir", required=True, type=Path)
    arguments = parser.parse_args()
    configure(arguments.work_dir)
    requests = json.load(sys.stdin)
    print(json.dumps(invoke(arguments.run, requests if isinstance(requests, list) else [requests]), ensure_ascii=False, indent=2))

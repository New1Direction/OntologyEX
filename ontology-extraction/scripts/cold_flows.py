#!/usr/bin/env python3
"""Cold-start end-to-end static flow tracing: Route -> Helper -> DB Table, Supplier & Auth Guard.

    python cold_flows.py --repo REPO [--markdown] [--finding KIND]

Reads a local repository without executing code, importing packages, or calling
an LLM. Combines declared routes and tables from `code_surface.py` with bounded
intra-repository call-chain resolution (up to 3 helper hops across Python and
JavaScript/TypeScript modules) to surface:

- Which database tables each route reads or mutates (`READS_TABLE`, `MUTATES_TABLE`);
- Which external supplier SDKs each route invokes (`Stripe`, `Supabase`, `SendGrid`,
  `Twilio`, `Amazon Web Services`, `OpenAI`, `Anthropic`, ...);
- Which authentication or webhook-signature guards appear on the router, route,
  middleware list, or helper chain (`AUTH_GUARD`, `SIGNATURE_GUARD`);
- High-signal candidate findings (`MONEY_PATH_CANDIDATE`, `WEBHOOK_STATE_MUTATION`,
  `UNGUARDED_MUTATION_CANDIDATE`) with exact `path:line` citations.

Every flow and finding is a static syntax candidate (`SOURCE_SYNTAX_CANDIDATE`),
never a proof of runtime reachability or authorization. Global gateways, reverse
proxies, or custom framework hooks outside static handler chains require human
confirmation. `execution_authorized` is always `False`.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path, PurePosixPath
import re

import code_surface
import local_imports
import suppliers

MAX_HOPS = 3
MAX_FLOWS = 250
MAX_FINDINGS = 200

FINDING_KINDS = (
    "MONEY_PATH_CANDIDATE",
    "WEBHOOK_STATE_MUTATION",
    "UNGUARDED_MUTATION_CANDIDATE",
)

MUTATING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Public auth-bootstrap and health paths are expected to accept unauthenticated calls.
PUBLIC_BOOTSTRAP_PATH = re.compile(
    r"(?:^|/)(?:login|log-in|signin|sign-in|signup|sign-up|register|logout|"
    r"oauth|callback|token|access-token|refresh-token|forgot-password|reset-password|"
    r"password-recovery|recover-password|verify-email|health|healthz|ready|readyz|livez|ping|metrics)(?:/|$)",
    re.I,
)
WEBHOOK_HINT = re.compile(r"webhook|stripe[-_]?hook|svix", re.I)

# Vendor SDK call signatures in Python & JS/TS source syntax:
# (regex_or_prefix, supplier_name, category)
SDK_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bstripe\s*\.\s*([A-Za-z_][\w.]*)"), "Stripe", "payments"),
    (re.compile(r"\bpaypal\s*\.\s*([A-Za-z_][\w.]*)"), "PayPal", "payments"),
    (re.compile(r"\bbraintree\s*\.\s*([A-Za-z_][\w.]*)"), "PayPal", "payments"),
    (re.compile(r"\bpaddle\s*\.\s*([A-Za-z_][\w.]*)"), "Paddle", "payments"),
    (re.compile(r"\badyen\s*\.\s*([A-Za-z_][\w.]*)"), "Adyen", "payments"),
    (re.compile(r"\brazorpay\s*\.\s*([A-Za-z_][\w.]*)"), "Razorpay", "payments"),
    (re.compile(r"\bplaid(?:Client|_client)?\s*\.\s*([A-Za-z_][\w.]*)"), "Plaid", "banking and finance data"),
    (re.compile(r"\bsupabase\s*\.\s*([A-Za-z_][\w.]*)"), "Supabase", "managed data and jobs"),
    (re.compile(r"\b(?:sendgrid|sgMail|sg)\s*\.\s*(send[A-Za-z_]*|mail\.[A-Za-z_][\w.]*)"), "SendGrid", "email and messaging"),
    (re.compile(r"\bresend\s*\.\s*(emails\.[A-Za-z_][\w.]*|Emails\.[A-Za-z_][\w.]*)"), "Resend", "email and messaging"),
    (re.compile(r"\bpostmark(?:Client|_client)?\s*\.\s*(send[A-Za-z_][\w.]*)"), "Postmark", "email and messaging"),
    (re.compile(r"\b(?:twilio|twilioClient|twilio_client)\s*\.\s*([A-Za-z_][\w.]*)"), "Twilio", "email and messaging"),
    (re.compile(r"\b(?:boto3\s*\.\s*(?:client|resource)|s3(?:Client|_client)?\s*\.\s*(?:put_object|get_object|delete_object|upload_file|send))"), "Amazon Web Services", "cloud and hosting"),
    (re.compile(r"\bnew\s+(?:PutObjectCommand|GetObjectCommand|DeleteObjectCommand|SendEmailCommand|PublishCommand)\b"), "Amazon Web Services", "cloud and hosting"),
    (re.compile(r"\bopenai\s*\.\s*([A-Za-z_][\w.]*)"), "OpenAI", "AI models"),
    (re.compile(r"\banthropic\s*\.\s*([A-Za-z_][\w.]*)"), "Anthropic", "AI models"),
    (re.compile(r"\bclerkClient\s*\.\s*([A-Za-z_][\w.]*)"), "Clerk", "identity and sign-in"),
)

PY_AUTH_NAME = re.compile(
    r"(?:get_current_(?:active_)?(?:user|superuser|admin|account|member|org|tenant)|"
    r"CurrentUser|SuperUser|AdminUser|require_(?:auth|user|admin|role|permission|api_key)|"
    r"verify_(?:token|jwt|api_key|auth|session)|login_required|permission_required|"
    r"jwt_required|auth_required|IsAuthenticated| IsAdminUser|HTTPBearer|OAuth2PasswordBearer)",
    re.I,
)
PY_SIG_NAME = re.compile(
    r"(?:construct_event|constructEvent|verify_signature|verify_webhook|"
    r"compare_digest|Webhook\.verify|svix)",
    re.I,
)

JS_AUTH_PATTERN = re.compile(
    r"\b(?:getServerSession|requireAuth|requireUser|requireAdmin|authenticate|authMiddleware|"
    r"ensureAuthenticated|isAuthenticated|verifyToken|verifyJwt|jwt\.verify|clerkMiddleware|"
    r"withAuth|currentUser\s*\(|getAuth\s*\(|auth\s*\(\s*\)|supabase\.auth\.getUser)\b"
)
JS_SIG_PATTERN = re.compile(
    r"\b(?:webhooks\.constructEvent|Webhook\.constructEvent|verifySignature|verifyWebhook|"
    r"timingSafeEqual|wh\.verify)\b"
)

PY_ORM_MUTATE_METHODS = frozenset({
    "add", "add_all", "delete", "commit", "flush", "merge",
    "create", " bulk_create", "update", "bulk_update", "update_or_create", "get_or_create",
    "insert", "upsert", "save", "destroy", "execute",
})
PY_ORM_READ_METHODS = frozenset({
    "get", "all", "first", "one", "one_or_none", "scalars", "scalar", "exec",
    "filter", "filter_by", "select", "query", "count", "exists",
})

JS_PRISMA_MUTATE = frozenset({
    "create", "createMany", "createManyAndReturn", "update", "updateMany",
    "upsert", "delete", "deleteMany",
})
JS_PRISMA_READ = frozenset({
    "findUnique", "findUniqueOrThrow", "findFirst", "findFirstOrThrow",
    "findMany", "count", "aggregate", "groupBy",
})
JS_MODEL_MUTATE = frozenset({
    "create", "insertMany", "updateOne", "updateMany", "findOneAndUpdate",
    "findByIdAndUpdate", "deleteOne", "deleteMany", "findOneAndDelete",
    "findByIdAndDelete", "save", "destroy", "upsert",
})
JS_MODEL_READ = frozenset({
    "find", "findOne", "findById", "findAll", "findAndCountAll", "count", "countDocuments",
})


def empty_report(status: str = "OK") -> dict:
    return {
        "schema_version": 1,
        "kind": "COLD_START_CODE_FLOWS",
        "status": status,
        "summary": {
            "routes_scanned": 0,
            "flows_with_effects": 0,
            "tables_touched": 0,
            "suppliers_called": 0,
            "guarded_routes": 0,
            "findings_by_kind": {k: 0 for k in FINDING_KINDS},
        },
        "flows": [],
        "findings": [],
        "semantics": "STATIC_SYNTAX_FLOW_CANDIDATES_NOT_VERIFIED_RUNTIME_OR_AUTH",
        "human_review": "REQUIRED",
        "execution_authorized": False,
    }


def _camel_to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def _singular_plural_variants(word: str) -> set[str]:
    low = word.lower()
    out = {low}
    if low.endswith("ies") and len(low) > 3:
        out.add(low[:-3] + "y")
    elif low.endswith("ses") and len(low) > 3:
        out.add(low[:-2])
    elif low.endswith("s") and not low.endswith("ss") and len(low) > 2:
        out.add(low[:-1])
    else:
        if low.endswith("y") and len(low) > 2 and low[-2] not in "aeiou":
            out.add(low[:-1] + "ies")
        elif low.endswith(("s", "x", "z", "ch", "sh")):
            out.add(low + "es")
        else:
            out.add(low + "s")
    return out


def _build_table_lookup(tables: list[dict]) -> dict[str, str]:
    """Map exact, snake_case, camelCase, and singular/plural aliases (lowercase) -> canonical table name."""
    lookup: dict[str, str] = {}
    for row in tables:
        canonical = row["name"]
        snake = _camel_to_snake(canonical)
        compact = snake.replace("_", "")
        for base in _singular_plural_variants(snake) | _singular_plural_variants(canonical.lower()) | {compact}:
            lookup.setdefault(base, canonical)
    return lookup


def _match_table(token: str, table_lookup: dict[str, str]) -> str | None:
    if not token:
        return None
    low = token.lower()
    if low in table_lookup:
        return table_lookup[low]
    snake = _camel_to_snake(token)
    if snake in table_lookup:
        return table_lookup[snake]
    return None


def _sql_effects(text: str, base_line: int, rel: str, table_lookup: dict[str, str]) -> tuple[list[dict], list[dict]]:
    reads: list[dict] = []
    mutates: list[dict] = []
    if not table_lookup:
        return reads, mutates
    for m in re.finditer(
        r"\b(?:(?P<read>SELECT\b[\s\S]{1,240}?\bFROM\s+[`\"']?(?P<rtbl>[A-Za-z_]\w*)[`\"']?)"
        r"|(?P<ins>INSERT\s+INTO\s+[`\"']?(?P<itbl>[A-Za-z_]\w*)[`\"']?)"
        r"|(?P<upd>UPDATE\s+[`\"']?(?P<utbl>[A-Za-z_]\w*)[`\"']?(?:\s+[A-Za-z_]\w*)?\s+SET\b)"
        r"|(?P<del>DELETE\s+FROM\s+[`\"']?(?P<dtbl>[A-Za-z_]\w*)[`\"']?))",
        text,
        re.I,
    ):
        raw_tbl = m.group("rtbl") or m.group("itbl") or m.group("utbl") or m.group("dtbl")
        tbl = _match_table(raw_tbl, table_lookup)
        if not tbl:
            continue
        ln = base_line + text.count("\n", 0, m.start())
        if m.group("read"):
            reads.append({"table": tbl, "path": rel, "line": ln})
        else:
            op = "INSERT" if m.group("ins") else "UPDATE" if m.group("upd") else "DELETE"
            mutates.append({"table": tbl, "operation": op, "path": rel, "line": ln})
    return reads, mutates


def _sdk_calls_in_span(
    span_text: str,
    base_line: int,
    rel: str,
    file_has_openai: bool = False,
    file_has_anthropic: bool = False,
) -> list[dict]:
    found: list[dict] = []
    seen: set[tuple[str, str, int]] = set()
    for pattern, vendor_name, category in SDK_PATTERNS:
        for m in pattern.finditer(span_text):
            op = m.group(1) if m.lastindex and m.group(1) else m.group(0).strip()
            op = re.sub(r"\s+", "", op)[:80]
            # `supabase.from(...)` is a table query; still record Supabase as a supplier call.
            ln = base_line + span_text.count("\n", 0, m.start())
            key = (vendor_name, op, ln)
            if key not in seen:
                seen.add(key)
                found.append({
                    "supplier": vendor_name,
                    "category": category,
                    "criticality": suppliers.CATEGORIES.get(category, "MEDIUM"),
                    "operation": op,
                    "path": rel,
                    "line": ln,
                })
    if file_has_openai:
        for m in re.finditer(r"\bchat\.completions\.create\b|\bresponses\.create\b|\bembeddings\.create\b", span_text):
            ln = base_line + span_text.count("\n", 0, m.start())
            key = ("OpenAI", m.group(0), ln)
            if key not in seen:
                seen.add(key)
                found.append({
                    "supplier": "OpenAI",
                    "category": "AI models",
                    "criticality": suppliers.CATEGORIES["AI models"],
                    "operation": m.group(0),
                    "path": rel,
                    "line": ln,
                })
    if file_has_anthropic:
        for m in re.finditer(r"\bmessages\.create\b|\bmessages\.stream\b", span_text):
            ln = base_line + span_text.count("\n", 0, m.start())
            key = ("Anthropic", m.group(0), ln)
            if key not in seen:
                seen.add(key)
                found.append({
                    "supplier": "Anthropic",
                    "category": "AI models",
                    "criticality": suppliers.CATEGORIES["AI models"],
                    "operation": m.group(0),
                    "path": rel,
                    "line": ln,
                })
    return found


class _FuncSummary:
    __slots__ = (
        "path", "name", "start_line", "end_line", "dec_start",
        "guards", "reads", "mutates", "suppliers", "calls",
    )

    def __init__(self, path: str, name: str, start_line: int, end_line: int, dec_start: int):
        self.path = path
        self.name = name
        self.start_line = start_line
        self.end_line = end_line
        self.dec_start = dec_start
        self.guards: list[dict] = []
        self.reads: list[dict] = []
        self.mutates: list[dict] = []
        self.suppliers: list[dict] = []
        # Outgoing intra-repo calls: list of (target_path, target_symbol, call_line)
        self.calls: list[tuple[str, str, int]] = []


def _ast_dotted_name(node: ast.AST) -> str:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _analyze_python_file(
    rel: str,
    text: str,
    py_files: set[str],
    py_roots: list[str],
    table_lookup: dict[str, str],
) -> tuple[dict[str, _FuncSummary], list[_FuncSummary], list[dict]]:
    """Return (functions_by_name, functions_in_order, file_router_guards)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}, [], []

    lines = text.splitlines()
    file_has_openai = bool(re.search(r"\b(?:from\s+openai|import\s+openai)\b", text))
    file_has_anthropic = bool(re.search(r"\b(?:from\s+anthropic|import\s+anthropic)\b", text))

    # Map local alias -> (target_file, imported_symbol_or_None)
    imports: dict[str, tuple[str, str | None]] = {}
    router_guards: list[dict] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = local_imports._resolve_py_module(rel, alias.name, 0, py_files, py_roots)
                if target:
                    local = alias.asname or alias.name.split(".")[0]
                    imports[local] = (target, None)
        elif isinstance(node, ast.ImportFrom):
            base_target = local_imports._resolve_py_module(rel, node.module, node.level, py_files, py_roots)
            for alias in node.names:
                if alias.name == "*":
                    continue
                sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
                sub_target = local_imports._resolve_py_module(rel, sub_mod, node.level, py_files, py_roots)
                local = alias.asname or alias.name
                if sub_target:
                    imports[local] = (sub_target, None)
                elif base_target:
                    imports[local] = (base_target, alias.name)
        elif isinstance(node, ast.Call):
            fn_name = _ast_dotted_name(node.func)
            if fn_name.endswith(("APIRouter", "Blueprint")):
                for kw in node.keywords:
                    if kw.arg == "dependencies":
                        src_seg = ast.get_source_segment(text, kw.value) or ""
                        for m in PY_AUTH_NAME.finditer(src_seg):
                            router_guards.append({
                                "kind": "AUTH_GUARD",
                                "mechanism": m.group(0),
                                "path": rel,
                                "line": kw.value.lineno,
                            })

    local_fn_nodes: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            local_fn_nodes.append(node)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    local_fn_nodes.append(item)

    local_fn_names = {fn.name for fn in local_fn_nodes}
    by_name: dict[str, _FuncSummary] = {}
    ordered: list[_FuncSummary] = []

    for fn in local_fn_nodes:
        end_line = getattr(fn, "end_lineno", fn.lineno) or fn.lineno
        dec_start = min((d.lineno for d in fn.decorator_list), default=fn.lineno)
        summary = _FuncSummary(rel, fn.name, fn.lineno, end_line, dec_start)
        span_text = "\n".join(lines[dec_start - 1 : end_line])

        # 1. Check decorators & parameter annotations/defaults for auth guards
        for dec in fn.decorator_list:
            dec_src = ast.get_source_segment(text, dec) or ""
            for m in PY_AUTH_NAME.finditer(dec_src):
                summary.guards.append({
                    "kind": "AUTH_GUARD",
                    "mechanism": m.group(0),
                    "path": rel,
                    "line": dec.lineno,
                })
        all_args = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
        for arg in all_args:
            ann_src = ast.get_source_segment(text, arg.annotation) if arg.annotation else ""
            if ann_src and PY_AUTH_NAME.search(ann_src):
                summary.guards.append({
                    "kind": "AUTH_GUARD",
                    "mechanism": PY_AUTH_NAME.search(ann_src).group(0),
                    "path": rel,
                    "line": arg.lineno,
                })
        for default_node in [*fn.args.defaults, *(d for d in fn.args.kw_defaults if d is not None)]:
            def_src = ast.get_source_segment(text, default_node) or ""
            if m := PY_AUTH_NAME.search(def_src):
                summary.guards.append({
                    "kind": "AUTH_GUARD",
                    "mechanism": m.group(0),
                    "path": rel,
                    "line": default_node.lineno,
                })

        # 2. Walk function body for auth/signature calls, ORM reads/writes, and intra-repo helper calls
        referenced_tables: list[tuple[str, int]] = []
        has_generic_orm_mutate: list[tuple[str, int]] = []
        has_generic_orm_read: list[tuple[str, int]] = []

        for sub in ast.walk(fn):
            if isinstance(sub, ast.Name):
                tbl = _match_table(sub.id, table_lookup)
                # Require uppercase start for bare Python symbol match so parameter `user` isn't mistaken
                # unless an ORM operation occurs; still track PascalCase model references.
                if tbl and sub.id[:1].isupper():
                    referenced_tables.append((tbl, getattr(sub, "lineno", fn.lineno)))
            elif isinstance(sub, ast.Call):
                ln = getattr(sub, "lineno", fn.lineno)
                dotted = _ast_dotted_name(sub.func)
                call_src = ast.get_source_segment(text, sub) or ""

                if m_sig := PY_SIG_NAME.search(dotted or call_src):
                    summary.guards.append({
                        "kind": "SIGNATURE_GUARD",
                        "mechanism": m_sig.group(0),
                        "path": rel,
                        "line": ln,
                    })
                elif m_auth := PY_AUTH_NAME.search(dotted):
                    summary.guards.append({
                        "kind": "AUTH_GUARD",
                        "mechanism": m_auth.group(0),
                        "path": rel,
                        "line": ln,
                    })

                # Intra-repo call resolution
                if isinstance(sub.func, ast.Name):
                    callee = sub.func.id
                    if callee in imports and imports[callee][1]:
                        summary.calls.append((imports[callee][0], imports[callee][1], ln))
                    elif callee in local_fn_names and callee != fn.name:
                        summary.calls.append((rel, callee, ln))
                elif isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name):
                    base_obj, attr = sub.func.value.id, sub.func.attr
                    if base_obj in imports and imports[base_obj][1] is None:
                        summary.calls.append((imports[base_obj][0], attr, ln))

                # Python ORM patterns:
                # a) SQLAlchemy / SQLModel `select(Model)`, `update(Model)`, `delete(Model)`, `insert(Model)`
                if isinstance(sub.func, ast.Name) and sub.func.id in ("select", "update", "delete", "insert"):
                    for arg in sub.args:
                        if isinstance(arg, ast.Name) and (tbl := _match_table(arg.id, table_lookup)):
                            if sub.func.id == "select":
                                summary.reads.append({"table": tbl, "path": rel, "line": ln})
                            else:
                                summary.mutates.append({"table": tbl, "operation": sub.func.id.upper(), "path": rel, "line": ln})
                # b) Django `Model.objects.create/filter/...` or `session.query(Model)` or `session.add(obj)`
                if isinstance(sub.func, ast.Attribute):
                    method = sub.func.attr
                    # `Model.objects.<op>(...)`
                    if (
                        isinstance(sub.func.value, ast.Attribute)
                        and sub.func.value.attr == "objects"
                        and isinstance(sub.func.value.value, ast.Name)
                    ):
                        if tbl := _match_table(sub.func.value.value.id, table_lookup):
                            if method in PY_ORM_MUTATE_METHODS:
                                summary.mutates.append({"table": tbl, "operation": method, "path": rel, "line": ln})
                            elif method in PY_ORM_READ_METHODS:
                                summary.reads.append({"table": tbl, "path": rel, "line": ln})
                    # `supabase.table("orders").insert(...)`
                    if method in ("insert", "update", "upsert", "delete", "select") and isinstance(sub.func.value, ast.Call):
                        inner_name = _ast_dotted_name(sub.func.value.func)
                        if inner_name.endswith((".table", ".from_")) and sub.func.value.args:
                            first_arg = sub.func.value.args[0]
                            if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                                tbl = _match_table(first_arg.value, table_lookup) or first_arg.value
                                if method == "select":
                                    summary.reads.append({"table": tbl, "path": rel, "line": ln})
                                else:
                                    summary.mutates.append({"table": tbl, "operation": method, "path": rel, "line": ln})
                    # `session.query(Model)` / `session.get(Model, id)`
                    if method in ("query", "get") and sub.args and isinstance(sub.args[0], ast.Name):
                        if tbl := _match_table(sub.args[0].id, table_lookup):
                            summary.reads.append({"table": tbl, "path": rel, "line": ln})
                    # `session.add(...)` / `session.delete(...)` / `session.commit()`
                    if isinstance(sub.func.value, ast.Name) and sub.func.value.id in ("session", "db", "conn", "tx"):
                        if method in ("add", "add_all", "delete", "merge"):
                            # Check if argument directly instantiates a table `session.add(Payment(...))`
                            direct_tbl = None
                            if sub.args and isinstance(sub.args[0], ast.Call) and isinstance(sub.args[0].func, ast.Name):
                                direct_tbl = _match_table(sub.args[0].func.id, table_lookup)
                            if direct_tbl:
                                summary.mutates.append({"table": direct_tbl, "operation": method, "path": rel, "line": ln})
                            else:
                                has_generic_orm_mutate.append((method, ln))
                        elif method in ("exec", "execute", "scalars", "scalar"):
                            has_generic_orm_read.append((method, ln))

        # Associate PascalCase model references in the same function when generic `session.add/delete` was used
        if has_generic_orm_mutate and referenced_tables:
            op_name, op_line = has_generic_orm_mutate[0]
            already = {m["table"] for m in summary.mutates}
            for tbl, _tline in referenced_tables:
                if tbl not in already:
                    summary.mutates.append({"table": tbl, "operation": op_name, "path": rel, "line": op_line})
                    already.add(tbl)
        elif has_generic_orm_read and referenced_tables and not summary.reads:
            _, op_line = has_generic_orm_read[0]
            already = {r["table"] for r in summary.reads}
            for tbl, _tline in referenced_tables:
                if tbl not in already:
                    summary.reads.append({"table": tbl, "path": rel, "line": op_line})
                    already.add(tbl)

        # Raw SQL & supplier SDK calls in the function's source slice
        sql_r, sql_m = _sql_effects(span_text, dec_start, rel, table_lookup)
        summary.reads.extend(sql_r)
        summary.mutates.extend(sql_m)
        summary.suppliers.extend(
            _sdk_calls_in_span(span_text, dec_start, rel, file_has_openai, file_has_anthropic)
        )

        by_name[fn.name] = summary
        ordered.append(summary)

    return by_name, ordered, router_guards


def _find_matching_brace(text: str, open_idx: int) -> int:
    """Find matching `}` in comment-stripped JS/TS text, skipping string literals."""
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("'", '"', "`"):
            quote_ch = ch
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == quote_ch:
                    break
                i += 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


_JS_FUNC_START = re.compile(
    r"""(?m)^[ \t]*(?:export[ \t]+(?:default[ \t]+)?)?(?:async[ \t]+)?function[ \t]+(?P<fn>[A-Za-z_$][\w$]*)[ \t]*\([^;{]*?\)[ \t]*(?::[ \t]*[^{;\n]+)?\{"""
    r"""|^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+(?P<arrow>[A-Za-z_$][\w$]*)[ \t]*(?::[^=]+)?=[ \t]*(?:async[ \t]+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)[ \t]*(?::[ \t]*[^=]+)?=>[ \t]*\{"""
    r"""|^[ \t]*export[ \t]+default[ \t]+(?:async[ \t]+)?function[ \t]*(?P<def_fn>[A-Za-z_$][\w$]*)?[ \t]*\([^;{]*?\)[ \t]*\{"""
)

_JS_INLINE_ROUTE = re.compile(
    r"\b(?:app|router|server|api|routes?|fastify|hono|r|v\d|\w+Router)\s*\.\s*"
    r"(?P<verb>get|post|put|patch|delete|all)\s*\(\s*(?P<q>['\"`])(?P<path>/[^'\"`\s]*)(?P=q)(?P<mid>[\s\S]{0,300}?)\{"
)


def _analyze_js_span(
    summary: _FuncSummary,
    span_text: str,
    base_line: int,
    rel: str,
    imports: dict[str, tuple[str, str | None]],
    local_names: set[str],
    table_lookup: dict[str, str],
    file_has_openai: bool,
    file_has_anthropic: bool,
) -> None:
    for m in JS_SIG_PATTERN.finditer(span_text):
        summary.guards.append({
            "kind": "SIGNATURE_GUARD",
            "mechanism": m.group(0).strip(),
            "path": rel,
            "line": base_line + span_text.count("\n", 0, m.start()),
        })
    for m in JS_AUTH_PATTERN.finditer(span_text):
        summary.guards.append({
            "kind": "AUTH_GUARD",
            "mechanism": m.group(0).strip(),
            "path": rel,
            "line": base_line + span_text.count("\n", 0, m.start()),
        })

    # Prisma: `(prisma|tx|db).<model>.<op>(`
    for m in re.finditer(r"\b(?:prisma|tx|db)\s*\.\s*([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*\(", span_text):
        model_token, op = m.group(1), m.group(2)
        tbl = _match_table(model_token, table_lookup) or (
            model_token if op in (JS_PRISMA_MUTATE | JS_PRISMA_READ) and model_token not in ("$transaction", "$queryRaw", "$executeRaw") else None
        )
        if not tbl:
            continue
        ln = base_line + span_text.count("\n", 0, m.start())
        if op in JS_PRISMA_MUTATE:
            summary.mutates.append({"table": tbl, "operation": op, "path": rel, "line": ln})
        elif op in JS_PRISMA_READ:
            summary.reads.append({"table": tbl, "path": rel, "line": ln})

    # Drizzle: `db.insert(orders)`, `db.update(orders)`, `db.delete(orders)`, `.from(orders)`
    for m in re.finditer(r"\b(?:db|tx)\s*\.\s*(insert|update|delete)\s*\(\s*([A-Za-z_]\w*)\s*\)", span_text):
        op, tbl_tok = m.group(1), m.group(2)
        if tbl := _match_table(tbl_tok, table_lookup):
            ln = base_line + span_text.count("\n", 0, m.start())
            summary.mutates.append({"table": tbl, "operation": op, "path": rel, "line": ln})
    for m in re.finditer(r"\.\s*from\s*\(\s*([A-Za-z_]\w*)\s*\)", span_text):
        if tbl := _match_table(m.group(1), table_lookup):
            ln = base_line + span_text.count("\n", 0, m.start())
            summary.reads.append({"table": tbl, "path": rel, "line": ln})

    # Supabase JS: `supabase.from('orders').insert/update/upsert/delete/select`
    for m in re.finditer(
        r"\bsupabase\s*\.\s*from\s*\(\s*['\"]([A-Za-z_]\w*)['\"]\s*\)\s*\.\s*(select|insert|update|upsert|delete)\b",
        span_text,
    ):
        raw_tbl, op = m.group(1), m.group(2)
        tbl = _match_table(raw_tbl, table_lookup) or raw_tbl
        ln = base_line + span_text.count("\n", 0, m.start())
        if op == "select":
            summary.reads.append({"table": tbl, "path": rel, "line": ln})
        else:
            summary.mutates.append({"table": tbl, "operation": op, "path": rel, "line": ln})

    # Mongoose / Sequelize / TypeORM active record: `Order.create(...)`, `Order.findOne(...)`
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9_]*)\s*\.\s*([A-Za-z_]\w*)\s*\(", span_text):
        cls_name, op = m.group(1), m.group(2)
        tbl = _match_table(cls_name, table_lookup)
        if not tbl:
            continue
        ln = base_line + span_text.count("\n", 0, m.start())
        if op in JS_MODEL_MUTATE:
            summary.mutates.append({"table": tbl, "operation": op, "path": rel, "line": ln})
        elif op in JS_MODEL_READ:
            summary.reads.append({"table": tbl, "path": rel, "line": ln})

    sql_r, sql_m = _sql_effects(span_text, base_line, rel, table_lookup)
    summary.reads.extend(sql_r)
    summary.mutates.extend(sql_m)
    summary.suppliers.extend(
        _sdk_calls_in_span(span_text, base_line, rel, file_has_openai, file_has_anthropic)
    )

    # Intra-repo calls: `importedFn(...)`, `ns.helper(...)`, or same-file `localFn(...)`
    for m in re.finditer(r"\b([A-Za-z_$][\w$]*)(?:\s*\.\s*([A-Za-z_$][\w$]*))?\s*\(", span_text):
        base_id, prop = m.group(1), m.group(2)
        ln = base_line + span_text.count("\n", 0, m.start())
        if base_id in imports:
            target_file, target_sym = imports[base_id]
            if prop and target_sym is None:
                summary.calls.append((target_file, prop, ln))
            elif not prop:
                summary.calls.append((target_file, target_sym or "default", ln))
        elif not prop and base_id in local_names and base_id != summary.name:
            summary.calls.append((rel, base_id, ln))


def _analyze_js_file(
    rel: str,
    text: str,
    js_files: set[str],
    ts_rules: list[tuple[str, str, list[tuple[str, str]]]],
    pkg_mains: dict[str, str],
    table_lookup: dict[str, str],
) -> tuple[dict[str, _FuncSummary], list[_FuncSummary], list[dict]]:
    cleaned = local_imports._strip_js_comments(text)
    file_has_openai = bool(re.search(r"""['"]openai['"]|\bnew\s+OpenAI\b""", cleaned))
    file_has_anthropic = bool(re.search(r"""['"]@anthropic-ai/sdk['"]|\bnew\s+Anthropic\b""", cleaned))

    imports: dict[str, tuple[str, str | None]] = {}
    for m in local_imports._JS_ESM_IMPORT.finditer(cleaned):
        target = local_imports._resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if not target:
            continue
        clause = (m.group("clause") or "").strip()
        if not clause:
            continue
        if "{" in clause and "}" in clause:
            inner = clause[clause.find("{") + 1 : clause.rfind("}")]
            for part in inner.split(","):
                tok = part.strip()
                if tok.startswith("type "):
                    continue
                if " as " in tok:
                    orig, alias = [x.strip() for x in tok.split(" as ", 1)]
                    imports[alias] = (target, orig)
                elif tok:
                    imports[tok] = (target, tok)
            before = clause[: clause.find("{")].rstrip(" ,")
            if before and not before.startswith("*"):
                imports[before] = (target, "default")
        elif clause.startswith("*"):
            if " as " in clause:
                alias = clause.split(" as ", 1)[1].strip()
                if alias:
                    imports[alias] = (target, None)
        else:
            imports[clause] = (target, "default")

    for m in local_imports._JS_CJS_DESTRUCT.finditer(cleaned):
        target = local_imports._resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if target:
            for part in m.group("fields").split(","):
                tok = part.strip()
                if ":" in tok:
                    orig, alias = [x.strip() for x in tok.split(":", 1)]
                    imports[alias] = (target, orig)
                elif tok:
                    imports[tok] = (target, tok)
    for m in local_imports._JS_CJS_VAR.finditer(cleaned):
        target = local_imports._resolve_js_spec(rel, m.group("spec").strip(), js_files, ts_rules, pkg_mains)
        if target:
            imports[m.group("alias")] = (target, None)

    # Router-wide middleware guards like `app.use(requireAuth)` / `router.use(authenticate)`
    router_guards: list[dict] = []
    for m in re.finditer(r"\b(?:app|router)\s*\.\s*use\s*\(([^;\n]{1,160})\)", cleaned):
        if g := JS_AUTH_PATTERN.search(m.group(1)):
            router_guards.append({
                "kind": "AUTH_GUARD",
                "mechanism": g.group(0).strip(),
                "path": rel,
                "line": local_imports._line_of(cleaned, m.start()),
            })

    raw_spans: list[tuple[str, int, int, int, int, list[dict]]] = []
    for m in _JS_FUNC_START.finditer(cleaned):
        name = m.group("fn") or m.group("arrow") or m.group("def_fn") or "default"
        brace_open = cleaned.rfind("{", m.start(), m.end())
        if brace_open < 0:
            continue
        brace_close = _find_matching_brace(cleaned, brace_open)
        start_ln = local_imports._line_of(cleaned, m.start())
        end_ln = local_imports._line_of(cleaned, brace_close)
        raw_spans.append((name, start_ln, end_ln, m.start(), brace_close + 1, []))

    # Express / Hono / Fastify inline route handlers: `router.post('/x', requireAuth, async (req, res) => { ... })`
    for m in _JS_INLINE_ROUTE.finditer(cleaned):
        brace_open = m.end() - 1
        brace_close = _find_matching_brace(cleaned, brace_open)
        start_ln = local_imports._line_of(cleaned, m.start())
        end_ln = local_imports._line_of(cleaned, brace_close)
        extra_guards: list[dict] = []
        mid_segment = m.group("mid") or ""
        for g in JS_AUTH_PATTERN.finditer(mid_segment):
            extra_guards.append({
                "kind": "AUTH_GUARD",
                "mechanism": g.group(0).strip(),
                "path": rel,
                "line": start_ln,
            })
        for g in JS_SIG_PATTERN.finditer(mid_segment):
            extra_guards.append({
                "kind": "SIGNATURE_GUARD",
                "mechanism": g.group(0).strip(),
                "path": rel,
                "line": start_ln,
            })
        # Also detect imported middleware functions passed before the final callback `(req, res)`
        for mid_call in re.findall(r",\s*([A-Za-z_$][\w$]*)\s*(?=,)", mid_segment):
            if re.search(r"auth|guard|protect|admin|session|jwt|permission|verify", mid_call, re.I):
                if not any(eg["mechanism"] == mid_call for eg in extra_guards):
                    extra_guards.append({
                        "kind": "AUTH_GUARD",
                        "mechanism": mid_call,
                        "path": rel,
                        "line": start_ln,
                    })
        inline_name = f"{m.group('verb').upper()} {m.group('path')}@{start_ln}"
        raw_spans.append((inline_name, start_ln, end_ln, m.start(), brace_close + 1, extra_guards))

    local_names = {s[0] for s in raw_spans if not s[0].startswith(("GET ", "POST ", "PUT ", "PATCH ", "DELETE ", "ALL "))}
    by_name: dict[str, _FuncSummary] = {}
    ordered: list[_FuncSummary] = []

    for name, start_ln, end_ln, char_start, char_end, extra_guards in raw_spans:
        summary = _FuncSummary(rel, name, start_ln, end_ln, start_ln)
        summary.guards.extend(extra_guards)
        span_text = cleaned[char_start:char_end]
        _analyze_js_span(
            summary, span_text, start_ln, rel, imports, local_names, table_lookup, file_has_openai, file_has_anthropic
        )
        # Also record calls to imported middleware functions passed in inline route header
        if extra_guards:
            mid_text = cleaned[char_start : cleaned.find("{", char_start)]
            for ident in re.findall(r"\b([A-Za-z_$][\w$]*)\b", mid_text):
                if ident in imports:
                    t_file, t_sym = imports[ident]
                    summary.calls.append((t_file, t_sym or "default", start_ln))
        by_name.setdefault(name, summary)
        ordered.append(summary)

    return by_name, ordered, router_guards


def _match_handler_for_route(route: dict, ordered: list[_FuncSummary], by_name: dict[str, _FuncSummary]) -> _FuncSummary | None:
    rline = route["line"]
    method = route["method"].upper()
    # Next.js App Router exports `GET`, `POST`, etc.; Remix exports `loader` / `action`.
    if route["framework"] == "next" and method in by_name:
        return by_name[method]
    if route["framework"] == "remix":
        if method == "GET" and "loader" in by_name:
            return by_name["loader"]
        if method == "POST" and "action" in by_name:
            return by_name["action"]
    # Exact span match (preferring tightest enclosing function/inline route)
    containing = [fn for fn in ordered if fn.dec_start <= rline <= fn.end_line]
    if containing:
        return min(containing, key=lambda fn: (fn.end_line - fn.dec_start, abs(fn.dec_start - rline)))
    # Fallback for Next.js Pages API default export
    if "default" in by_name:
        return by_name["default"]
    return None


def analyze(repo: Path, surface: dict | None = None) -> dict:
    """Trace cold-start static flows across `repo` without executing code."""
    if repo.is_symlink() or not repo.is_dir():
        raise ValueError("expected a real local repository directory, not a symlink")
    repo = repo.resolve()
    surface = surface if surface is not None else code_surface.scan(repo)
    table_lookup = _build_table_lookup(surface.get("tables", []))

    chosen: list[str] = []
    total_bytes = 0
    for rel in code_surface.walk(repo):
        full = repo / rel
        if full.is_symlink():
            continue
        sz = full.stat().st_size
        limit = (
            code_surface.MAX_SCHEMA_FILE
            if Path(rel).suffix.lower() in (".graphql", ".gql", ".prisma", ".sql")
            else code_surface.MAX_FILE
        )
        if sz > limit or total_bytes + sz > code_surface.MAX_TOTAL:
            continue
        total_bytes += sz
        chosen.append(rel)

    py_files = {r for r in chosen if r.endswith(".py")}
    js_files = {r for r in chosen if Path(r).suffix.lower() in local_imports.JS_EXTS}
    py_roots = local_imports._discover_python_roots(set(chosen)) if py_files else [""]
    ts_rules, pkg_mains = local_imports._load_js_configs(repo, code_surface.SKIP_DIRS) if js_files else ([], {})

    funcs_by_file: dict[str, dict[str, _FuncSummary]] = {}
    ordered_by_file: dict[str, list[_FuncSummary]] = {}
    router_guards_by_file: dict[str, list[dict]] = {}

    for rel in sorted(py_files | js_files):
        text = (repo / rel).read_text("utf-8", "replace")
        if rel in py_files:
            by_name, ordered, r_guards = _analyze_python_file(rel, text, py_files, py_roots, table_lookup)
        else:
            by_name, ordered, r_guards = _analyze_js_file(rel, text, js_files, ts_rules, pkg_mains, table_lookup)
        funcs_by_file[rel] = by_name
        ordered_by_file[rel] = ordered
        router_guards_by_file[rel] = r_guards

    routes = [r for r in surface.get("routes", []) if r.get("method") != "PAGE"]
    flows: list[dict] = []
    findings: list[dict] = []
    all_tables_touched: set[str] = set()
    all_suppliers_called: set[str] = set()
    guarded_count = 0

    for route in sorted(routes, key=lambda r: (r["file"], r["line"], r["method"], r["path"]))[:MAX_FLOWS]:
        rel = route["file"]
        handler = _match_handler_for_route(
            route, ordered_by_file.get(rel, []), funcs_by_file.get(rel, {})
        )

        auth_guards: list[dict] = list(router_guards_by_file.get(rel, []))
        tables_read: list[dict] = []
        tables_mutated: list[dict] = []
        suppliers_called: list[dict] = []
        call_chain: list[dict] = []

        if handler is not None:
            # BFS up to MAX_HOPS across intra-repo helpers
            queue: list[tuple[_FuncSummary, int, str]] = [(handler, 0, handler.name)]
            visited: set[tuple[str, str]] = {(handler.path, handler.name)}

            while queue:
                cur_fn, depth, via_label = queue.pop(0)
                if depth > 0:
                    call_chain.append({
                        "hop": depth,
                        "symbol": cur_fn.name,
                        "path": cur_fn.path,
                        "line": cur_fn.start_line,
                    })
                for g in cur_fn.guards:
                    entry = {**g, "via": via_label}
                    if not any(
                        x["kind"] == entry["kind"] and x["mechanism"] == entry["mechanism"] and x["path"] == entry["path"]
                        for x in auth_guards
                    ):
                        auth_guards.append(entry)
                for r_eff in cur_fn.reads:
                    entry = {**r_eff, "via": via_label}
                    if not any(x["table"] == entry["table"] and x["path"] == entry["path"] and x["line"] == entry["line"] for x in tables_read):
                        tables_read.append(entry)
                        all_tables_touched.add(entry["table"])
                for m_eff in cur_fn.mutates:
                    entry = {**m_eff, "via": via_label}
                    if not any(x["table"] == entry["table"] and x["path"] == entry["path"] and x["line"] == entry["line"] for x in tables_mutated):
                        tables_mutated.append(entry)
                        all_tables_touched.add(entry["table"])
                for s_eff in cur_fn.suppliers:
                    entry = {**s_eff, "via": via_label}
                    if not any(x["supplier"] == entry["supplier"] and x["operation"] == entry["operation"] and x["line"] == entry["line"] for x in suppliers_called):
                        suppliers_called.append(entry)
                        all_suppliers_called.add(entry["supplier"])

                if depth < MAX_HOPS:
                    for target_file, target_sym, _call_line in cur_fn.calls:
                        target_map = funcs_by_file.get(target_file) or {}
                        callee_fn = target_map.get(target_sym)
                        if callee_fn is not None and (callee_fn.path, callee_fn.name) not in visited:
                            visited.add((callee_fn.path, callee_fn.name))
                            next_via = f"{via_label} -> {PurePosixPath(callee_fn.path).name}:{callee_fn.name}"
                            queue.append((callee_fn, depth + 1, next_via))

        if auth_guards:
            guarded_count += 1

        route_label = f"{route['method']} {route['path']}"
        flow_row = {
            "id": f"flow:{rel}:{route['line']}:{route['method']}:{route['path']}",
            "method": route["method"],
            "path": rel,
            "line": route["line"],
            "route_path": route["path"],
            "label": route_label,
            "framework": route["framework"],
            "handler": handler.name if handler is not None else None,
            "call_chain": call_chain,
            "auth_guards": auth_guards,
            "tables_read": tables_read,
            "tables_mutated": tables_mutated,
            "suppliers_called": suppliers_called,
            "standing": "SOURCE_SYNTAX_CANDIDATE",
        }
        flows.append(flow_row)

        # Evaluate First-Principles Candidate Findings
        payment_calls = [
            s for s in suppliers_called if s["category"] in ("payments", "banking and finance data")
        ]
        is_webhook = bool(
            WEBHOOK_HINT.search(route["path"])
            or (handler is not None and WEBHOOK_HINT.search(handler.name))
            or any(g["kind"] == "SIGNATURE_GUARD" for g in auth_guards)
        )
        has_sig_guard = any(g["kind"] == "SIGNATURE_GUARD" for g in auth_guards)
        has_any_guard = bool(auth_guards)

        if payment_calls and len(findings) < MAX_FINDINGS:
            sup_desc = ", ".join(f"{s['supplier']} ({s['operation']})" for s in payment_calls[:3])
            mut_desc = ", ".join(sorted({m["table"] for m in tables_mutated})) or "none detected in syntax"
            guard_desc = ", ".join(g["mechanism"] for g in auth_guards[:3]) or "none detected in static call chain"
            findings.append({
                "id": f"finding:money:{rel}:{route['line']}:{route['method']}",
                "kind": "MONEY_PATH_CANDIDATE",
                "severity": "CRITICAL",
                "route": route_label,
                "path": rel,
                "line": route["line"],
                "suppliers": [s["supplier"] for s in payment_calls],
                "tables_mutated": sorted({m["table"] for m in tables_mutated}),
                "guarded_in_syntax": has_any_guard,
                "summary": (
                    f"{route_label} reaches payment/financial SDK {sup_desc}; "
                    f"tables mutated: {mut_desc}; syntax guard: {guard_desc}."
                ),
                "evidence": [
                    {"path": rel, "line": route["line"], "role": "route"},
                    *[{"path": s["path"], "line": s["line"], "role": f"supplier:{s['supplier']}"} for s in payment_calls[:3]],
                    *[{"path": m["path"], "line": m["line"], "role": f"mutates:{m['table']}"} for m in tables_mutated[:3]],
                ],
                "standing": "SOURCE_SYNTAX_CANDIDATE",
            })

        if is_webhook and (tables_mutated or suppliers_called) and len(findings) < MAX_FINDINGS:
            mut_tables = sorted({m["table"] for m in tables_mutated})
            findings.append({
                "id": f"finding:webhook:{rel}:{route['line']}:{route['method']}",
                "kind": "WEBHOOK_STATE_MUTATION",
                "severity": "HIGH" if has_sig_guard else "CRITICAL",
                "route": route_label,
                "path": rel,
                "line": route["line"],
                "signature_verified_in_syntax": has_sig_guard,
                "tables_mutated": mut_tables,
                "summary": (
                    f"Webhook route {route_label} mutates state ({', '.join(mut_tables) or 'external SDK'}) "
                    + (
                        f"after signature check ({', '.join(g['mechanism'] for g in auth_guards if g['kind'] == 'SIGNATURE_GUARD')})."
                        if has_sig_guard
                        else "with NO webhook signature verification call visible in its 3-hop static call chain."
                    )
                ),
                "evidence": [
                    {"path": rel, "line": route["line"], "role": "webhook_route"},
                    *[{"path": m["path"], "line": m["line"], "role": f"mutates:{m['table']}"} for m in tables_mutated[:3]],
                ],
                "standing": "SOURCE_SYNTAX_CANDIDATE",
            })

        if (
            route["method"] in MUTATING_HTTP_METHODS
            and not is_webhook
            and not has_any_guard
            and not PUBLIC_BOOTSTRAP_PATH.search(route["path"])
            and (tables_mutated or any(s["criticality"] in ("CRITICAL", "HIGH") for s in suppliers_called))
            and len(findings) < MAX_FINDINGS
        ):
            mut_tables = sorted({m["table"] for m in tables_mutated})
            crit_sups = sorted({s["supplier"] for s in suppliers_called if s["criticality"] in ("CRITICAL", "HIGH")})
            targets = [*[f"table {t}" for t in mut_tables], *[f"supplier {s}" for s in crit_sups]]
            findings.append({
                "id": f"finding:unguarded:{rel}:{route['line']}:{route['method']}",
                "kind": "UNGUARDED_MUTATION_CANDIDATE",
                "severity": "HIGH",
                "route": route_label,
                "path": rel,
                "line": route["line"],
                "tables_mutated": mut_tables,
                "suppliers": crit_sups,
                "summary": (
                    f"{route_label} mutates/invokes {', '.join(targets)} with no auth dependency or middleware "
                    "detected in its 3-hop static syntax chain (confirm external gateway or global middleware)."
                ),
                "evidence": [
                    {"path": rel, "line": route["line"], "role": "route"},
                    *[{"path": m["path"], "line": m["line"], "role": f"mutates:{m['table']}"} for m in tables_mutated[:3]],
                    *[{"path": s["path"], "line": s["line"], "role": f"supplier:{s['supplier']}"} for s in suppliers_called[:2]],
                ],
                "standing": "SOURCE_SYNTAX_CANDIDATE",
            })

    flows_with_effects = sum(
        bool(f["tables_read"] or f["tables_mutated"] or f["suppliers_called"] or f["auth_guards"])
        for f in flows
    )
    by_kind = {k: sum(f["kind"] == k for f in findings) for k in FINDING_KINDS}

    return {
        "schema_version": 1,
        "kind": "COLD_START_CODE_FLOWS",
        "status": "OK",
        "summary": {
            "routes_scanned": len(flows),
            "flows_with_effects": flows_with_effects,
            "tables_touched": len(all_tables_touched),
            "suppliers_called": len(all_suppliers_called),
            "guarded_routes": guarded_count,
            "findings_by_kind": by_kind,
        },
        "flows": flows,
        "findings": findings,
        "semantics": "STATIC_SYNTAX_FLOW_CANDIDATES_NOT_VERIFIED_RUNTIME_OR_AUTH",
        "human_review": "REQUIRED",
        "execution_authorized": False,
    }


def filter_report(report: dict, finding: str | None = None, route_query: str | None = None) -> dict:
    """Filter flows and findings without mutating the cached report."""
    flows = list(report.get("flows", []))
    findings = list(report.get("findings", []))
    if finding is not None:
        if finding not in FINDING_KINDS:
            raise ValueError(f"finding must be one of {', '.join(FINDING_KINDS)}")
        findings = [f for f in findings if f["kind"] == finding]
        matched_routes = {(f["path"], f["line"], f["route"]) for f in findings}
        flows = [fl for fl in flows if (fl["path"], fl["line"], fl["label"]) in matched_routes]
    if route_query is not None:
        needle = route_query.lower()
        flows = [fl for fl in flows if needle in fl["label"].lower() or needle in str(fl.get("path", "")).lower()]
        findings = [f for f in findings if needle in f["route"].lower() or needle in str(f.get("path", "")).lower()]
    return {
        **report,
        "flows": flows,
        "findings": findings,
        "execution_authorized": False,
    }


def markdown(report: dict) -> str:
    """Render a concise, source-cited Markdown overview of cold-start flows and findings."""
    s = report["summary"]
    lines = [
        "## Cold-Start End-to-End Code Flows",
        "",
        (
            f"Scanned **{s['routes_scanned']}** API routes across static syntax "
            f"(**{s['flows_with_effects']}** with traced effects, "
            f"**{s['tables_touched']}** DB tables touched, "
            f"**{s['suppliers_called']}** external suppliers invoked, "
            f"**{s['guarded_routes']}** routes with visible auth/signature guards)."
        ),
        "",
    ]

    findings = report.get("findings", [])
    if findings:
        lines.append("### Candidate Findings (Source Syntax)")
        lines.append("")
        for item in findings[:30]:
            cite = f"`{item['path']}:{item['line']}`" if item.get("path") else "`[withheld]`"
            lines.append(f"- **[{item['severity']}] `{item['kind']}`** — `{item['route']}` ({cite}): {item['summary']}")
        lines.append("")

    active_flows = [
        fl for fl in report.get("flows", [])
        if fl["tables_read"] or fl["tables_mutated"] or fl["suppliers_called"] or fl["call_chain"]
    ]
    if active_flows:
        lines.append("### Traced Route Chains")
        lines.append("")
        lines.append("| Route | Source | Auth / Signature Guard | Helpers | DB Tables | External Suppliers |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for fl in active_flows[:40]:
            src = f"`{fl['path']}:{fl['line']}`" if fl.get("path") else "`[withheld]`"
            guards = ", ".join(f"`{g['mechanism']}`" for g in fl["auth_guards"][:2]) or "_none visible_"
            helpers = " → ".join(f"`{h['symbol']}`" for h in fl["call_chain"][:3]) or "_direct_"
            db_parts = [
                *[f"WRITE `{m['table']}`" for m in fl["tables_mutated"][:3]],
                *[
                    f"READ `{r['table']}`"
                    for r in fl["tables_read"][:2]
                    if r["table"] not in {m["table"] for m in fl["tables_mutated"]}
                ],
            ]
            db_cell = ", ".join(dict.fromkeys(db_parts)) or "—"
            sup_cell = ", ".join(
                dict.fromkeys(f"{sp['supplier']} (`{sp['operation']}`)" for sp in fl["suppliers_called"][:2])
            ) or "—"
            lines.append(f"| `{fl['label']}` | {src} | {guards} | {helpers} | {db_cell} | {sup_cell} |")
        lines.append("")

    lines.append(
        "_Static syntax candidates (`SOURCE_SYNTAX_CANDIDATE`), not verified runtime execution or authorization. "
        "Confirm external gateways or global middleware before treating an unguarded candidate as exposed. "
        "Execution authorized: false._"
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, required=True, help="existing local repository")
    parser.add_argument("--markdown", action="store_true", help="render Markdown report instead of JSON")
    parser.add_argument("--finding", choices=FINDING_KINDS, help="filter to one finding category")
    parser.add_argument("--route", help="filter routes/findings by path or method substring")
    args = parser.parse_args()
    try:
        report = analyze(args.repo)
        report = filter_report(report, finding=args.finding, route_query=args.route)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)[:300]}, sort_keys=True))
        return 1
    if args.markdown:
        print(markdown(report), end="")
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

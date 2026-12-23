#!/usr/bin/env python3
"""Differential parity test: Rust `ontologyex-view guardrail` vs Python `guardrail.py`.

Generates seeded domain-skill models (`eq`, `ne`, `lt`, `lte`, `gt`, `gte` over
integers, strings, and booleans with `value`, `field`, and `subtract` operands;
observed/inferred rules, `check: null`, `unknowns`, and `conflicts`), tool glob
patterns, nested dotted/array argument paths, constant bindings, source-drift
flags, malformed inputs, and multi-event intent journals (`intent`, `done`,
`failed` certain/uncertain, `not_run`, `reconciled`, later-`DONE` reconciliation,
and 72h horizon cutoffs).

Both Python and Rust must produce identical decisions (`deny` | `ask` | `none`,
never `allow`), identical checked rule summaries, identical reason strings,
identical reconciled intent outcomes, or both refuse malformed inputs.

    python tests/rust_guardrail_parity.py [BINARY] [--seeds N]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ontology-extraction" / "scripts"))
import guardrail  # noqa: E402
import native_view_bridge  # noqa: E402
from policy_check import DomainError  # noqa: E402

STRINGS = ["captured", "settled", "refunded", "pending", "USD", "EUR", "é", "支付", "a b"]


def _random_scalar(rng: random.Random, kind: str):
    if kind == "integer":
        return rng.choice([-500, -1, 0, 1, 42, 200, 500, 1000, 10_000, 2**40, 2**63 - 1])
    if kind == "boolean":
        return rng.choice([True, False])
    return rng.choice(STRINGS)


def _generate_model(rng: random.Random, skill_name: str) -> dict:
    tasks = [f"Task{i}" for i in range(1, rng.randint(2, 4))]
    inputs: dict[str, dict[str, str]] = {}
    for t in tasks:
        fields: dict[str, str] = {}
        # Guarantee at least two integer fields often so `subtract` is exercised heavily
        n_int = rng.randint(1, 3)
        for idx in range(n_int):
            fields[f"int_{idx}"] = "integer"
        for idx in range(rng.randint(0, 2)):
            fields[f"str_{idx}"] = "string"
        for idx in range(rng.randint(0, 2)):
            fields[f"flag_{idx}"] = "boolean"
        inputs[t] = fields

    rules = []
    unknowns = []
    conflicts = []
    uid = 0

    for t in tasks:
        fields = inputs[t]
        int_fields = [f for f, k in fields.items() if k == "integer"]
        all_fields = list(fields.items())
        ensured_coverage = False

        for _ in range(rng.randint(1, 3)):
            uid += 1
            rid = f"rule-{uid}"
            status = rng.choices(["observed", "inferred"], weights=[0.8, 0.2])[0]
            if rng.random() < 0.12:
                check = None
            else:
                left_field, left_kind = rng.choice(all_fields)
                if left_kind == "integer":
                    op = rng.choice(["eq", "ne", "lt", "lte", "gt", "gte"])
                    mode = rng.choice(["value", "field", "subtract"])
                    if mode == "subtract" and len(int_fields) >= 2:
                        a, b = rng.sample(int_fields, 2)
                        right = {"subtract": [a, b]}
                    elif mode == "field":
                        right = {"field": rng.choice(int_fields)}
                    else:
                        right = {"value": _random_scalar(rng, "integer")}
                else:
                    op = rng.choice(["eq", "ne"])
                    same_kind = [f for f, k in all_fields if k == left_kind]
                    if rng.random() < 0.35 and len(same_kind) >= 2:
                        right = {"field": rng.choice(same_kind)}
                    else:
                        right = {"value": _random_scalar(rng, left_kind)}
                check = {"left": left_field, "op": op, "right": right}
            stmt_suffix = rng.choice([".", "  ", ". ", ""])
            rules.append({
                "id": rid,
                "task": t,
                "statement": f"Rule {rid} check on {t}{stmt_suffix}",
                "status": status,
                "evidence": ["ev1"],
                "check": check,
            })
            ensured_coverage = True

        if rng.random() < 0.2 or not ensured_coverage:
            uid += 1
            unknowns.append({
                "id": f"unk-{uid}",
                "task": t,
                "statement": f"Open question {uid} on {t}.",
                "evidence": ["ev1"],
            })
        if rng.random() < 0.15:
            uid += 1
            conflicts.append({
                "id": f"conf-{uid}",
                "task": t,
                "statement": f"Conflicting sources {uid} on {t}.",
                "evidence": ["ev1", "ev2"],
            })

    return {
        "name": skill_name,
        "inputs": inputs,
        "rules": rules,
        "unknowns": unknowns,
        "conflicts": conflicts,
    }


def _set_nested(root: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    cur: object = root
    for i, part in enumerate(parts[:-1]):
        nxt = parts[i + 1]
        if nxt.isdigit():
            idx = int(nxt)
            assert isinstance(cur, dict)
            arr = cur.setdefault(part, [])
            while len(arr) <= idx:
                arr.append({})
            cur = arr
        elif part.isdigit():
            assert isinstance(cur, list)
            cur = cur[int(part)]
        else:
            assert isinstance(cur, dict)
            cur = cur.setdefault(part, {})
    last = parts[-1]
    if last.isdigit():
        assert isinstance(cur, list)
        idx = int(last)
        while len(cur) <= idx:
            cur.append(None)
        cur[idx] = value
    else:
        assert isinstance(cur, dict)
        cur[last] = value


def _generate_case(rng: random.Random) -> dict:
    skills = ["payments-domain", "orders-domain"]
    models = {s: _generate_model(rng, s) for s in skills[: rng.randint(1, 2)]}

    tool = rng.choice([
        "mcp__payments__issue_refund",
        "mcp__payments__capture_charge",
        "mcp__orders__cancel_order",
        "mcp__unmodeled__ping",
    ])
    arguments: dict = {}
    guards = []

    path_pool = ["a", "nested.b", "nested.items.0.val", "nested.items.1.val", "top_field", "meta.flag"]
    for _ in range(rng.randint(1, 3)):
        pat = rng.choice([
            "mcp__payments__issue_refund",
            "mcp__payments__*",
            "mcp__*__cancel_*",
            "mcp__other__tool",
        ])
        skill = rng.choice([*models.keys(), "missing-skill"] if rng.random() < 0.1 else list(models.keys()))
        if skill in models:
            task = rng.choice([*models[skill]["inputs"].keys(), "MissingTask"] if rng.random() < 0.1 else list(models[skill]["inputs"].keys()))
            schema = models[skill]["inputs"].get(task, {})
        else:
            task = "Task1"
            schema = {"int_0": "integer"}

        g_fields = {}
        used_paths = set()
        for idx, (fname, fkind) in enumerate(schema.items()):
            roll = rng.random()
            if roll < 0.08:
                continue  # unmapped field -> ask
            if roll < 0.22:
                const_val = _random_scalar(rng, fkind) if rng.random() < 0.85 else _random_scalar(rng, "string" if fkind == "integer" else "integer")
                g_fields[fname] = {"value": const_val}
            else:
                base_p = path_pool[idx % len(path_pool)]
                chosen_p = f"{base_p}_{fname}" if base_p in used_paths else base_p
                used_paths.add(chosen_p)
                g_fields[fname] = chosen_p
                if rng.random() < 0.88:
                    # Populate argument (occasionally wrong type, float, or null)
                    val = (
                        rng.choice([1.5, None, [1], "wrong", 2**63, -2**70])
                        if rng.random() < 0.1
                        else _random_scalar(rng, fkind)
                    )
                    _set_nested(arguments, chosen_p, val)
        guards.append({"tool": pat, "skill": skill, "task": task, "fields": g_fields})
    if rng.random() < 0.3:  # no rule reads it, but the call's fingerprint must keep every digit
        arguments["unguarded"] = rng.choice([rng.random(), rng.uniform(-1e9, 1e9), 2**64 + rng.getrandbits(40), -2**80])

    drift_enabled = rng.choice([True, False])
    drifted_tasks = [
        f"{s}:{t}"
        for s, m in models.items()
        for t in m["inputs"]
        if rng.random() < 0.2
    ]

    # Build intent journal
    fp_this = guardrail.fingerprint(tool, arguments)
    fp_other = guardrail.fingerprint(tool, {"other": 1})
    since = "2026-12-16T00:00:00Z"
    call_id = "call_now"
    journal = []
    if rng.random() < 0.75:
        for idx in range(rng.randint(1, 6)):
            cid = f"call_{idx}"
            ts = rng.choice([
                "2026-12-14T12:00:00Z",  # older than 72h horizon
                "2026-12-16T01:00:00Z",
                "2026-12-17T08:30:00Z",
                "2026-12-18T15:00:00Z",
            ])
            journal.append({
                "event": "intent",
                "id": cid,
                "at": ts,
                "tool": tool,
                "fingerprint": fp_this if rng.random() < 0.65 else fp_other,
            })
            end_roll = rng.random()
            if end_roll < 0.25:
                pass  # unended -> UNKNOWN
            elif end_roll < 0.45:
                journal.append({"event": "done", "id": cid, "at": ts[:-1] + "5Z"})
            elif end_roll < 0.65:
                unc = rng.choice([True, False])
                journal.append({
                    "event": "failed",
                    "id": cid,
                    "at": ts[:-1] + "5Z",
                    "uncertain": unc,
                    "detail": "timed out" if unc else "insufficient funds",
                })
            elif end_roll < 0.8:
                journal.append({"event": "not_run", "id": cid, "at": ts[:-1] + "5Z"})
            else:
                journal.append({"event": "reconciled", "id": cid, "at": ts[:-1] + "5Z", "by": "Dana", "detail": "checked"})

    # Inject malformed inputs 4% of the time: both Python and Rust must refuse
    if rng.random() < 0.04 and guards:
        bad = rng.choice(["bad_tool", "bad_path", "float_const", "extra_guard_key"])
        if bad == "bad_tool":
            guards[0] = {**guards[0], "tool": "bad tool space"}
        elif bad == "bad_path":
            guards[0] = {**guards[0], "fields": {"x": "a..b"}}
        elif bad == "float_const":
            guards[0] = {**guards[0], "fields": {"x": {"value": 1.25}}}
        else:
            guards[0] = {**guards[0], "extra": 1}

    return {
        "execution_authorized": False,
        "tool": tool,
        "arguments": arguments,
        "guards": guards,
        "models": models,
        "drift": drift_enabled,
        "drifted_tasks": drifted_tasks,
        "intent_journal": journal,
        "since": since,
        "call_id": call_id,
    }


def _validate_guards_py(guards: object) -> None:
    guardrail.require(type(guards) is list and len(guards) <= guardrail.MAX_GUARDS, "guards list")
    for g in guards:
        guardrail.require(type(g) is dict and set(g) == {"tool", "skill", "task", "fields"}, "guard keys")
        guardrail.require(type(g["tool"]) is str and guardrail.TOOL.fullmatch(g["tool"]) is not None, "tool")
        guardrail.require(type(g["skill"]) is str and type(g["task"]) is str, "skill/task")
        guardrail.require(type(g["fields"]) is dict and len(g["fields"]) <= 64, "fields")
        for src in g["fields"].values():
            ok = (type(src) is str and guardrail.PATH.fullmatch(src) is not None) or (
                type(src) is dict and set(src) == {"value"} and type(src["value"]) in (int, str, bool)
            )
            guardrail.require(ok, "field source")


def _python_eval(req: dict):
    try:
        _validate_guards_py(req["guards"])
        ans = guardrail.decide_pure(
            req["tool"],
            req["arguments"],
            req["guards"],
            req["models"],
            drift_enabled=req["drift"],
            drifted_tasks=req["drifted_tasks"],
            intent_rows=req["intent_journal"],
            since=req["since"],
            call_id=req["call_id"],
        )
        assert ans["decision"] in ("deny", "ask", "none")
        return {
            **ans,
            "outcomes": guardrail.outcomes_from_rows(req["intent_journal"]),
        }
    except (guardrail.GuardError, DomainError, ValueError, TypeError):
        return "ERROR"


class _RustWorker:
    """Drives `ontologyex-view serve` for high-throughput parity checks."""

    def __init__(self, binary: Path):
        self.proc = subprocess.Popen(
            [str(binary), "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        banner = json.loads(self.proc.stdout.readline().decode("utf-8"))
        assert banner["kind"] == "ONTOLOGYEX_VIEW_READY" and banner["execution_authorized"] is False

    def eval(self, req: dict):
        payload = json.dumps(req, ensure_ascii=False).encode("utf-8")
        header = json.dumps({
            "command": "guardrail",
            "args": [],
            "sha256": "",
            "payload_bytes": len(payload),
        }).encode("utf-8")
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(header + b"\n" + payload + b"\n")
        self.proc.stdin.flush()
        resp = json.loads(self.proc.stdout.readline().decode("utf-8"))
        if not resp.get("ok"):
            return "ERROR"
        res = dict(resp["result"])
        assert res.pop("kind") == "GUARDRAIL_DECISION"
        assert res.pop("execution_authorized") is False
        assert res["decision"] in ("deny", "ask", "none")
        return res

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        self.proc.wait(timeout=5)


def _rust_oneshot(binary: Path, req: dict):
    run = subprocess.run(
        [str(binary), "guardrail"],
        input=json.dumps(req, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        timeout=30,
    )
    if run.returncode != 0:
        return "ERROR"
    res = json.loads(run.stdout)
    assert res.pop("kind") == "GUARDRAIL_DECISION"
    assert res.pop("execution_authorized") is False
    assert res["decision"] in ("deny", "ask", "none")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, default=None)
    parser.add_argument("--seeds", type=int, default=2000)
    args = parser.parse_args()

    binary = args.binary or native_view_bridge.engine_binary("ontologyex-view")
    rng = random.Random(20261218)
    mismatches = 0
    decisions_seen: dict[str, int] = {}

    worker = _RustWorker(binary)
    try:
        for i in range(args.seeds):
            req = _generate_case(rng)
            want = _python_eval(req)
            got = _rust_oneshot(binary, req) if i < 60 else worker.eval(req)
            tag = "ERROR" if want == "ERROR" else want["decision"]
            decisions_seen[tag] = decisions_seen.get(tag, 0) + 1
            if want != got:
                mismatches += 1
                if mismatches <= 5:
                    print(
                        f"seed {i} mismatch:\n  python: {json.dumps(want, sort_keys=True)[:500]}\n"
                        f"  rust:   {json.dumps(got, sort_keys=True)[:500]}",
                        file=sys.stderr,
                    )
    finally:
        worker.close()

    # Also verify `native_view_bridge` contract and refusal of authorizing inputs
    bridge = native_view_bridge.NativeView(binary)
    try:
        valid_req = {
            "execution_authorized": False,
            "tool": "mcp__unmodeled__ping",
            "arguments": {},
            "guards": [],
            "models": {},
        }
        bridge_out = bridge.execute(valid_req, "guardrail")
        bridge_ok = bridge_out["decision"] == "none" and bridge_out["execution_authorized"] is False
    finally:
        bridge.close()

    refuses_auth = (
        subprocess.run(
            [str(binary), "guardrail"],
            input=b'{"execution_authorized": true, "tool": "x", "guards": []}',
            capture_output=True,
            timeout=15,
        ).returncode
        != 0
    )

    summary = {
        "cases": args.seeds,
        "decisions": dict(sorted(decisions_seen.items())),
        "mismatches": mismatches,
        "bridge_ok": bridge_ok,
        "refuses_authorizing_input": refuses_auth,
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if (mismatches == 0 and bridge_ok and refuses_auth) else 1


if __name__ == "__main__":
    raise SystemExit(main())

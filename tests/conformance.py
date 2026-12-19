#!/usr/bin/env python3
"""Cross-language conformance for the business rollup and the evidence grade ladder.

`expected` prints the Python reference table. `check FILE` compares a table produced
by Rust (`ontologyex-view conformance`) or Lean (`lake exe conformance`) with it.
The table covers every system list of length 0..3 over the ten (status, impacted)
values and all 64 ladder inputs. This is exhaustive testing over a bounded domain,
not a refinement proof.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ontology-extraction/scripts"))
import business_view
import control_room
import entity_context
import evidence_grade

STATUSES = ("ok", "warning", "error", "stale", "unknown")
VALUES = [(status, impacted) for status in STATUSES for impacted in (False, True)]
# Source combining: one newest sample per source, (reported status, fresh).
SAMPLES = [(status, fresh) for status in ("ok", "warning", "error") for fresh in (False, True)]
SOURCES = ("otel", "health_probe", "prometheus")
NOW = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)
COMPONENT = "discovery:service:compose.yml:db"


def fused(seq) -> str:
    """The status build_state shows for one component reported by len(seq) sources."""
    rows = []
    for source, i in zip(SOURCES, seq):
        status, fresh = SAMPLES[i]
        when = NOW if fresh else NOW - timedelta(hours=1)
        rows.append({"schema_version": 1, "component_id": COMPONENT, "status": status,
                     "source": source, "observed_at": when.isoformat().replace("+00:00", "Z"),
                     "expires_after_seconds": 120, "metrics": {}})
    topology = {"kind": "UNREVIEWED_BUSINESS_DISCOVERY_PREVIEW", "project": {}, "coverage": {},
                "source_evidence": [], "unresolved": [], "gaps": [], "edges": [],
                "nodes": [{"id": COMPONENT, "kind": "declared_service", "label": "db"}]}
    return control_room.build_state(topology, rows, {}, NOW)["nodes"][0]["status"]


def impact_rows() -> list:
    """Impact standing (entity_context._impact) on 300 generated graphs: the generator of
    proofs/lean/Conformance.lean, so the rows line up with what Lean's proven model answers."""
    rows = []
    for i in range(300):
        state = [i + 1]

        def draw(m: int) -> int:
            state[0] = (state[0] * 1103515245 + 12345) % 2147483648
            return state[0] // 65536 % m

        n = 2 + draw(5)
        edges = []
        for _ in range(draw(9)):
            s, d, w = draw(n), draw(n), draw(3)
            edges.append([s, d, w])
        rels = [{"source": f"n{s}", "target": f"n{d}", "relation": "DEPENDS_ON",
                 "standing": entity_context.STANDINGS[w]} for s, d, w in edges]
        found = {r["id"]: r for r in entity_context._impact("n0", rels, {})}
        rows.append([edges, [[v, entity_context.WEAKNESS[found[f"n{v}"]["standing"]], found[f"n{v}"]["depth"]]
                             if f"n{v}" in found else [v] for v in range(1, n)]])
    return rows


def decision_rows() -> list:
    """decisions.commit on 300 generated batches: the generator of proofs/lean/Conformance.lean.
    Entry n stands for a decided row {"v": n} (confirmed when even, rejected when odd)."""
    import decisions

    def entry(v):
        return None if v is None else {"list": decisions.LISTS[v % 2], "row": {"v": v}}

    rows = []
    for i in range(300):
        state = [i + 1]

        def draw(m: int) -> int:
            state[0] = (state[0] * 1103515245 + 12345) % 2147483648
            return state[0] // 65536 % m

        st = [None if r == 4 else r for r in (draw(5) for _ in range(5))]
        ops = []
        for _ in range(1 + draw(4)):
            k, e, w = draw(5), draw(20), draw(5)
            ops.append([k, st[k] if e >= 5 else None if e == 4 else e, None if w == 4 else w])
        entries = [{"id": f"k{k}", **entry(v)} for k, v in enumerate(st) if v is not None]
        try:
            after = decisions.commit(entries, [{"id": f"k{k}", "expect": decisions.version(entry(e)), "set": entry(w)}
                                               for k, e, w in ops])
            now = {e["id"]: e["row"]["v"] for e in after["entries"]}
            result = [now.get(f"k{k}") for k in range(5)]
        except decisions.Refused:
            result = "refused"
        rows.append([st, ops, result])
    return rows


def guardrail_case_request(flags: tuple[int, ...] | list[int]) -> dict:
    """Construct a concrete guardrail request exercising one 6-bit flag combination:
    (guarded, failed_rule, arg_problem, has_blocker, source_drifted, unknown_prior)."""
    import guardrail

    g, f, a, b, d, u = (bool(x) for x in flags)
    tool = "mcp__payments__issue_refund"
    args = {"x": 10}
    models = {
        "s1": {
            "name": "s1",
            "inputs": {"T1": {"x": "integer"}},
            "rules": [{
                "id": "r1",
                "task": "T1",
                "statement": "x check.",
                "status": "observed",
                "evidence": ["ev1"],
                "check": {"left": "x", "op": "eq", "right": {"value": 99 if f else 10}},
            }],
            "unknowns": [{
                "id": "u1",
                "task": "T1",
                "statement": "Open question.",
                "evidence": ["ev1"],
            }] if b else [],
            "conflicts": [],
        }
    }
    guards = []
    if g:
        guards.append({"tool": tool, "skill": "s1", "task": "T1", "fields": {"x": "x"}})
        if a:
            guards.append({"tool": tool, "skill": "s1", "task": "T1", "fields": {}})
    journal = [{
        "event": "intent",
        "id": "prior",
        "at": "2026-12-18T00:00:00Z",
        "tool": tool,
        "fingerprint": guardrail.fingerprint(tool, args),
    }] if u else []
    return {
        "execution_authorized": False,
        "tool": tool,
        "arguments": args,
        "guards": guards,
        "models": models,
        "drift": True,
        "drifted_tasks": ["s1:T1"] if d else [],
        "intent_journal": journal,
        "since": "2026-12-17T00:00:00Z",
        "call_id": "now",
    }


def guardrail_rows() -> list:
    import guardrail

    rows = []
    for flags in itertools.product((0, 1), repeat=6):
        req = guardrail_case_request(flags)
        ans = guardrail.decide_pure(
            req["tool"], req["arguments"], req["guards"], req["models"],
            drift_enabled=req["drift"], drifted_tasks=req["drifted_tasks"],
            intent_rows=req["intent_journal"], since=req["since"], call_id=req["call_id"],
        )
        rows.append([list(flags), ans["decision"]])
    return rows


def intent_journal_for_pair(ending: int, later_done: int) -> list[dict]:
    rows = [{"event": "intent", "id": "c1", "at": "2026-12-18T01:00:00Z", "fingerprint": "fp1"}]
    if ending == 1:
        rows.append({"event": "done", "id": "c1", "at": "2026-12-18T01:00:01Z"})
    elif ending == 2:
        rows.append({"event": "failed", "id": "c1", "at": "2026-12-18T01:00:01Z", "uncertain": False})
    elif ending == 3:
        rows.append({"event": "failed", "id": "c1", "at": "2026-12-18T01:00:01Z", "uncertain": True})
    elif ending == 4:
        rows.append({"event": "not_run", "id": "c1", "at": "2026-12-18T01:00:01Z"})
    elif ending == 5:
        rows.append({"event": "reconciled", "id": "c1", "at": "2026-12-18T01:00:01Z"})
    if later_done:
        rows.append({"event": "intent", "id": "c2", "at": "2026-12-18T02:00:00Z", "fingerprint": "fp1"})
        rows.append({"event": "done", "id": "c2", "at": "2026-12-18T02:00:01Z"})
    return rows


def intent_outcome_rows() -> list:
    import guardrail

    rows = []
    for ending in range(6):
        for later in (0, 1):
            resolved = guardrail.outcomes_from_rows(intent_journal_for_pair(ending, later))
            rows.append([[ending, later], resolved[0]["outcome"]])
    return rows


def expected() -> dict:
    rollups = []
    for length in range(4):
        for seq in itertools.product(range(len(VALUES)), repeat=length):
            systems = [{"label": f"s{i}", "status": VALUES[i][0],
                        "potentially_impacted_by": ["upstream"] if VALUES[i][1] else []}
                       for i in seq]
            rollups.append([list(seq), business_view.rollup(systems)[0]])
    grades = []
    for flags in itertools.product((0, 1), repeat=6):
        grade, reason = evidence_grade.ladder(*(bool(f) for f in flags))
        grades.append([list(flags), grade, reason])
    fusion = [[list(seq), fused(seq)] for length in range(4)
              for seq in itertools.product(range(len(SAMPLES)), repeat=length)]
    # Path standing (entity_context.path_standing): every chain of 0..4 standings.
    path = [[list(seq), entity_context.path_standing(entity_context.STANDINGS[i] for i in seq)]
            for length in range(5) for seq in itertools.product(range(4), repeat=length)]
    # Decision watermarks (entity_context.watermark_standing): recorded none/0/1 against now 0/1.
    marks = [[[r, n], entity_context.watermark_standing(None if r == 0 else {"f": str(r - 1)}, {"f": str(n)})]
             for r in range(3) for n in range(2)]
    return {"kind": "BUSINESS_CONFORMANCE_TABLE", "rollup": rollups, "grade": grades,
            "fusion": fusion, "path_standing": path, "watermark": marks, "impact": impact_rows(),
            "decisions": decision_rows(), "guardrail": guardrail_rows(), "intent_outcomes": intent_outcome_rows(),
            "execution_authorized": False}


def check(path: Path) -> int:
    actual = json.loads(path.read_text(encoding="utf-8"))
    reference = expected()
    failures = 0
    # rollup and grade are required; fusion, path_standing, watermark, guardrail, etc. are compared when present.
    optional = ("fusion", "path_standing", "watermark", "impact", "decisions", "guardrail", "intent_outcomes")
    for section in ("rollup", "grade", *[s for s in optional if s in actual]):
        want, got = reference[section], actual.get(section)
        if type(got) is not list or len(got) != len(want):
            print(f"{section}: expected {len(want)} rows, got {len(got) if type(got) is list else got!r}")
            failures += 1
            continue
        for w, g in zip(want, got):
            if w != g:
                failures += 1
                if failures <= 10:
                    print(f"{section}: expected {w} got {g}")
    if actual.get("execution_authorized") is not False:
        print("table must not authorize execution")
        failures += 1
    fusion = f", {len(reference['fusion'])} fusion rows" if "fusion" in actual else ""
    path = f", {len(reference['path_standing'])} path rows" if "path_standing" in actual else ""
    path += f", {len(reference['watermark'])} watermark rows" if "watermark" in actual else ""
    path += f", {len(reference['impact'])} impact graphs" if "impact" in actual else ""
    path += f", {len(reference['decisions'])} decision batches" if "decisions" in actual else ""
    path += f", {len(reference['guardrail'])} guardrail rows" if "guardrail" in actual else ""
    path += f", {len(reference['intent_outcomes'])} intent rows" if "intent_outcomes" in actual else ""
    print(f"conformance: {len(reference['rollup'])} rollup rows, {len(reference['grade'])} grade rows"
          f"{fusion}{path}, {failures} mismatch(es)")
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["expected"]:
        print(json.dumps(expected()))
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        raise SystemExit(check(Path(sys.argv[2])))
    else:
        raise SystemExit("usage: conformance.py expected | check FILE")

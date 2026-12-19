#!/usr/bin/env python3
"""Evaluate `proofs/rattle/src/Conformance.antt` via `antt nf` and compare every row
against `tests/conformance.py` (the shared Python / Rust / Lean 4 conformance table).
"""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RATTLE_DIR = ROOT / "proofs" / "rattle"
sys.path.insert(0, str(ROOT / "tests"))
import conformance  # noqa: E402

HEALTH_NAMES = (
    "AT_RISK",
    "POSSIBLY_IMPACTED",
    "DEGRADED",
    "STALE",
    "UNKNOWN",
    "UNLINKED",
    "REPORTED_OK",
)
GRADE_NAMES = ("G0", "G1", "G2", "G3", "G4")
REASON_NAMES = (
    "REJECTED",
    "NOT_REVIEWED",
    "INFERRED",
    "ONE_KIND",
    "CHECK_FAILED",
    "NOT_EXERCISED",
    "NO_G4_PRODUCER",
)
SHOWN_NAMES = ("ok", "warning", "error", "stale", "unknown")
STANDING_NAMES = ("CONFIRMED", "SOURCE", "INFERRED", "UNKNOWN")
GUARD_NAMES = ("none", "ask", "deny")
OUTCOME_NAMES = ("UNKNOWN", "DONE", "FAILED", "NOT_RUN", "RECONCILED")


def find_tool(name: str) -> Path | None:
    explicit = os.environ.get(f"RATTLE_GATE_{name.upper().replace('-', '_')}")
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    found = shutil.which(name)
    if found:
        return Path(found)
    local = Path.home() / ".local" / "bin" / name
    return local if local.is_file() else None


def find_antt_lib(antt_bin: Path) -> Path | None:
    if (ROOT / ".rattle" / "antt" / "lib" / "src").is_dir():
        return (ROOT / ".rattle" / "antt" / "lib").resolve()
    env_root = os.environ.get("ANTT_ROOT")
    if env_root and (Path(env_root) / "lib" / "src").is_dir():
        return (Path(env_root) / "lib").resolve()
    resolved = antt_bin.resolve()
    for parent in resolved.parents:
        if (parent / "lib" / "src").is_dir():
            return parent / "lib"
        if (parent / "antt" / "lib" / "src").is_dir():
            return parent / "antt" / "lib"
    share = Path.home() / ".local" / "share" / "rattle" / "antt" / "lib"
    if (share / "src").is_dir():
        return share
    return None


def eval_nat_list(antt_bin: Path, workdir: Path, expr_name: str) -> list[int]:
    proc = subprocess.run(
        [str(antt_bin), "nf", "src/Conformance.antt", expr_name],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"antt nf {expr_name} failed:\n{proc.stderr}\n{proc.stdout}")
    lines = [
        line.strip()
        for line in proc.stdout.splitlines()
        if line.strip() and not line.lstrip().startswith("src/")
    ]
    if not lines:
        raise RuntimeError(f"antt nf {expr_name} produced no expression output")
    expr = " ".join(lines)
    return [int(tok) for tok in re.findall(r"\b\d+\b", expr)]


def build_table(antt_bin: Path | None = None) -> dict:
    antt = antt_bin or find_tool("antt")
    if antt is None:
        raise RuntimeError("`antt` binary not found")
    antt_lib = find_antt_lib(antt)
    if antt_lib is None:
        raise RuntimeError("AnTT standard library not found (set ANTT_ROOT or link .rattle)")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "rattle"
        shutil.copytree(RATTLE_DIR / "src", work / "src")
        project = {
            "name": "ontologyex_rattle",
            "mounts": {
                "std": str(antt_lib),
                "native": str(antt_lib / "native"),
            },
            "native-extensions": ["nat", "char", "string"],
        }
        (work / "antt-project.json").write_text(json.dumps(project, indent=2), encoding="utf-8")

        rollup_codes = eval_nat_list(antt, work, "rollup_codes")
        grade_codes = eval_nat_list(antt, work, "grade_codes")
        fusion_codes = eval_nat_list(antt, work, "fusion_codes")
        path_codes = eval_nat_list(antt, work, "path_codes")
        watermark_codes = eval_nat_list(antt, work, "watermark_codes")
        guardrail_codes = eval_nat_list(antt, work, "guardrail_codes")
        intent_codes = eval_nat_list(antt, work, "intent_codes")

    rollup_seqs = [
        list(seq)
        for length in range(4)
        for seq in itertools.product(range(10), repeat=length)
    ]
    if len(rollup_codes) != len(rollup_seqs):
        raise RuntimeError(f"rollup length mismatch: {len(rollup_codes)} != {len(rollup_seqs)}")
    rollup_rows = [[seq, HEALTH_NAMES[code]] for seq, code in zip(rollup_seqs, rollup_codes)]

    grade_seqs = [list(flags) for flags in itertools.product((0, 1), repeat=6)]
    if len(grade_codes) != len(grade_seqs):
        raise RuntimeError(f"grade length mismatch: {len(grade_codes)} != {len(grade_seqs)}")
    grade_rows = [
        [flags, GRADE_NAMES[code // 10], REASON_NAMES[code % 10]]
        for flags, code in zip(grade_seqs, grade_codes)
    ]

    fusion_seqs = [
        list(seq)
        for length in range(4)
        for seq in itertools.product(range(6), repeat=length)
    ]
    if len(fusion_codes) != len(fusion_seqs):
        raise RuntimeError(f"fusion length mismatch: {len(fusion_codes)} != {len(fusion_seqs)}")
    fusion_rows = [[seq, SHOWN_NAMES[code]] for seq, code in zip(fusion_seqs, fusion_codes)]

    path_seqs = [
        list(seq)
        for length in range(5)
        for seq in itertools.product(range(4), repeat=length)
    ]
    if len(path_codes) != len(path_seqs):
        raise RuntimeError(f"path length mismatch: {len(path_codes)} != {len(path_seqs)}")
    path_rows = [[seq, STANDING_NAMES[code]] for seq, code in zip(path_seqs, path_codes)]

    wm_pairs = [[r, n] for r in range(3) for n in range(2)]
    if len(watermark_codes) != len(wm_pairs):
        raise RuntimeError(f"watermark length mismatch: {len(watermark_codes)} != {len(wm_pairs)}")
    watermark_rows = [[pair, STANDING_NAMES[code]] for pair, code in zip(wm_pairs, watermark_codes)]

    guard_seqs = [list(flags) for flags in itertools.product((0, 1), repeat=6)]
    if len(guardrail_codes) != len(guard_seqs):
        raise RuntimeError(f"guardrail length mismatch: {len(guardrail_codes)} != {len(guard_seqs)}")
    guardrail_rows = [[flags, GUARD_NAMES[code]] for flags, code in zip(guard_seqs, guardrail_codes)]

    intent_pairs = [[e, l] for e in range(6) for l in (0, 1)]
    if len(intent_codes) != len(intent_pairs):
        raise RuntimeError(f"intent length mismatch: {len(intent_codes)} != {len(intent_pairs)}")
    intent_rows = [[pair, OUTCOME_NAMES[code]] for pair, code in zip(intent_pairs, intent_codes)]

    return {
        "kind": "BUSINESS_CONFORMANCE_TABLE",
        "execution_authorized": False,
        "rollup": rollup_rows,
        "grade": grade_rows,
        "fusion": fusion_rows,
        "path_standing": path_rows,
        "watermark": watermark_rows,
        "guardrail": guardrail_rows,
        "intent_outcomes": intent_rows,
    }


def _check_rust_guardrail_table(table: dict) -> int:
    """When `ontologyex-view` is compiled, also verify all 76 AnTT guardrail/intent rows against Rust."""
    sys.path.insert(0, str(ROOT / "ontology-extraction" / "scripts"))
    import native_view_bridge  # noqa: PLC0415

    binary = native_view_bridge.engine_binary("ontologyex-view")
    if not binary.is_file():
        return 0
    failures = 0
    for flags, expected_decision in table["guardrail"]:
        req = conformance.guardrail_case_request(flags)
        proc = subprocess.run(
            [str(binary), "guardrail"],
            input=json.dumps(req).encode("utf-8"),
            capture_output=True,
            timeout=15,
        )
        if proc.returncode != 0:
            print(f"rust guardrail failed on {flags}")
            failures += 1
            continue
        got = json.loads(proc.stdout)["decision"]
        if got != expected_decision:
            print(f"rust guardrail {flags}: expected {expected_decision}, got {got}")
            failures += 1
    for (ending, later), expected_outcome in table["intent_outcomes"]:
        req = {
            "execution_authorized": False,
            "tool": "mcp__unmodeled__ping",
            "arguments": {},
            "guards": [],
            "models": {},
            "intent_journal": conformance.intent_journal_for_pair(ending, later),
            "since": "2026-12-17T00:00:00Z",
        }
        proc = subprocess.run(
            [str(binary), "guardrail"],
            input=json.dumps(req).encode("utf-8"),
            capture_output=True,
            timeout=15,
        )
        if proc.returncode != 0:
            print(f"rust intent outcomes failed on {(ending, later)}")
            failures += 1
            continue
        got = json.loads(proc.stdout)["outcomes"][0]["outcome"]
        if got != expected_outcome:
            print(f"rust intent {(ending, later)}: expected {expected_outcome}, got {got}")
            failures += 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    table = build_table()
    if args == ["table"]:
        print(json.dumps(table))
        return 0
    if args in ([], ["check"]):
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fh:
            json.dump(table, fh)
            tmp_path = Path(fh.name)
        try:
            rc_py = conformance.check(tmp_path)
            rc_rust = _check_rust_guardrail_table(table)
            return 1 if (rc_py or rc_rust) else 0
        finally:
            tmp_path.unlink(missing_ok=True)
    raise SystemExit("usage: rattle_conformance.py [check | table]")


if __name__ == "__main__":
    raise SystemExit(main())

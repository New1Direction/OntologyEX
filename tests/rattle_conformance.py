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

    return {
        "kind": "BUSINESS_CONFORMANCE_TABLE",
        "execution_authorized": False,
        "rollup": rollup_rows,
        "grade": grade_rows,
        "fusion": fusion_rows,
        "path_standing": path_rows,
        "watermark": watermark_rows,
    }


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
            return conformance.check(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)
    raise SystemExit("usage: rattle_conformance.py [check | table]")


if __name__ == "__main__":
    raise SystemExit(main())

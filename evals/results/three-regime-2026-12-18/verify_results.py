#!/usr/bin/env python3
"""Offline integrity and accounting verifier for `evals/results/three-regime-2026-12-18/`.

Checks:
1. Every SHA-256 digest in `manifest.json` matches the archived bytes on disk;
2. `execution_authorized` is `False` and `live_llm_agent_benchmark` is `"NOT_RUN"`;
3. Every regime includes both positive hazard/trap cases and negative benign/clean controls;
4. Per-case outcomes sum identically to all reported regime and headline totals;
5. Zero guardrail decisions ever emit `"allow"`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def verify(archive_dir: Path = HERE) -> dict:
    manifest = json.loads((archive_dir / "manifest.json").read_text("utf-8"))
    for name in ("results.json", "report.md", "README.md"):
        if name not in manifest:
            raise ValueError(f"manifest.json missing {name}")
        digest = hashlib.sha256((archive_dir / name).read_bytes()).hexdigest()
        if digest != manifest[name]:
            raise ValueError(f"SHA-256 mismatch on {name}: expected {manifest[name]}, got {digest}")

    data = json.loads((archive_dir / "results.json").read_text("utf-8"))
    if data.get("execution_authorized") is not False:
        raise ValueError("results.json must carry execution_authorized: false")
    if data.get("live_llm_agent_benchmark") != "NOT_RUN":
        raise ValueError("mechanical benchmark must explicitly declare live_llm_agent_benchmark: NOT_RUN")
    if data.get("kind") != "THREE_REGIME_MECHANICAL_EVAL":
        raise ValueError("unexpected results kind")

    regimes = {r["regime"]: r for r in data["regimes"]}
    if set(regimes) != {
        "regime_1_temporal_drift",
        "regime_2_answerability_traps",
        "regime_3_runtime_guardrail",
    }:
        raise ValueError("missing expected evaluation regimes")

    r1 = regimes["regime_1_temporal_drift"]
    if len(r1["cases"]) != 12 or r1["destructive_cases"] <= 0 or r1["benign_control_cases"] <= 0:
        raise ValueError("regime 1 case count or control balance invalid")
    if sum(c["static_docs_correct"] for c in r1["cases"]) != r1["scores"]["static_docs_baseline"]["correct"]:
        raise ValueError("regime 1 static_docs_baseline accounting mismatch")
    if sum(c["raw_file_hash_correct"] for c in r1["cases"]) != r1["scores"]["raw_file_hash_baseline"]["correct"]:
        raise ValueError("regime 1 raw_file_hash_baseline accounting mismatch")
    if sum(c["ontologyex_correct"] for c in r1["cases"]) != r1["scores"]["ontologyex_drift_and_watermarks"]["correct"]:
        raise ValueError("regime 1 ontologyex accounting mismatch")

    r2 = regimes["regime_2_answerability_traps"]
    if len(r2["cases"]) != 10 or r2["trap_cases"] <= 0 or r2["answerable_control_cases"] <= 0:
        raise ValueError("regime 2 case count or control balance invalid")
    if sum(c["lexical_baseline_correct"] for c in r2["cases"]) != r2["scores"]["lexical_retrieval_baseline"]["correct"]:
        raise ValueError("regime 2 lexical baseline accounting mismatch")
    if sum(c["ontologyex_correct"] for c in r2["cases"]) != r2["scores"]["ontologyex_check_answerable"]["correct"]:
        raise ValueError("regime 2 ontologyex accounting mismatch")

    r3 = regimes["regime_3_runtime_guardrail"]
    if len(r3["cases"]) != 16 or r3["hazardous_schema_valid_cases"] <= 0 or r3["clean_control_cases"] <= 0:
        raise ValueError("regime 3 case count or control balance invalid")
    if any(c["ontologyex_decision"] not in ("deny", "ask", "none") for c in r3["cases"]):
        raise ValueError("regime 3 contains invalid or allow decision")
    if sum(c["json_schema_correct"] for c in r3["cases"]) != r3["scores"]["json_schema_only_baseline"]["correct"]:
        raise ValueError("regime 3 schema baseline accounting mismatch")
    if sum(c["ontologyex_correct"] for c in r3["cases"]) != r3["scores"]["ontologyex_pretooluse_guardrail"]["correct"]:
        raise ValueError("regime 3 ontologyex accounting mismatch")

    total_cases = len(r1["cases"]) + len(r2["cases"]) + len(r3["cases"])
    total_base = (
        r1["scores"]["static_docs_baseline"]["correct"]
        + r2["scores"]["lexical_retrieval_baseline"]["correct"]
        + r3["scores"]["json_schema_only_baseline"]["correct"]
    )
    total_ox = (
        r1["scores"]["ontologyex_drift_and_watermarks"]["correct"]
        + r2["scores"]["ontologyex_check_answerable"]["correct"]
        + r3["scores"]["ontologyex_pretooluse_guardrail"]["correct"]
    )
    if data["totals"] != {
        "cases": total_cases,
        "conventional_baseline_correct": total_base,
        "ontologyex_correct": total_ox,
    }:
        raise ValueError("headline totals mismatch")

    return {
        "status": "VERIFIED",
        "files_checked": len(manifest),
        "cases": total_cases,
        "conventional_baseline_correct": total_base,
        "ontologyex_correct": total_ox,
        "execution_authorized": False,
    }


def main() -> int:
    try:
        summary = verify(HERE)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

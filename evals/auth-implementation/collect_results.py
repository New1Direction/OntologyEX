#!/usr/bin/env python3
"""Merge frozen acceptance results with descriptive wrapper observations."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parent


def collect(work_dir):
    ROOT = Path(work_dir).resolve()
    config = json.loads((ROOT / "run-config.json").read_text())
    guide = (ROOT / "context/guide.md").read_text()
    rows, pending = [], []
    for run_id, assignment in config["runs"].items():
        directory = ROOT / "runs" / run_id
        if not (directory / "evaluation.json").exists():
            pending.append(run_id)
            continue
        evaluation = json.loads((directory / "evaluation.json").read_text())
        state = json.loads((directory / "state.json").read_text())
        trace = [json.loads(line) for line in (directory / "trace.jsonl").read_text().splitlines()]
        counted = [row for row in trace if row["counted"]]
        counts = Counter(row["request"]["op"] for row in counted)
        init = next(row for row in trace if row["request"]["op"] == "init")
        initial = json.loads(init["response"])
        context = initial.get("initial_context")
        if assignment["arm"] == "source":
            parity = context is None
        elif assignment["arm"] == "markdown":
            parity = context["text"] == guide
        else:
            native = context["response"]
            reconstructed = "# Authentication token lifecycle\n\n" + "\n\n".join(
                rule["statement"] for rule in native["entity"]["rules"]) + "\n"
            parity = reconstructed == guide
        native_log = directory / "ontology-audit.jsonl"
        native = [json.loads(line) for line in native_log.read_text().splitlines()] if native_log.exists() else []
        rows.append({
            "run_id": run_id, **assignment,
            "full_task_pass": evaluation["full_task_pass"],
            "passed_cases": evaluation["passed_cases"],
            "expected_cases": evaluation["expected_cases"],
            "failed_cases": [case for case in evaluation["cases"] if case["status"] != "passed"],
            "operations": state["operations"], "operation_counts": dict(counts),
            "public_check_calls": state["checks"],
            "returned_chars": state["returned_chars"], "init_chars": state["init_chars"],
            "request_chars": sum(len(json.dumps(row["request"], ensure_ascii=False)) for row in trace),
            "truncations": state["truncations"], "wall_seconds": state["wall_seconds"],
            "initial_context_matches_condition": parity and not init["truncated"],
            "native_bootstrap_queries": 1 if assignment["arm"] == "ontology" else 0,
            "additional_query_calls": counts.get("query", 0), "native_audit_calls": len(native),
            "native_audit_all_ok": all(row["status"] == "OK" for row in native),
            "patch_replays_exactly": evaluation["integrity"]["patch_replays_exactly"],
            "out_of_scope_changes": evaluation["integrity"]["out_of_scope_changes"],
            "changed_files": evaluation["integrity"]["changed_files"],
            "counter_reconciliation": evaluation["counter_reconciliation"],
            "patch_sha256": evaluation["patch_sha256"],
        })
    arms = {}
    for arm in ["source", "markdown", "ontology"]:
        selected = [row for row in rows if row["arm"] == arm]
        if selected:
            arms[arm] = {
                "runs": len(selected), "task_passes": sum(row["full_task_pass"] for row in selected),
                "passed_cases": sum(row["passed_cases"] for row in selected),
                "expected_cases": sum(row["expected_cases"] for row in selected),
                "operations": sum(row["operations"] for row in selected),
                "returned_chars": sum(row["returned_chars"] for row in selected),
                "init_chars": sum(row["init_chars"] for row in selected),
                "request_chars": sum(row["request_chars"] for row in selected),
                "truncations": sum(row["truncations"] for row in selected),
                "median_wall_seconds": statistics.median(row["wall_seconds"] for row in selected),
                "native_bootstrap_queries": sum(row["native_bootstrap_queries"] for row in selected),
                "additional_query_calls": sum(row["additional_query_calls"] for row in selected),
                "all_initial_context_deliveries_verified": all(row["initial_context_matches_condition"] for row in selected),
            }
    protocol = json.loads((ROOT / "protocol.json").read_text())
    bad_hashes = [name for name, expected in protocol["sha256"].items()
                  if not (ROOT / name).is_file() or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected]
    package = Path(__file__).resolve().parent
    for key, directory in (("code_sha256", package), ("kit_sha256", package.parents[1])):
        bad_hashes.extend(key + ":" + name for name, expected in protocol[key].items()
                          if not (directory / name).is_file() or hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected)
    result = {"mode": config["mode"], "solver_observations_are_historical": config["mode"] == "RECORDED_PATCH_REPLAY", "complete": not pending, "pending": pending, "frozen_input_mismatches": bad_hashes,
              "arms": arms, "runs": rows,
              "interpretation": "Descriptive within three tasks, two replicates each. Individual assertions are correlated. Characters are not tokens; wall time is scheduling-confounded; no dollar or token claim."}
    (ROOT / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    results = collect(args.work_dir)
    print(json.dumps({key: results[key] for key in ["complete", "pending", "frozen_input_mismatches", "arms"]}, indent=2))

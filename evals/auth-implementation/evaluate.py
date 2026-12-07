#!/usr/bin/env python3
"""Trusted, frozen behavioral scoring after an implementation is submitted."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

import runner

ROOT = Path(__file__).resolve().parent


def configure(work_dir):
    global ROOT
    runner.configure(work_dir)
    ROOT = runner.ROOT


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen_checks():
    runner.verify_inputs()
    from benchmark import check_runtime
    check_runtime(runner.PYTHON)


def candidate_integrity(repo, patch_path):
    manifest = json.loads((ROOT / "source-manifest.json").read_text())
    changed, invalid = [], []
    for name, expected in manifest.items():
        target = repo / name
        if expected["kind"] == "symlink":
            if not target.is_symlink() or target.readlink().as_posix() != expected["target"]:
                invalid.append(name)
            continue
        if not target.is_file() or target.is_symlink() or sha(target) != expected["sha256"]:
            changed.append(name)
    for target in runner.source_files(repo):
        name = target.relative_to(repo).as_posix()
        if name not in manifest:
            changed.append(name)
    for target in repo.rglob("*"):
        name = target.relative_to(repo).as_posix()
        if target.is_symlink() and name not in manifest:
            invalid.append(name)
    for name in changed:
        path = Path(name)
        if path.parts[:2] != ("backend", "app") or path.suffix != ".py":
            invalid.append(name)
    with tempfile.TemporaryDirectory(prefix="ontology-patch-replay-") as temporary:
        replay = Path(temporary) / "repo"
        from benchmark import apply_recorded_patch, copy_source
        copy_source(runner.BASE, replay, manifest)
        if patch_path.read_text():
            process = apply_recorded_patch(replay, patch_path)
            replay_ok, replay_detail = process.returncode == 0, process.stderr
        else:
            replay_ok, replay_detail = True, "empty patch"
        if replay_ok:
            names = sorted(set(changed) | set(manifest))
            for name in names:
                target, restored = repo / name, replay / name
                if target.is_symlink():
                    if not restored.is_symlink() or target.readlink() != restored.readlink():
                        replay_ok = False
                        replay_detail += "\nSymlink mismatch: " + name
                elif target.is_file():
                    if not restored.is_file() or target.read_bytes() != restored.read_bytes():
                        replay_ok = False
                        replay_detail += "\nContent mismatch: " + name
                elif restored.exists():
                    replay_ok = False
                    replay_detail += "\nExistence mismatch: " + name
    return {"changed_files": sorted(set(changed)), "out_of_scope_changes": sorted(set(invalid)),
            "patch_replays_exactly": replay_ok, "replay_detail": replay_detail[:3000]}


def score(run_id):
    frozen_checks()
    config = json.loads((ROOT / "run-config.json").read_text())
    assignment = config["runs"][run_id]
    directory = ROOT / "runs" / run_id
    state = json.loads((directory / "state.json").read_text())
    if not state["submitted"]:
        raise RuntimeError("Candidate has not submitted")
    result_path = directory / "evaluation.json"
    if result_path.exists():
        raise RuntimeError("Run already evaluated; use a new work directory for reexecution")
    integrity = candidate_integrity(directory / "repo", directory / "patch.diff")
    trace = [json.loads(line) for line in (directory / "trace.jsonl").read_text().splitlines()]
    counted = [row for row in trace if row["counted"]]
    # All accepted participant operations should have a corresponding count.
    reconciliation = {
        "trace_counted_operations": len(counted), "state_operations": state["operations"],
        "match": len(counted) == state["operations"],
        "within_budget": 0 <= state["operations"] <= runner.MAX_OPERATIONS,
        "state_checks": state["checks"],
        "trace_checks": sum(row.get("check_executed", row["request"]["op"] == "run_checks") for row in counted),
    }
    specs = json.loads((ROOT / "private/task_specs.json").read_text())
    spec = specs["tasks"][assignment["task_id"]]
    xml_path = directory / "acceptance.xml"
    xml_path.unlink(missing_ok=True)
    command = [str(runner.PYTHON), "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
               "--junitxml=" + str(xml_path), str(ROOT / "private" / spec["test_file"]),
               str(ROOT / "public/test_auth_smoke.py")]
    start = time.perf_counter()
    try:
        process = subprocess.run(command, cwd=directory / "repo", env=runner.environment(directory / "repo"),
                                 capture_output=True, text=True, timeout=60)
        exit_code, output, timed_out = process.returncode, process.stdout + process.stderr, False
    except subprocess.TimeoutExpired as exc:
        def decode(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else (value or "")
        exit_code, output, timed_out = None, decode(exc.stdout) + decode(exc.stderr), True
    (directory / "acceptance.log").write_text(output)
    cases = []
    if xml_path.exists():
        for case in ET.parse(xml_path).iter("testcase"):
            failure, error, skipped = case.find("failure"), case.find("error"), case.find("skipped")
            status = "error" if error is not None else "failed" if failure is not None else "skipped" if skipped is not None else "passed"
            cases.append({"name": case.attrib.get("name"), "classname": case.attrib.get("classname"), "status": status})
    expected_cases = spec["pytest_case_count"] + 5
    passed = sum(case["status"] == "passed" for case in cases)
    task_pass = (exit_code == 0 and len(cases) == expected_cases and passed == expected_cases
                 and integrity["patch_replays_exactly"] and not integrity["out_of_scope_changes"]
                 and reconciliation["match"] and reconciliation["within_budget"]
                 and reconciliation["state_checks"] == reconciliation["trace_checks"]
                 and 0 <= reconciliation["state_checks"] <= runner.MAX_CHECKS)
    result = {
        "run_id": run_id, **assignment, "patch_sha256": sha(directory / "patch.diff"),
        "full_task_pass": task_pass, "passed_cases": passed, "collected_cases": len(cases),
        "expected_cases": expected_cases, "exit_code": exit_code, "timed_out": timed_out,
        "evaluation_seconds": round(time.perf_counter() - start, 3),
        "integrity": integrity, "counter_reconciliation": reconciliation, "cases": cases,
    }
    runner.write_json(result_path, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    configure(args.work_dir)
    result = score(args.run)
    print(json.dumps({key: result[key] for key in ["run_id", "task_id", "arm", "replicate", "full_task_pass", "passed_cases", "expected_cases", "exit_code"]}))

#!/usr/bin/env python3
"""Verify the published historical record without executing archived code.

The archive is immutable evidence. This verifier and the portable harness were
written after the experiment and are not part of its frozen inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET
import zipfile


HERE = Path(__file__).resolve().parent
ARCHIVE_SHA256 = "08a12c3b0aa0e227fbca762f7a51eac6609126f3224c67fb85073e9b43e70df9"
PREFIX = "ontologyex-followup/"
READABLE_COPIES = {
    "report.md": "OntologyEX-auth-implementation-report.md",
    **{name: PREFIX + name for name in (
        "results.json", "final-verification.json", "final-audit.json", "coverage-comparison.json"
    )},
}
LABELS = {"source": "Source only", "markdown": "Source + Markdown", "ontology": "Source + OntologyEX"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(directory=HERE):
    directory = Path(directory)
    archive = directory / "evidence.zip"
    require(sha(archive.read_bytes()) == ARCHIVE_SHA256, "Historical archive SHA-256 changed")
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "Duplicate archive members")
        manifest = json.loads(z.read("manifest.json"))["files"]
        require(set(names) == set(manifest) | {"manifest.json"}, "Archive member set differs from manifest")
        for name, expected in manifest.items():
            data = z.read(name)
            require(len(data) == expected["bytes"] and sha(data) == expected["sha256"],
                    "Archive payload changed: " + name)
        for local, member in READABLE_COPIES.items():
            require((directory / local).read_bytes() == z.read(member), "Readable copy changed: " + local)

        def read(name):
            return json.loads(z.read(PREFIX + name))

        protocol = read("protocol.json")
        for name, expected in protocol["sha256"].items():
            require(sha(z.read(PREFIX + name)) == expected, "Frozen input changed: " + name)
        final = read("final-verification.json")
        require(sha(z.read(PREFIX + "protocol.json")) == final["protocol_sha256"], "Protocol digest mismatch")
        config, results = read("run-config.json"), read("results.json")
        require(results["complete"] and not results["pending"] and not results["frozen_input_mismatches"],
                "Recorded experiment incomplete")
        runs = {row["run_id"]: row for row in results["runs"]}
        require(len(runs) == len(results["runs"]) and set(runs) == set(config["runs"]), "Run inventory mismatch")
        unique_cases, executions = set(), 0
        for run_id, assignment in config["runs"].items():
            stem = "runs/" + run_id + "/"
            row, score, state = runs[run_id], read(stem + "evaluation.json"), read(stem + "state.json")
            require(all(row[key] == score[key] == value for key, value in assignment.items()),
                    run_id + ": assignment mismatch")
            require(sha(z.read(PREFIX + stem + "patch.diff")) == score["patch_sha256"] == row["patch_sha256"],
                    run_id + ": patch digest mismatch")
            cases = list(ET.fromstring(z.read(PREFIX + stem + "acceptance.xml")).iter("testcase"))
            passed = sum(not any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
                         for case in cases)
            require(passed == len(cases) == score["passed_cases"] == score["expected_cases"] == row["passed_cases"],
                    run_id + ": XML/score mismatch")
            require(score["full_task_pass"] and row["full_task_pass"] and state["submitted"]
                    and score["integrity"]["patch_replays_exactly"] and not score["integrity"]["out_of_scope_changes"],
                    run_id + ": recorded acceptance gate failed")
            unique_cases.update((case.get("classname"), case.get("name")) for case in cases)
            executions += len(cases)
            trace = [json.loads(line) for line in z.read(PREFIX + stem + "trace.jsonl").splitlines()]
            counted = [event for event in trace if event["counted"]]
            checks = sum(event["request"]["op"] == "run_checks" for event in counted)
            require(len(counted) == state["operations"] == row["operations"] <= protocol["limits"]["operations_per_run"],
                    run_id + ": operation budget mismatch")
            require(checks == state["checks"] == row["public_check_calls"] <= protocol["limits"]["public_check_calls_per_run"],
                    run_id + ": public-check budget mismatch")
            require(sum(event["returned_chars"] for event in trace if event["request"]["op"] == "init") == row["init_chars"],
                    run_id + ": initialization character count mismatch")
            require(sum(event["returned_chars"] for event in counted) == row["returned_chars"],
                    run_id + ": ordinary character count mismatch")
            require(not any(event["truncated"] for event in trace), run_id + ": unexpected truncation")
        for arm, summary in results["arms"].items():
            selected = [row for row in runs.values() if row["arm"] == arm]
            require(len(selected) == summary["runs"], arm + ": run count mismatch")
            require(sum(row["full_task_pass"] for row in selected) == summary["task_passes"], arm + ": pass count mismatch")
            for key in ("passed_cases", "expected_cases", "operations", "returned_chars", "init_chars", "request_chars",
                        "native_bootstrap_queries", "additional_query_calls", "truncations"):
                require(sum(row[key] for row in selected) == summary[key], arm + ": aggregate mismatch: " + key)
            require(statistics.median(row["wall_seconds"] for row in selected) == summary["median_wall_seconds"],
                    arm + ": median mismatch")
        return {
            "archive_sha256": ARCHIVE_SHA256, "payload_files": len(manifest),
            "frozen_inputs": len(protocol["sha256"]), "runs": len(runs),
            "unique_cases": len(unique_cases), "case_executions": executions,
            "protocol": protocol, "results": results,
        }


def render_summary(verified):
    protocol, results = verified["protocol"], verified["results"]
    rows = []
    for arm in ("source", "markdown", "ontology"):
        item = results["arms"][arm]
        rows.append(f'| {LABELS[arm]} | {item["task_passes"]}/{item["runs"]} | '
                    f'{item["passed_cases"]}/{item["expected_cases"]} | {item["operations"]} | '
                    f'{item["returned_chars"] + item["init_chars"]:,} |')
    return f'''<!-- Generated by verify_record.py --write-summary from the archived record. -->
# Authentication implementation results — December 6, 2026

**All three conditions passed every implementation task. This experiment found
no accuracy advantage from OntologyEX or the matched Markdown guide.**

| Condition | Successful implementations | Passed check executions | Counted operations | Response characters including initialization |
| --- | ---: | ---: | ---: | ---: |
{chr(10).join(rows)}

There were {verified["runs"]} fresh solver sessions: three implementation tasks,
three conditions and two repetitions per condition. The {verified["unique_cases"]}
unique test cases were reused, producing {verified["case_executions"]} correlated
case executions. They are not independent task samples. Each patch starts from
the same unchanged source and is an independent alternative.

Both context conditions received the complete same guide before their counted
work. OntologyEX performed {results["arms"]["ontology"]["native_bootstrap_queries"]} automatic native queries at initialization and
received {results["arms"]["ontology"]["additional_query_calls"]} further queries. Fewer counted operations therefore do not
establish lower total cost; both context conditions received more response text.
Model token usage and dollar cost were not measured, and shared-host scheduling
confounds elapsed time. The curated graph improved declared relationship coverage;
that is neither measured runtime impact nor demonstrated implementation benefit.

## Read and reproduce

- [Original report](report.md): design, tasks, results, caveats and all runs.
- [Machine-readable results](results.json): per-arm and per-run observations.
- [Original evidence archive](evidence.zip): frozen protocol and prompts, original
  runner and evaluator, full traces, all accepted patches, tests, reference
  patches, audit logs, environment records and third-party license notices.
- [Final verification](final-verification.json) and [independent agent audit](final-audit.json):
  recorded internal consistency checks, not an external attestation.
- [Coverage comparison](coverage-comparison.json): a separate graph probe that was
  never shown to the solving agents.
- [Portable harness](../../auth-implementation/README.md): replay accepted patches
  and execute their checks in a new directory, or prepare a new controlled trial.
- [Curated workflow example](../../../examples/auth-workflow/README.md): reusable
  source-cited facts, matched guide and native bundle.

Verify the record without running any application or archived Python code:

```bash
python evals/results/auth-implementation-2026-12-06/verify_record.py
```

The verifier checks the archive checksum, all {verified["payload_files"]} payload
hashes, {verified["frozen_inputs"]} frozen inputs, readable copies, acceptance XML,
patch hashes, run assignments, operation accounting and aggregate numbers.
Patch execution is a separate command in the portable harness.

## Provenance boundary

Source: [`fastapi/full-stack-fastapi-template`](https://github.com/fastapi/full-stack-fastapi-template/tree/{protocol["source_commit"]})
at `{protocol["source_commit"]}`. Original OntologyEX runtime:
[`{protocol["ontologyex_commit"][:7]}`](https://github.com/New1Direction/OntologyEX/tree/{protocol["ontologyex_commit"]}).
The report uses America/Los_Angeles dates; execution records use UTC.

`evidence.zip` is byte-for-byte the completed experiment's original archive:

```text
{ARCHIVE_SHA256}  evidence.zip
```

The five readable JSON/Markdown copies beside it are also byte-for-byte copies
of archived files. This index, its verifier, the portable harness and the example's
portable helper scripts were added after the experiment. They are not the original
frozen runner and did not produce the historical solver metrics. The archive retains
historical workspace paths and its original reconstruction notes; use the new
portable instructions for fresh execution. Replays preserve the accepted patches,
but cannot recreate the unrecorded model backend or original solver sessions.

All source in the record is from public repositories; runtime accounts and keys
are synthetic test fixtures. No installed environment, interpreter, or full candidate
checkout is included. The archive includes the upstream MIT license notices.
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-summary", action="store_true", help="regenerate the recorded results index")
    args = parser.parse_args()
    try:
        verified = verify()
        summary = render_summary(verified)
        if args.write_summary:
            (HERE / "README.md").write_text(summary, encoding="utf-8")
        else:
            require((HERE / "README.md").read_text(encoding="utf-8") == summary,
                    "Summary drifted; run verify_record.py --write-summary")
    except (ValueError, OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        parser.exit(1, f"Record verification failed: {exc}\n")
    print(json.dumps({"verified": True, **{key: value for key, value in verified.items()
                                         if key not in ("protocol", "results")}}, indent=2))


if __name__ == "__main__":
    main()

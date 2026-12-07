#!/usr/bin/env python3
"""Prepare fresh trials or reexecute archived patches, without model API calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

PACKAGE = Path(__file__).resolve().parent
KIT = PACKAGE.parents[1]
SOURCE_COMMIT = "f4bcfaba7c85be3c6332cc74a20819f586dcdbc6"
ARCHIVE_SHA256 = "08a12c3b0aa0e227fbca762f7a51eac6609126f3224c67fb85073e9b43e70df9"
ARCHIVE = KIT / "evals/results/auth-implementation-2026-12-06/evidence.zip"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_source(source, manifest, *, exact=False):
    """Verify every tracked entry, including the four dangling skill symlinks."""
    failures = []
    for name, expected in manifest.items():
        path = source / name
        # Never read through a directory symlink, even if its destination exists.
        parents_ok = all(not p.is_symlink() for p in path.parents if p != source and p.is_relative_to(source))
        if expected["kind"] == "symlink":
            ok = parents_ok and path.is_symlink() and path.readlink().as_posix() == expected["target"]
        else:
            ok = parents_ok and path.is_file() and not path.is_symlink() and sha(path) == expected["sha256"]
        if not ok:
            failures.append(name)
    if exact:
        failures.extend(path.relative_to(source).as_posix() for path in source.rglob("*")
                        if (path.is_file() or path.is_symlink()) and path.relative_to(source).as_posix() not in manifest)
    if failures:
        raise ValueError("Source differs from pinned manifest: " + ", ".join(failures))


def apply_recorded_patch(repo, patch, *, check=False):
    # A disposable work directory may itself be under the OntologyEX checkout.
    # Prevent Git from discovering that parent repository and ignoring paths.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(repo.resolve().parent)
    command = ["git", "apply"] + (["--check"] if check else []) + [str(patch.resolve())]
    return subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True, timeout=15)


def copy_source(source, target, manifest):
    """Copy only pinned entries; ignore untracked files, virtualenvs and Git data."""
    target.mkdir(parents=True)
    for name, expected in manifest.items():
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if expected["kind"] == "symlink":
            destination.symlink_to(expected["target"])
        else:
            shutil.copyfile(source / name, destination)


def check_runtime(python):
    expected = read_json(PACKAGE / "installed-versions.json")
    script = "import importlib.metadata,json,sys;names=json.loads(sys.argv[1]);print(json.dumps({'python_version':sys.version.split()[0],'package_versions':{n:importlib.metadata.version(n) for n in names}}))"
    result = subprocess.run([str(python), "-c", script, json.dumps(list(expected["package_versions"]))],
                            capture_output=True, text=True, timeout=30, check=True)
    actual = json.loads(result.stdout)
    if actual != expected:
        raise ValueError("Use CPython 3.14.10 and the recorded dependency versions; see README.md")
    return actual


def prepare(source, work_dir, python, *, mode="FRESH_MODEL_SESSIONS", only=None):
    source, work_dir = Path(source).resolve(), Path(work_dir).resolve()
    # Do not resolve the interpreter symlink: its venv location controls sys.prefix.
    python = Path(os.path.abspath(python))
    if work_dir.exists() and any(work_dir.iterdir()):
        raise ValueError("Work directory must be new or empty; existing runs are never overwritten")
    if work_dir == source or work_dir.is_relative_to(source) or source.is_relative_to(work_dir):
        raise ValueError("Source and work directory must not contain one another")
    manifest = read_json(PACKAGE / "source-manifest.json")
    check_source(source, manifest)
    runtime = check_runtime(python)
    context = KIT / "examples/auth-workflow"
    for name in ("bundle.json", "guide.md"):
        if not (context / name).is_file():
            raise ValueError("Missing curated example: " + str(context / name))
    config = read_json(PACKAGE / "run-config.json")
    if only:
        unknown = set(only) - set(config["runs"])
        if unknown:
            raise ValueError("Unknown run IDs: " + ", ".join(sorted(unknown)))
        config["runs"] = {key: value for key, value in config["runs"].items() if key in only}
        config["schedule"] = [[key for key in group if key in only] for group in config["schedule"]]
        config["schedule"] = [group for group in config["schedule"] if group]
    config.update(runtime_python=str(python), mode=mode,
                  historical_ontologyex_commit=config.pop("ontologyex_commit"),
                  portable_harness="evals/auth-implementation", model_driver="external; record separately")
    work_dir.mkdir(parents=True, exist_ok=True)
    copy_source(source, work_dir / "source", manifest)
    for name in ("tasks-public.json", "source-manifest.json"):
        shutil.copyfile(PACKAGE / name, work_dir / name)
    for name in ("public", "private"):
        shutil.copytree(PACKAGE / name, work_dir / name,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    (work_dir / "context").mkdir()
    for name in ("bundle.json", "guide.md"):
        shutil.copyfile(context / name, work_dir / "context" / name)
    write_json(work_dir / "run-config.json", config)
    write_json(work_dir / "runtime.json", runtime)
    for run_id in config["runs"]:
        copy_source(work_dir / "source", work_dir / "runs" / run_id / "repo", manifest)
    asset_paths = [work_dir / name for name in ("run-config.json", "tasks-public.json", "source-manifest.json", "runtime.json")]
    asset_paths += [p for directory in ("public", "private", "context")
                    for p in (work_dir / directory).rglob("*") if p.is_file()]
    code_paths = [PACKAGE / name for name in ("benchmark.py", "runner.py", "evaluate.py", "collect_results.py")]
    native_paths = sorted((KIT / "ontology-extraction/scripts").rglob("*.py"))
    protocol = {
        "kind": "PORTABLE_AUTH_IMPLEMENTATION_REEXECUTION", "mode": mode,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit": SOURCE_COMMIT,
        "historical_evidence_sha256": ARCHIVE_SHA256,
        "sha256": {p.relative_to(work_dir).as_posix(): sha(p) for p in sorted(asset_paths)},
        "code_sha256": {p.name: sha(p) for p in code_paths},
        "kit_sha256": {p.relative_to(KIT).as_posix(): sha(p) for p in native_paths},
        "note": "New portable inputs, not the original frozen experiment. Historical evidence is unchanged.",
    }
    write_json(work_dir / "protocol.json", protocol)
    return config


def replay(args):
    archive = args.evidence.resolve()
    if sha(archive) != ARCHIVE_SHA256:
        raise ValueError("Historical evidence archive hash differs from the published record")
    config = prepare(args.source, args.work_dir, args.python, mode="RECORDED_PATCH_REPLAY", only=args.only)
    work_dir = args.work_dir.resolve()
    import evaluate
    evaluate.configure(work_dir)
    results = []
    with zipfile.ZipFile(archive) as evidence:
        for run_id in config["runs"]:
            directory = work_dir / "runs" / run_id
            # Read an explicit allowlist, never extract arbitrary archive paths.
            for name in ("patch.diff", "state.json", "trace.jsonl", "answer.json", "ontology-audit.jsonl"):
                member = "ontologyex-followup/runs/" + run_id + "/" + name
                if member in evidence.namelist():
                    (directory / name).write_bytes(evidence.read(member))
            patch = directory / "patch.diff"
            apply_recorded_patch(directory / "repo", patch, check=True).check_returncode()
            apply_recorded_patch(directory / "repo", patch).check_returncode()
            result = evaluate.score(run_id)
            results.append(result)
            print(f"{run_id}: {result['passed_cases']}/{result['expected_cases']} ({'PASS' if result['full_task_pass'] else 'FAIL'})", file=sys.stderr, flush=True)
    import collect_results
    collected = collect_results.collect(work_dir)
    summary = {"mode": "RECORDED_PATCH_REPLAY", "model_calls": 0,
               "archive_sha256": ARCHIVE_SHA256, "selected_runs": len(results),
               "full_task_passes": sum(result["full_task_pass"] for result in results),
               "passed_cases": sum(result["passed_cases"] for result in results),
               "expected_cases": sum(result["expected_cases"] for result in results),
               "frozen_input_mismatches": collected["frozen_input_mismatches"],
               "note": "Tests executed afresh. Solver traces, operation counts and solver timing are historical, not remeasured model outcomes."}
    write_json(work_dir / "reexecution.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "replay"):
        command = commands.add_parser(name)
        command.add_argument("--source", type=Path, required=True, help="Checkout matching all pinned source entries")
        command.add_argument("--work-dir", type=Path, required=True)
        command.add_argument("--python", type=Path, required=True, help="Recorded CPython 3.14.10 environment")
        command.add_argument("--only", nargs="+", help="Optional run IDs; omitted means all 18")
        if name == "replay":
            command.add_argument("--evidence", type=Path, default=ARCHIVE)
    command = commands.add_parser("evaluate")
    command.add_argument("--work-dir", required=True, type=Path)
    command.add_argument("--run", help="Omit to evaluate every submitted run")
    command = commands.add_parser("report")
    command.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        config = prepare(args.source, args.work_dir, args.python, only=args.only)
        result = {"prepared": str(args.work_dir.resolve()), "runs": list(config["runs"]), "mode": config["mode"]}
    elif args.command == "replay":
        result = replay(args)
    elif args.command == "evaluate":
        import evaluate
        evaluate.configure(args.work_dir)
        runs = [args.run] if args.run else list(read_json(args.work_dir / "run-config.json")["runs"])
        result = [evaluate.score(run) for run in runs]
    else:
        import collect_results
        result = collect_results.collect(args.work_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.command == "replay" and (result["full_task_passes"] != result["selected_runs"] or result["frozen_input_mismatches"]):
        return 1
    if args.command == "evaluate" and not all(item["full_task_pass"] for item in result):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

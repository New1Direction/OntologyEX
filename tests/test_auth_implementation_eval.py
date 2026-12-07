"""Portable harness integrity without installing or executing the FastAPI app."""
from contextlib import ExitStack
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[1] / "evals/auth-implementation"
sys.path.insert(0, str(PACKAGE))
benchmark = importlib.import_module("benchmark")
runner = importlib.import_module("runner")
evaluator = importlib.import_module("evaluate")


class PortableAuthEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.source = self.root / "input"
        (self.source / "backend/app").mkdir(parents=True)
        (self.source / "backend/app/module.py").write_text("value = 1\n")
        (self.source / "README.md").write_text("pinned fixture\n")
        (self.source / "skill").symlink_to(".venv/missing/skill")
        self.manifest = {
            "backend/app/module.py": {"kind": "file", "sha256": benchmark.sha(self.source / "backend/app/module.py")},
            "README.md": {"kind": "file", "sha256": benchmark.sha(self.source / "README.md")},
            "skill": {"kind": "symlink", "target": ".venv/missing/skill"},
        }

    def prepared_fixture(self):
        kit = self.root / "kit"
        package = kit / "evals/auth-implementation"
        package.mkdir(parents=True)
        for name in ("runner.py", "benchmark.py", "evaluate.py", "collect_results.py", "tasks-public.json", "run-config.json"):
            shutil.copyfile(PACKAGE / name, package / name)
        benchmark.write_json(package / "source-manifest.json", self.manifest)
        for name in ("public", "private"):
            (package / name).mkdir()
            (package / name / "check.py").write_text("# fixture\n")
        context = kit / "examples/auth-workflow"
        context.mkdir(parents=True)
        (context / "guide.md").write_text("fixture\n")
        (context / "bundle.json").write_text("{}\n")
        scripts = kit / "ontology-extraction/scripts"
        scripts.mkdir(parents=True)
        (scripts / "native.py").write_text("# native fixture\n")
        self.stack.enter_context(patch.object(benchmark, "PACKAGE", package))
        self.stack.enter_context(patch.object(benchmark, "KIT", kit))
        self.stack.enter_context(patch.object(benchmark, "check_runtime", return_value={"python_version": "fixture", "package_versions": {}}))
        work = self.root / "arbitrary output directory"
        benchmark.prepare(self.source, work, sys.executable, only=["e03"])
        for key, value in (("ROOT", work), ("BASE", work / "source"), ("PACKAGE", package), ("KIT", kit), ("PYTHON", Path(sys.executable))):
            self.stack.enter_context(patch.object(runner, key, value))
        self.stack.enter_context(patch.object(evaluator, "ROOT", work))
        return work, package, kit

    def test_source_copy_preserves_dangling_symlinks_and_omits_untracked_files(self):
        (self.source / "untracked.txt").write_text("not part of source")
        benchmark.check_source(self.source, self.manifest)
        destination = self.root / "copied"
        benchmark.copy_source(self.source, destination, self.manifest)
        self.assertTrue((destination / "skill").is_symlink())
        self.assertEqual((destination / "skill").readlink().as_posix(), ".venv/missing/skill")
        self.assertFalse((destination / "untracked.txt").exists())
        benchmark.check_source(destination, self.manifest, exact=True)

    def test_source_hash_and_prepared_baseline_extras_are_rejected(self):
        (self.source / "README.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "README.md"):
            benchmark.check_source(self.source, self.manifest)
        (self.source / "README.md").write_text("pinned fixture\n")
        (self.source / "backend/app/extra.py").write_text("# extra")
        with self.assertRaisesRegex(ValueError, "extra.py"):
            benchmark.check_source(self.source, self.manifest, exact=True)

    def test_prepare_is_independent_of_cwd_and_refuses_overwrite(self):
        work, _, _ = self.prepared_fixture()
        self.assertTrue((work / "runs/e03/repo/backend/app/module.py").is_file())
        protocol = benchmark.read_json(work / "protocol.json")
        self.assertEqual(protocol["source_commit"], benchmark.SOURCE_COMMIT)
        self.assertTrue(protocol["created_at_utc"])
        self.assertIn("ontology-extraction/scripts/native.py", protocol["kit_sha256"])
        runner.verify_inputs()
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            benchmark.prepare(self.source, work, sys.executable, only=["e03"])

    def test_frozen_native_code_and_baseline_changes_stop_worker(self):
        work, _, kit = self.prepared_fixture()
        (kit / "ontology-extraction/scripts/native.py").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "kit_sha256"):
            runner.invoke("e03", [{"op": "init"}])
        (kit / "ontology-extraction/scripts/native.py").write_text("# native fixture\n")
        (work / "source/backend/app/extra.py").write_text("extra")
        with self.assertRaisesRegex(ValueError, "extra.py"):
            runner.invoke("e03", [{"op": "init"}])

    def test_worker_paths_cannot_escape_or_write_through_symlinks(self):
        outside = self.root / "secret.py"
        outside.write_text("hidden test")
        (self.source / "backend/app/escape.py").symlink_to(outside)
        (self.source / ".git").mkdir()
        (self.source / ".git/config").write_text("hidden config")
        (self.source / "inside-link").symlink_to(self.source / ".git/config")
        for path in ("../secret.py", str(outside), "backend/app/escape.py", "inside-link", ".git/config"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                runner.restricted_path(self.source, path)
        (self.source / "backend/app/alias.py").symlink_to(self.source / "backend/app/module.py")
        for path in ("README.md", "backend/app/data.json", "backend/app/alias.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                runner.restricted_path(self.source, path, write=True)

    def test_trace_consumed_budget_matches_state_at_rejection_boundaries(self):
        work, _, _ = self.prepared_fixture()
        self.stack.enter_context(patch.object(runner, "MAX_OPERATIONS", 2))
        results = runner.invoke("e03", [
            {"op": "list_files"}, {"op": "init"},
            {"op": "read_file", "args": {"path": "../private/test.py"}},
            {"op": "list_files"}, {"op": "list_files"},
            {"op": "submit", "args": {"summary": "fixture submission"}},
            {"op": "list_files"},
        ])
        trace = [json.loads(line) for line in (work / "runs/e03/trace.jsonl").read_text().splitlines()]
        state = benchmark.read_json(work / "runs/e03/state.json")
        self.assertEqual([row["counted"] for row in trace], [False, False, True, True, False, False, False])
        self.assertEqual(sum(row["counted"] for row in trace), state["operations"])
        self.assertTrue(state["submitted"])
        self.assertIn("run already submitted", results[-1]["result"])

    def test_check_execution_count_excludes_rejected_sixth_call(self):
        work, _, _ = self.prepared_fixture()
        self.stack.enter_context(patch.object(runner, "run_tests", return_value={"exit_code": 0, "output": "fixture"}))
        runner.invoke("e03", [{"op": "init"}] + [{"op": "run_checks"} for _ in range(6)])
        trace = [json.loads(line) for line in (work / "runs/e03/trace.jsonl").read_text().splitlines()]
        state = benchmark.read_json(work / "runs/e03/state.json")
        self.assertEqual(state["checks"], 5)
        self.assertEqual(state["operations"], 6)
        self.assertEqual(sum(row["check_executed"] for row in trace), 5)

    def test_patch_replay_preserves_empty_files_and_missing_final_newline_under_parent_git(self):
        self.stack.enter_context(patch.object(runner, "BASE", self.source))
        parent = self.root / "parent"
        parent.mkdir()
        subprocess.run(["git", "init", "-q", str(parent)], check=True, capture_output=True)
        candidate = parent / "nested/candidate"
        benchmark.copy_source(self.source, candidate, self.manifest)
        (candidate / "backend/app/module.py").write_text("value = 2")
        (candidate / "backend/app/helper.py").write_text("value = 3")
        (candidate / "backend/app/__init__.py").write_text("")
        difference, changed = runner.patch_for(candidate)
        self.assertEqual(len(changed), 3)
        patch_file = self.root / "answer.patch"
        patch_file.write_text(difference)
        replay = parent / "nested/replay"
        benchmark.copy_source(self.source, replay, self.manifest)
        process = benchmark.apply_recorded_patch(replay, patch_file)
        self.assertEqual(process.returncode, 0, process.stderr)
        for name in changed:
            self.assertEqual((candidate / name).read_bytes(), (replay / name).read_bytes())

    def test_candidate_integrity_rejects_unexpected_symlinks(self):
        work, _, _ = self.prepared_fixture()
        repo = work / "runs/e03/repo"
        (repo / "backend/app/alias.py").symlink_to("module.py")
        patch_file = work / "runs/e03/patch.diff"
        patch_file.write_text("")
        result = evaluator.candidate_integrity(repo, patch_file)
        self.assertIn("backend/app/alias.py", result["out_of_scope_changes"])


if __name__ == "__main__":
    unittest.main()

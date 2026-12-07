"""The published context stays reproducible without a model or target-app runtime."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/auth-workflow"
spec = importlib.util.spec_from_file_location("auth_workflow_verify", EXAMPLE / "verify_context.py")
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class AuthWorkflowExampleTests(unittest.TestCase):
    def test_both_presentations_reproduce_the_checked_in_bytes(self):
        facts = json.loads((EXAMPLE / "facts.json").read_text(encoding="utf-8"))
        guide, bundle = verify.render(facts)
        self.assertEqual(guide.encode("utf-8"), (EXAMPLE / "guide.md").read_bytes())
        self.assertEqual((json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
                         (EXAMPLE / "bundle.json").read_bytes())

    def test_renderer_works_from_an_unrelated_directory_and_preserves_inputs(self):
        before = {name: (EXAMPLE / name).read_bytes() for name in ("facts.json", "guide.md", "bundle.json")}
        with tempfile.TemporaryDirectory(prefix="auth-context-") as directory:
            output = Path(directory) / "rendered context"
            command = [sys.executable, str(EXAMPLE / "render_context.py"), "--out", str(output)]
            completed = subprocess.run(command, cwd=directory, text=True, capture_output=True, timeout=15)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            for name, data in before.items():
                self.assertEqual((output / name).read_bytes(), data)
                self.assertEqual((EXAMPLE / name).read_bytes(), data)
            repeated = subprocess.run(command, cwd=directory, text=True, capture_output=True, timeout=15)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertIn("already exist", repeated.stderr)

    def test_native_tools_keep_parity_dependencies_and_unknowns(self):
        with tempfile.TemporaryDirectory(prefix="auth-native-") as directory:
            output = Path(directory) / "verification"
            result = verify.verify_native(EXAMPLE, output)
            self.assertTrue(result["root_get_entity_context"]["guide_exactly_reconstructed_from_native_rule_statements"])
            self.assertFalse(result["boundary"]["application_executed"])
            self.assertTrue((output / "native_read_audit.jsonl").is_file())

    def test_evidence_rejects_changed_content_and_invalid_spans(self):
        with tempfile.TemporaryDirectory(prefix="auth-evidence-") as directory:
            repo = Path(directory)
            (repo / "source.py").write_bytes(b"first\nsecond\n")
            evidence = {"source": "sample", "path": "source.py", "start_line": 2, "end_line": 2,
                        "span_sha256": hashlib.sha256(b"second\n").hexdigest()}
            facts = {"sources": [{"alias": "sample", "path": "source.py",
                                  "sha256": hashlib.sha256(b"first\nsecond\n").hexdigest()}],
                     "facts": [{"evidence": [evidence]}]}
            self.assertTrue(verify.verify_evidence(facts, repo)["all_hashes_match"])
            evidence["end_line"] = 3
            with self.assertRaisesRegex(ValueError, "outside source"):
                verify.verify_evidence(facts, repo)
            evidence["end_line"] = 2
            (repo / "source.py").write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "Source hash mismatch"):
                verify.verify_evidence(facts, repo)

    def test_failure_checks_remain_enabled_under_python_optimization(self):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); "
                  "from verify_context import require; require(False, 'verification stays enabled')")
        completed = subprocess.run([sys.executable, "-O", "-c", script, str(EXAMPLE)],
                                   cwd=tempfile.gettempdir(), text=True, capture_output=True, timeout=15)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("verification stays enabled", completed.stderr)


if __name__ == "__main__":
    unittest.main()

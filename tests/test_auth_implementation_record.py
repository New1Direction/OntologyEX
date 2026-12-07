"""Keep the published experiment and its generated summary internally consistent."""
import importlib.util
from pathlib import Path
import unittest


RECORD = Path(__file__).resolve().parents[1] / "evals/results/auth-implementation-2026-12-06"
SPEC = importlib.util.spec_from_file_location("auth_implementation_record", RECORD / "verify_record.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AuthenticationRecordTests(unittest.TestCase):
    def test_immutable_record_and_generated_summary_agree(self):
        verified = MODULE.verify()
        self.assertEqual((RECORD / "README.md").read_text(encoding="utf-8"), MODULE.render_summary(verified))


if __name__ == "__main__":
    unittest.main()

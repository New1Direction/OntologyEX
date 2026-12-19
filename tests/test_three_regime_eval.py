"""Continuous verification of the 38-case Three-Regime Mechanical System Benchmark."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "evals" / "results" / "three-regime-2026-12-18"
sys.path.insert(0, str(ROOT / "evals"))
import three_regime_eval  # noqa: E402

_ver_spec = importlib.util.spec_from_file_location(
    "ontologyex_three_regime_verify", ARCHIVE / "verify_results.py"
)
assert _ver_spec is not None and _ver_spec.loader is not None
verify_results = importlib.util.module_from_spec(_ver_spec)
_ver_spec.loader.exec_module(verify_results)


class ThreeRegimeEvalTests(unittest.TestCase):
    def test_archived_results_verify_offline(self) -> None:
        summary = verify_results.verify(ARCHIVE)
        self.assertEqual(summary["status"], "VERIFIED")
        self.assertEqual(summary["cases"], 38)
        self.assertEqual(summary["ontologyex_correct"], 38)
        self.assertFalse(summary["execution_authorized"])

    def test_live_re_execution_is_byte_identical_to_archive(self) -> None:
        self.assertEqual(three_regime_eval.check_archive(ARCHIVE), 0)


if __name__ == "__main__":
    unittest.main()

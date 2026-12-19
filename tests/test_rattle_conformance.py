"""Verify the AnTT / Rattle trust kernel (`proofs/rattle`) matches Python conformance."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import rattle_conformance as rc  # noqa: E402


class RattleConformanceTests(unittest.TestCase):
    def test_rattle_package_files_exist(self):
        for rel in (
            "proofs/rattle/antt-project.json",
            "proofs/rattle/gate.manifest",
            "proofs/rattle/src/Lib.antt",
            "proofs/rattle/src/Spec.antt",
            "proofs/rattle/src/Impl.antt",
            "proofs/rattle/src/Proof.antt",
            "proofs/rattle/src/Conformance.antt",
            "proofs/rattle/rattle/lib.rt",
            "proofs/rattle/README.md",
        ):
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_antt_normal_forms_match_python_conformance(self):
        require = os.environ.get("ONTOLOGYEX_REQUIRE_RATTLE") == "1"
        antt = rc.find_tool("antt")
        antt_lib = rc.find_antt_lib(antt) if antt else None
        if antt is None or antt_lib is None:
            if require:
                self.fail("ONTOLOGYEX_REQUIRE_RATTLE=1 set, but antt or AnTT stdlib is missing")
            self.skipTest("antt or AnTT stdlib not installed; CI runs this check")
        self.assertEqual(rc.main(["check"]), 0)


if __name__ == "__main__":
    unittest.main()

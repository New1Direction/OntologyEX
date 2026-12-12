"""Change reviews of real compiled candidates, including edits invisible in RDF."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "ontology-extraction/scripts"
sys.path.insert(0, str(SCRIPTS))
import domain_skill
import ontology_diff as diff
import rdf_export
from policy_check import DomainError

spec = importlib.util.spec_from_file_location("ontology_diff_payments", ROOT / "examples/payments-domain/demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class ChangeReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name) / "demo"
        demo.run(cls.root)
        cls.old = cls.root / "v1" / demo.NAME
        cls.new = cls.root / "v2" / demo.NAME

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name) / "workspace"
        shutil.copytree(self.root / "v1/workspace", self.work)
        self.contract = json.loads((self.work / "60-contract.json").read_bytes())
        self.tasks = yaml.safe_load((self.work / "30-task.yaml").read_bytes())

    def build(self):
        (self.work / "60-contract.json").write_text(json.dumps(self.contract))
        (self.work / "30-task.yaml").write_text(yaml.safe_dump(self.tasks))
        out = self.work.parent / demo.NAME
        domain_skill.build(self.work, out, self.root / "v1/repo")
        return out

    def test_payments_review_and_reverse(self):
        review = diff.compare(self.old, self.new)
        self.assertEqual(review, diff.compare(self.old, self.new))
        reverse = diff.compare(self.new, self.old)
        self.assertEqual(review["task_traces"]["after"], reverse["task_traces"]["before"])
        self.assertEqual(review["edges"]["added"], reverse["edges"]["removed"])
        self.assertEqual(len(review["edges"]["added"]), 2)
        self.assertEqual(review["status"], "REVIEW_REQUIRED")
        self.assertEqual(review["runtime_impact"], "UNKNOWN")
        self.assertFalse(review["execution_authorized"])
        self.assertNotIn(demo.LIMIT, json.dumps(review))
        body = diff.markdown(review)
        self.assertIn("amount_minor <= 1000", body)
        self.assertIn("← SUPPORTED_BY ← `rule:request-limit` → CONCERNS_TASK → `task:IssueRefund`", body)
        self.assertIn("Only the file hash changed", body)
        self.assertNotIn("E-MonetaryAmount", body)

    def test_check_only_change_even_when_rdf_is_identical(self):
        self.contract["rules"][0]["check"]["op"] = "gte"
        new = self.build()
        self.assertEqual(rdf_export.export([self.old]), rdf_export.export([new]))
        review = diff.compare(self.old, new)
        change, = review["changes"]
        self.assertEqual(change["fields"], ["check"])
        self.assertEqual(change["before"]["check"]["op"], "gt")
        self.assertEqual(change["after"]["check"]["op"], "gte")
        for side in ("before", "after"):
            trace, = review["task_traces"][side]
            self.assertTrue(trace["task"].endswith(":task:IssueRefund"))
            self.assertEqual(trace["path"][0]["relation"], "CONCERNS_TASK")

    def test_input_schema_and_boolean_are_not_conflated_with_integer(self):
        self.contract["inputs"]["IssueRefund"]["requester_authorized"] = "integer"
        rule = next(r for r in self.contract["rules"] if r["id"] == "authorization-required")
        rule["check"]["right"]["value"] = 1
        rule["status"] = "inferred"
        review = diff.compare(self.old, self.build())
        self.assertEqual([row["fields"] for row in review["changes"]],
                         [["check", "status"], ["input_schema"]])

    def test_blocker_rewire_uses_each_versions_links(self):
        self.contract["unknowns"][0]["task"] = "IssueRefund"
        self.contract["conflicts"] = [{"id": "contradiction", "task": "ApproveException",
                                       "statement": "A recorded disagreement.",
                                       "evidence": ["E-exception", "E-effect"]}]
        review = diff.compare(self.old, self.build())
        self.assertEqual([c["kind"] for c in review["changes"]], ["conflict", "unknown"])
        for side, name in (("before", "ApproveException"), ("after", "IssueRefund")):
            trace, = [t for t in review["task_traces"][side] if ":unknown:" in t["origin"]]
            self.assertTrue(trace["task"].endswith(":task:" + name))
            self.assertEqual(trace["path"][0]["target"], trace["task"])

    def test_definition_edit_and_unresolved_role(self):
        path = self.work / "20-domain.yaml"
        layer = yaml.safe_load(path.read_bytes())
        layer["classes"][1]["definition"] = "A private definition."
        path.write_text(yaml.safe_dump(layer))
        self.tasks["tasks"][0]["actor_roles"] = ["MissingRole"]
        review = diff.compare(self.old, self.build())
        self.assertNotIn("private definition", json.dumps(review))
        self.assertEqual(review["changes"][0]["fields"], ["definition"])
        self.assertEqual(review["unresolved_before"], [])
        self.assertTrue(review["unresolved_after"][0]["missing_target"].endswith(":MissingRole"))
        for traces in review["task_traces"].values():
            # A shared relation must not make the other class a dependency.
            self.assertTrue(all(t["task"].endswith(":IssueRefund") for t in traces))

    def test_cycle_is_bounded_and_omissions_counted(self):
        self.tasks["tasks"][0]["decomposes_to"] = ["ApproveException"]
        self.tasks["tasks"][1]["decomposes_to"] = ["IssueRefund"]
        self.contract["rules"][0]["check"] = None
        new = self.build()
        with patch.object(diff, "MAX_HOPS", 1), patch.object(diff, "MAX_TRACES_PER_TASK", 2):
            review = diff.compare(self.old, new)
        self.assertEqual(len(review["task_traces"]["after"]), 4)
        self.assertEqual(list(review["traces_omitted"]["after"].values()), [1, 1])
        self.assertIn("trace limits hide", diff.markdown(review))
        self.assertEqual(diff.OUTGOING | diff.INCOMING, rdf_export.RELATIONS)

    def test_scope_text_change_requires_review_without_making_up_links(self):
        with (self.work / "00-scope.md").open("a") as scope:
            scope.write("New scope constraint.\n")
        review = diff.compare(self.old, self.build())
        self.assertEqual(review["status"], "REVIEW_REQUIRED")
        self.assertEqual(review["model_fields"], ["authored_scope"])
        self.assertEqual(review["changes"], [])
        self.assertEqual(review["task_traces"], {"before": [], "after": []})

    def test_markdown_quotes_check_literals_as_data(self):
        rule = next(r for r in self.contract["rules"] if r["id"] == "captured-only")
        rule["check"]["right"]["value"] = "`\n## forged"
        body = diff.markdown(diff.compare(self.old, self.build()))
        self.assertNotIn("\n## forged", body)
        self.assertIn("\\u0060", body)

    def test_unrelated_scope_is_refused(self):
        self.contract["root_goal_id"] = "different"
        with self.assertRaisesRegex(DomainError, "unrelated"):
            diff.compare(self.old, self.build())

    def test_cli_exit_codes_and_tamper_refusal(self):
        def cli(other, *args):
            return subprocess.run([sys.executable, str(SCRIPTS / "ontology_diff.py"), self.old,
                                   other, *args], capture_output=True, text=True, timeout=15, cwd=self.work)

        same = cli(self.old, "--fail-on-change")
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual(json.loads(same.stdout)["status"], "UNCHANGED")
        self.assertEqual(cli(self.new).returncode, 0)
        result = cli(self.new, "--markdown", "--fail-on-change")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("REVIEW_REQUIRED", result.stdout)
        changed = self.build()
        (changed / "model.json").write_text("{}")
        refused = cli(changed, "--fail-on-change")
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, "")
        self.assertIn("bundle changed", refused.stderr)


if __name__ == "__main__":
    unittest.main()

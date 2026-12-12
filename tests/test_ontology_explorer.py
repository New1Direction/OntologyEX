"""Exercise the offline explorer and its installed, single-file output."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "ontology-extraction/scripts"
sys.path.insert(0, str(SCRIPTS))
import domain_skill as ds
import graph_view
import install
import ontology_explorer as explorer
from policy_check import DomainError, MAX_INTEGER

spec = importlib.util.spec_from_file_location("explorer_payments", ROOT / "examples/payments-domain/demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class ExplorerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.out = cls.root / "demo"
        demo.run(cls.out)
        cls.old = cls.out / "v1/payments-domain"
        cls.new = cls.out / "v2/payments-domain"

    def test_real_comparison_and_redaction(self):
        graph = explorer.inspect(self.new, previous=self.old)
        self.assertFalse(graph["execution_authorized"])
        self.assertEqual(graph["comparison"]["added_links"], 2)
        records = {n["local_id"]: n for n in graph["nodes"]}
        self.assertEqual(records["request-limit"]["change"], "added")
        self.assertEqual(records["request-limit"]["check"], "amount_minor <= 1000")
        self.assertEqual(records["exception-authority"]["kind"], "unknown")
        self.assertTrue(all("quote" not in n for n in graph["nodes"]))
        self.assertNotIn("def apply_refund(", json.dumps(graph))
        reverse = explorer.inspect(self.old, previous=self.new)
        self.assertEqual(len(reverse["comparison"]["removed"]), 2)
        self.assertNotIn("request-limit", {n["local_id"] for n in reverse["nodes"]})

    def test_installed_cli_reproduces_demo_from_unrelated_directory(self):
        installed = Path(install.install(self.root)["path"])
        cli = [sys.executable, str(installed / "scripts/ontology_explorer.py"), self.new,
               "--previous", self.old, "--include-quotes"]
        page = subprocess.check_output(cli, cwd=self.root, timeout=10)
        self.assertEqual(page, (self.out / "explorer.html").read_bytes())
        self.assertIn(b"def apply_refund(", page)
        self.assertIn(b"Content-Security-Policy", page)
        self.assertNotIn(b"innerHTML", page)
        self.assertIn(b"default-src 'none'", page)
        self.assertNotIn(str(self.root).encode(), page)

    def test_large_integer_and_script_text_survive_as_data(self):
        work = self.root / "changed"
        shutil.copytree(self.out / "v1/workspace", work)
        contract = json.loads((work / "60-contract.json").read_bytes())
        marker = "</script><script>throw Error('injected')</script>"
        rule = contract["rules"][0]
        rule["statement"] = marker
        rule["check"]["right"]["value"] = MAX_INTEGER
        (work / "60-contract.json").write_bytes(ds.canonical(contract))
        skill = self.root / demo.NAME
        ds.build(work, skill, self.out / "v1/repo")
        page = explorer.render(skill, previous=self.old)
        self.assertNotIn(marker, page)
        data = page.split('id="data" type="application/json">')[1].split("</script>")[0]
        record = next(n for n in json.loads(data)["nodes"] if n["local_id"] == rule["id"])
        self.assertEqual(record["statement"], marker)
        self.assertEqual(record["check"], f"amount_minor > {MAX_INTEGER}")
        self.assertEqual(record["previous_check"], "amount_minor > 0")

    def test_changed_or_unsubstantiated_citations_refused(self):
        manifest, model = graph_view.load_bundle(self.new)
        evidence = model["evidence"][0]
        for change in ({"quote": "altered"}, {"path": "../model.json"}, {"start_line": 0},
                       {"sha256": "d" * 64}):
            with self.subTest(change=change), self.assertRaises(DomainError):
                explorer._quotes(self.new, manifest, [{**evidence, **change}])
        with patch.object(explorer, "safe_file", return_value=b"changed"):
            with self.assertRaisesRegex(DomainError, "source changed"):
                explorer.inspect(self.new, include_quotes=True)

    def test_cli_refuses_tampered_bundle_without_partial_html(self):
        bad = self.root / "tampered"
        shutil.copytree(self.old, bad)
        (bad / "model.json").write_text("{}")
        run = subprocess.run([sys.executable, str(SCRIPTS / "ontology_explorer.py"), bad],
                             cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stdout, b"")
        self.assertIn(b"bundle changed", run.stderr)

    def _browser_page(self):
        chrome = shutil.which("chromium") or shutil.which("google-chrome")
        if not (chrome and importlib.util.find_spec("playwright")):
            if os.environ.get("ONTOLOGYEX_REQUIRE_BROWSER") == "1":
                self.fail("Playwright and Chrome are required")
            self.skipTest("requires Playwright and Chrome")
        from playwright.sync_api import sync_playwright
        playwright = self.enterContext(sync_playwright())
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.set_default_timeout(5000)
        return page

    def test_landing_page_matches_both_refund_evaluations(self):
        labels = {"CHECKS_PASS": "Pass", "CHECKS_FAIL": "Fail", "NEEDS_REVIEW": "Review"}
        results = []
        for version in ("v1", "v2"):
            evaluation = json.loads((self.out / version / "evaluation.json").read_bytes())
            results.append({case["id"]: case["status"] for case in evaluation["cases"]})

        page = self._browser_page()
        page.goto((ROOT / "index.html").as_uri())
        active = page.locator("[data-case]:visible")
        for width in (320, 930, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            for label, case_id in (("1,000", "at-new-cap"), ("Exception", "unknown-exception"),
                                   ("2,000", "exact-remainder")):
                with self.subTest(width=width, label=label):
                    page.locator("label", has_text=label).click()
                    self.assertEqual(active.get_attribute("data-case"), case_id)
                    self.assertEqual(active.locator(".version strong").all_inner_texts(),
                                     [labels[row[case_id]] for row in results])
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        active.locator("a.source").click()
        page.locator("h1", has_text="request-limit").wait_for()
        self.assertEqual(page.locator("blockquote").inner_text(), demo.LIMIT)

    def test_browser_navigation_filters_and_offline_boundary(self):
        page = self._browser_page()
        requests, errors = [], []
        page.on("request", lambda req: requests.append(req.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        url = (self.out / "explorer.html").as_uri()
        page.goto(url)
        self.assertEqual(page.locator("h1").inner_text(), "IssueRefund")
        for width in (390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.locator('#tree a[href="#rule:request-limit"]').click()
        page.locator("h1", has_text="request-limit").wait_for()
        self.assertIn("amount_minor <= 1000", page.locator("#details").inner_text())
        self.assertEqual(page.locator("blockquote").inner_text(), demo.LIMIT)
        page.locator("#details .source").click()
        page.locator("h1", has_text="E-request-limit").wait_for()
        page.go_back()
        page.locator("h1", has_text="request-limit").wait_for()
        page.get_by_role("button", name="Needs review").click()
        page.locator("h1", has_text="exception-authority").wait_for()
        self.assertEqual(page.locator("#index a").count(), 1)
        page.locator("#reset").click()
        page.locator("#search").fill("payments.py")
        self.assertEqual(page.locator("#index a").count(), 2)
        page.locator("#type").select_option("task")
        self.assertIn("No matches", page.locator("#index").inner_text())
        self.assertEqual(requests, [url])
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

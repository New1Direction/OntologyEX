"""Verify pyproject.toml, unified `ontologyex` CLI, multi-host installer, and manifests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ontologyex
from ontologyex import cli


class PackagingAndCliTests(unittest.TestCase):
    def test_manifests_parse_and_share_version(self):
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
        version = pyproject["project"]["version"]
        self.assertEqual(version, ontologyex.__version__)
        self.assertEqual(pyproject["project"]["scripts"]["ontologyex"], "ontologyex.cli:main")

        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text("utf-8"))
        mcp_server = json.loads((ROOT / "server.json").read_text("utf-8"))
        action = yaml.safe_load((ROOT / "action.yml").read_text("utf-8"))

        self.assertEqual(plugin["version"], version)
        self.assertEqual(market["plugins"][0]["version"], version)
        self.assertEqual(mcp_server["version"], version)
        self.assertEqual(action["runs"]["using"], "composite")

    def test_cli_help_version_and_subcommand_dispatch(self):
        self.assertEqual(cli.main(["--version"]), 0)
        self.assertEqual(cli.main(["--help"]), 0)
        self.assertEqual(cli.main(["unknown-subcommand"]), 2)
        self.assertEqual(cli.main(["impact", "--help"]), 0)
        self.assertEqual(cli.main(["up", "--help"]), 0)

    def test_multi_host_installer_writes_all_project_targets(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp" if Path("/private/tmp").is_dir() else None) as tmp:
            project = Path(tmp).resolve() / "sample-project"
            project.mkdir()
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT)}
            proc = subprocess.run(
                [sys.executable, "-m", "ontologyex.cli", "install", "--project", str(project), "--hosts", "all"],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            receipt = json.loads(proc.stdout)
            self.assertEqual(receipt["status"], "INSTALLED_PROJECT_FILES")
            self.assertEqual(receipt["host_activation"], "NOT_RUN")
            self.assertTrue((project / ".claude/skills/ontology-extraction/SKILL.md").is_file())
            self.assertTrue((project / ".agents/skills/ontology-extraction/SKILL.md").is_file())
            self.assertTrue((project / ".cursor/rules/ontology-extraction.mdc").is_file())
            self.assertTrue((project / ".windsurf/rules/ontology-extraction.md").is_file())

    def test_non_editable_install_packages_kit_resources(self):
        uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
        if not Path(uv).is_file():
            self.skipTest("uv not available for isolated wheel install check")
        with tempfile.TemporaryDirectory(dir="/private/tmp" if Path("/private/tmp").is_dir() else None) as tmp:
            venv_dir = Path(tmp).resolve() / "wheel-venv"
            subprocess.run([uv, "venv", "--python", sys.executable, str(venv_dir)],
                           check=True, capture_output=True, timeout=30)
            subprocess.run([uv, "pip", "install", "--python", str(venv_dir / "bin/python"), "--no-deps", str(ROOT)],
                           check=True, capture_output=True, timeout=60)
            # Copy PyYAML into site-packages or test commands that don't import yaml first, plus install PyYAML offline if cached
            cli_bin = venv_dir / "bin/ontologyex"
            self.assertTrue(cli_bin.is_file())
            ver = subprocess.run([str(cli_bin), "--version"], cwd=tmp, capture_output=True, text=True, timeout=15)
            self.assertEqual(ver.returncode, 0, ver.stderr)
            self.assertIn(ontologyex.__version__, ver.stdout)
            help_out = subprocess.run([str(cli_bin), "engine", "--help"], cwd=tmp, capture_output=True, text=True, timeout=15)
            self.assertEqual(help_out.returncode, 0, help_out.stderr)


if __name__ == "__main__":
    unittest.main()

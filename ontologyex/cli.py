#!/usr/bin/env python3
"""Unified `ontologyex` CLI entry point.

Works identically from a repository checkout (`pip install -e .`), an isolated
tool environment (`uv tool install ontologyex` / `pipx install ontologyex`), or
a one-line ephemeral run (`uvx --from git+https://github.com/New1Direction/OntologyEX ontologyex up`).
"""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys

from ontologyex import __version__


def kit_root() -> Path:
    here = Path(__file__).resolve().parent
    checkout_kit = here.parent / "ontology-extraction"
    if (checkout_kit / "scripts" / "operate.py").is_file():
        return checkout_kit
    packaged_kit = here / "_kit"
    if (packaged_kit / "scripts" / "operate.py").is_file():
        return packaged_kit
    raise RuntimeError("OntologyEX kit directory not found in checkout or package")


COMMANDS: dict[str, tuple[str, list[str], str]] = {
    "up": ("operate.py", ["up"], "Launch the local control room (defaults to --repo . when omitted)"),
    "room": ("control_room.py", [], "Run control_room.py directly (--bundle-only, --state-only, --github)"),
    "mcp": ("agent_tools.py", ["serve"], "Start the read-only / proposal MCP server over stdio"),
    "tools": ("agent_tools.py", [], "Run agent_tools.py subcommands (serve, call, schemas)"),
    "impact": ("change_impact.py", [], "Compute source-backed business & system blast radius for a diff"),
    "flows": ("cold_flows.py", [], "Trace cold-start Route -> Helper -> DB Table, Supplier & Auth flows"),
    "overview": ("overview.py", [], "Scan a repository or build an offline Business X-Ray HTML report"),
    "install": ("install.py", [], "Install the OntologyEX skill into a project (Claude, Cursor, Codex, Gemini, Windsurf)"),
    "guardrails": ("guardrail.py", [], "Initialize or install PreToolUse policy guardrails"),
    "drift": ("drift.py", [], "Check whether source lines cited by a model moved or changed"),
    "engine": ("fetch_engine.py", [], "Download & verify prebuilt Rust engine binaries (discover, view, feeds)"),
    "scaffold": ("scaffold.py", [], "Initialize, validate, or map a four-layer YAML ontology"),
    "replay": ("replay.py", [], "Capture or replay control-room inputs at a pinned timestamp"),
}


def _print_help() -> None:
    lines = [
        f"ontologyex {__version__} — source-cited business & blast-radius control room for codebases",
        "",
        "Usage:",
        "  ontologyex <command> [options]",
        "",
        "Commands:",
    ]
    for name, (_script, _prefix, desc) in COMMANDS.items():
        lines.append(f"  {name:<12} {desc}")
    lines += [
        "",
        "Quick start:",
        "  ontologyex up                       # open the local control room on the current repo",
        "  ontologyex install --hosts all      # install the skill for Claude Code, Cursor, Codex & Windsurf",
        "  ontologyex impact --repo . --markdown",
        "  ontologyex engine                   # install prebuilt Rust acceleration binaries",
        "",
        "Run `ontologyex <command> --help` for command-specific flags.",
    ]
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0
    if args[0] in ("-V", "--version", "version"):
        print(f"ontologyex {__version__}")
        return 0

    cmd, rest = args[0], args[1:]
    if cmd not in COMMANDS:
        print(f"ontologyex: unknown command {cmd!r}. Run `ontologyex --help` for usage.", file=sys.stderr)
        return 2

    script_name, prefix, _desc = COMMANDS[cmd]
    # Friendly defaults so `ontologyex up`, `ontologyex flows`, and `ontologyex install` work in `.` without boilerplate.
    if cmd in ("up", "flows") and "--repo" not in rest and "-h" not in rest and "--help" not in rest:
        rest = ["--repo", os.getcwd(), *rest]
    elif cmd == "install" and "--project" not in rest and "-h" not in rest and "--help" not in rest:
        rest = ["--project", os.getcwd(), *rest]
    elif cmd == "mcp" and rest and rest[0] == "serve":
        rest = rest[1:]

    kit = kit_root()
    scripts_dir = kit / "scripts"
    script_path = scripts_dir / script_name
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))

    old_argv = sys.argv
    sys.argv = [str(script_path), *prefix, *rest]
    try:
        runpy.run_path(str(script_path), run_name="__main__")
        return 0
    except SystemExit as exc:
        if exc.code is None:
            return 0
        if isinstance(exc.code, int):
            return exc.code
        print(exc.code, file=sys.stderr)
        return 1
    finally:
        sys.argv = old_argv


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Copy the complete OntologyEX skill into a project. No global writes."""
from __future__ import annotations

import argparse
from pathlib import Path

import domain_skill as ds
from policy_check import DomainError, canonical, digest, require, safe_file

PACKAGE = (
    "SKILL.md", "METHOD.md", "LICENSE",
    "scripts/install.py", "scripts/onboard.py", "scripts/evidence.py",
    "scripts/evidence_grade.py", "scripts/statement_lint.py", "scripts/decide.py",
    "scripts/propose_sources.py", "scripts/conflict_scan.py", "scripts/link_suggest.py",
    "scripts/business_view.py", "scripts/first_look.py", "scripts/discover_repo.py",
    # Operating picture runtime: control room, its views, live feeds, and RDF export.
    "scripts/control_room.py", "scripts/operating_picture.html", "scripts/twin_page.html", "scripts/layout_engine.js",
    "scripts/entity_context.py", "scripts/entity_page.html", "scripts/agent_tools.py", "scripts/watermark.py",
    "scripts/change_impact.py", "scripts/impact_page.html", "scripts/change_plan.py", "scripts/rule_suggest.py",
    "scripts/suppliers.py", "scripts/suppliers_page.html", "scripts/command_center.py", "scripts/command_page.html",
    "scripts/digest.py", "scripts/digest_page.html", "scripts/ownership.py", "scripts/owners_page.html",
    "scripts/compliance.py", "scripts/compliance_page.html", "scripts/stale_view.py", "scripts/background_scans.py",
    "scripts/operations.py", "scripts/operations_page.html", "scripts/spend.py", "scripts/customers.py",
    "scripts/written.py", "scripts/pulls.py", "scripts/drift.py", "scripts/guardrail.py", "scripts/replay.py", "scripts/history_replay.py", "scripts/answerable.py",
    "references/entity-context.md", "references/historical-signal-replay.md", "references/observation-history.md",
    "scripts/github_discovery.py", "scripts/code_imports.py", "scripts/snapshot_store.py",
    "scripts/graph_view_api.py", "scripts/incident_view.py", "scripts/native_view_bridge.py",
    "scripts/feeds.py", "scripts/observation_history.py", "scripts/rdf_export.py", "scripts/graph_view.py", "scripts/fetch_engine.py",
    "scripts/ontology_explorer.py", "scripts/ontology_explorer.html", "scripts/ontology_diff.py",
    "scripts/feed_setup.py", "scripts/operate.py", "scripts/dependency_suggest.py", "scripts/decisions.py",
    "scripts/otel_setup.py", "scripts/otel/node-exit.cjs", "scripts/otel/node/package.json",
    "scripts/otel/node/package-lock.json",
    "scripts/overview.py", "scripts/code_surface.py", "scripts/local_imports.py", "scripts/cold_flows.py", "scripts/business_xray.py", "scripts/business_xray_template.html",
    "references/business-overview.md",
    "references/operating-picture.md",
    "scripts/domain_skill.py", "scripts/policy_check.py", "scripts/scaffold.py", "scripts/provenance.py",
    "scripts/trace_extract.py", "scripts/otlp_normalize.py", "references/trace-to-ontology.md",
    "references/guided-onboarding.md", "references/domain-skill.md", "references/provenance.md",
    "references/evidence-grades.md", "references/rule-wording.md", "references/decision-models.md",
    "references/design-principles.md", "references/source-mining.md",
    "references/reuse-catalog.md", "references/output-formats.md",
)

SUPPORTED_HOSTS = ("claude", "agents", "codex", "gemini", "cursor", "windsurf")


def _parse_hosts(raw: str | None) -> list[str]:
    if raw is None or raw.strip() == "":
        return ["claude"]
    items = [part.strip().lower() for part in raw.split(",") if part.strip()]
    require(bool(items), "hosts must name at least one target")
    if "all" in items:
        return ["claude", "agents", "cursor", "windsurf"]
    normalized: list[str] = []
    for item in items:
        require(item in SUPPORTED_HOSTS, f"unsupported host {item!r} (choose from {', '.join(SUPPORTED_HOSTS)}, all)")
        mapped = "agents" if item in ("codex", "gemini") else item
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized


def _rule_pointer(skill_rel_dir: str, cursor_mdc: bool) -> bytes:
    header = (
        "---\n"
        "description: OntologyEX source-cited business overview, domain onboarding, and blast-radius analysis\n"
        "alwaysApply: false\n"
        "---\n\n"
        if cursor_mdc
        else ""
    )
    body = (
        f"{header}# OntologyEX Project Skill\n\n"
        f"When asked to explain how this business or codebase works, trace a policy rule to source,\n"
        f"onboard a domain workflow, or review the blast radius of a change, read `{skill_rel_dir}/SKILL.md`\n"
        f"and resolve all script and reference paths relative to `{skill_rel_dir}/`.\n\n"
        f"Tools are read-only by default and never authorize production execution.\n"
    )
    return body.encode("utf-8")


def install(project: Path, source: Path | None = None, hosts: str | None = None) -> dict:
    source = source or Path(__file__).resolve().parent.parent
    project = project.absolute()
    require(project.is_dir() and not any(p.is_symlink() for p in (project, *project.parents)), "project must be a local directory without symlinks")
    selected = _parse_hosts(hosts)
    # Preflight before touching project directories. Only the explicit package is copied, never user data.
    files = {path: safe_file(source, path) for path in PACKAGE}
    skill = files["SKILL.md"].decode("utf-8")
    require(skill.startswith("---\n") and "\nname: ontology-extraction\n" in skill, "invalid entry-point metadata")

    # Preserve exact single-host Claude Code receipt shape when --hosts is omitted.
    if hosts is None:
        out = project / ".claude" / "skills" / "ontology-extraction"
        ds.write_files(out, files)
        return {"status": "INSTALLED_PROJECT_FILES", "host_layout": "claude-code", "path": str(out),
                "files": {p: digest(b) for p, b in sorted(files.items())},
                "host_activation": "NOT_RUN", "agent_benchmark": "NOT_RUN",
                "next": "In Claude Code, ask /ontology-extraction to onboard one scoped workflow."}

    installed_paths: dict[str, str] = {}
    primary_rel = ".claude/skills/ontology-extraction" if "claude" in selected else ".agents/skills/ontology-extraction"
    kit_targets = []
    if "claude" in selected:
        kit_targets.append(("claude", project / ".claude" / "skills" / "ontology-extraction"))
    if "agents" in selected or ("claude" not in selected and ("cursor" in selected or "windsurf" in selected)):
        kit_targets.append(("agents", project / ".agents" / "skills" / "ontology-extraction"))

    for label, target_dir in kit_targets:
        ds.write_files(target_dir, files)
        installed_paths[label] = str(target_dir)

    if "cursor" in selected:
        cursor_dir = project / ".cursor" / "rules"
        ds.write_files(cursor_dir, {"ontology-extraction.mdc": _rule_pointer(primary_rel, cursor_mdc=True)})
        installed_paths["cursor"] = str(cursor_dir / "ontology-extraction.mdc")

    if "windsurf" in selected:
        ws_dir = project / ".windsurf" / "rules"
        ds.write_files(ws_dir, {"ontology-extraction.md": _rule_pointer(primary_rel, cursor_mdc=False)})
        installed_paths["windsurf"] = str(ws_dir / "ontology-extraction.md")

    first_path = next(iter(installed_paths.values()))
    return {
        "status": "INSTALLED_PROJECT_FILES",
        "host_layout": ",".join(selected),
        "path": first_path,
        "installed": installed_paths,
        "files": {p: digest(b) for p, b in sorted(files.items())},
        "host_activation": "NOT_RUN",
        "agent_benchmark": "NOT_RUN",
        "next": "Ask your coding agent to run /ontology-extraction or inspect SKILL.md for a scoped workflow.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--hosts", default=None,
                        help="comma-separated agent hosts: claude, codex, gemini, agents, cursor, windsurf, or all")
    args = parser.parse_args()
    try:
        print(canonical(install(args.project, hosts=args.hosts)).decode(), end="")
        return 0
    except (DomainError, OSError, UnicodeError, ValueError, TypeError) as exc:
        print(canonical({"status": "ERROR", "error": str(exc)}).decode(), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

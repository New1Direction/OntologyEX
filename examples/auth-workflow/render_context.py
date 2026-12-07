"""Render both context formats from the same authored, source-grounded inventory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent


def render(f):
    """Return the Markdown string and native bundle without reading or writing files."""
    ROOT_ID = f["root_entity_id"]
    SKILL = "auth-token-context"

    def cite(e):
        span = str(e["start_line"]) if e["start_line"] == e["end_line"] else f'{e["start_line"]}–{e["end_line"]}'
        return f'{e["source"]}:{span}'

    def fact_text(row):
        refs = "; ".join(cite(e) for e in row["evidence"])
        return f'**{row["id"]} — {row["title"]}.** {row["statement"]} [{refs}]'

    sections = []
    def section(key, title, body):
        sections.append({"id":key, "title":title, "statement":body})

    section("scope", "Scope and provenance",
            f'{f["scope"]}\n\n{f["curation"]}\n\nApplication commit: `{f["source_commit"]}`. OntologyEX commit: `{f["ontologyex_commit"]}`. '
            'Evidence uses inclusive, one-based source lines. Full-file and exact-span SHA-256 digests are in facts.json. '
            'Each Fxx below is queryable as `auth:fact:Fxx`; the complete guide is exposed through `auth:workflow:token-lifecycle`.')
    section("sources", "Source key",
            "| Key | Repository-relative source |\n| --- | --- |\n" +
            "\n".join(f'| {s["alias"]} | `{s["path"]}` |' for s in f["sources"]))
    for index, name in enumerate(dict.fromkeys(row["section"] for row in f["facts"])):
        section(f"facts-{index+1}", name, "\n\n".join(fact_text(row) for row in f["facts"] if row["section"] == name))
    section("relationships", "Declared dependencies and impact direction",
            "The source side consumes, calls or depends on the target side. Evidence is the cited implementation behind the listed facts. "
            "Each fact also has a DEPENDS_ON edge to every file it cites, so file changes can be mapped.\n\n"
            "| Source → target | Relation | Source-grounded connection | Evidence facts |\n| --- | --- | --- | --- |\n" +
            "\n".join(f'| {r["source"]} → {r["target"]} | {r["relation"]} | {r["reason"]} | {", ".join(r["evidence_facts"])} |'
                      for r in f["relationships"]))
    section("unknowns", "Unknowns and limits",
            "\n\n".join(f'**{u["id"]}.** {u["statement"]}' + (f' Relevant evidence: {", ".join(u["facts"])}.' if u["facts"] else "")
                          for u in f["unknowns"]))
    section("native-semantics", "Reading the native tools",
            "\n\n".join(f["tool_semantics"]))

    guide = "# " + f["title"] + "\n\n" + "\n\n".join(f'## {s["title"]}\n\n{s["statement"]}' for s in sections) + "\n"

    source_records = [{"id":f'source:{s["alias"]}', "path":s["path"], "sha256":s["sha256"],
                       "source_kind":"implementation", "authenticity":"PINNED_SOURCE_NOT_RUNTIME_ATTESTED"} for s in f["sources"]]
    source_nodes = [{"id":f'auth:source:{s["alias"]}', "kind":"source_file", "label":s["path"],
                     "status":"unknown", "source_line":1, "evidence_id":f'source:{s["alias"]}'} for s in f["sources"]]
    all_evidence = [e for row in f["facts"] for e in row["evidence"]]

    def blockers(ids):
        return [{"id":u["id"], "type":"unknown", "statement":u["statement"]} for u in f["unknowns"]
                if ids is None or set(ids) & set(u["facts"])]

    root = {
        "key":ROOT_ID, "id":f["title"], "skill":SKILL, "health":"UNKNOWN",
        "definition":"Task-independent source context for the authentication token workflow. Read all rules for the complete common guide; use the Fxx entity IDs for focused context and dependency queries.",
        "rules":[{"id":s["id"], "statement":f'## {s["title"]}\n\n{s["statement"]}', "status":"AI_SOURCE_READING"} for s in sections],
        "evidence":[], "bindings":[{"id":"workflow-sources", "evidence":all_evidence}], "blockers":blockers(None),
    }
    objects, actions = [root], []
    edges = []
    for row in f["facts"]:
        item = {"key":row["entity_id"], "id":f'{row["id"]} {row["title"]}', "skill":SKILL, "health":"UNKNOWN",
                "definition":row["statement"],
                "evidence":[{**e, "quote":None} for e in row["evidence"]],
                "bindings":[{"id":row["id"], "evidence":row["evidence"]}],
                "rules":[], "blockers":blockers([row["id"]])}
        (actions if row["kind"] == "action" else objects).append(item)
        for source_alias in dict.fromkeys(e["source"] for e in row["evidence"]):
            refs = "; ".join(cite(e) for e in row["evidence"] if e["source"] == source_alias)
            edges.append({"source":row["entity_id"], "target":f"auth:source:{source_alias}", "relation":"DEPENDS_ON",
                          "label":f"Cited implementation: {refs}; source attribution, not a runtime deployment link."})
    for r in f["relationships"]:
        edges.append({"source":f'auth:fact:{r["source"]}', "target":f'auth:fact:{r["target"]}', "relation":r["relation"],
                      "label":r["reason"] + " Evidence: " + ", ".join(r["evidence_facts"]) + "."})

    bundle = {
        "schema_version":1, "kind":"CURATED_AUTH_CONTEXT_BUNDLE", "execution_authorized":False,
        "metadata":{
            "source_commit":f["source_commit"], "ontologyex_commit":f["ontologyex_commit"],
            "root_entity_id":ROOT_ID, "curation":f["curation"], "runtime_observations":"NOT_INCLUDED",
            "human_confirmation":"NONE", "compiled_domain_skill":False,
            "common_fact_source":"facts.json", "guide_parity":"ROOT_RULE_STATEMENTS_EQUAL_GUIDE_SECTIONS",
        },
        "state":{"schema_version":1, "execution_authorized":False, "nodes":source_nodes, "edges":[],
                 "source_evidence":source_records},
        "business":{"objects":objects, "actions":actions, "graph":{"edges":edges},
                    "link_decided":[], "link_watermarks":[], "link_gaps":[],
                    "link_suggestions":{"suggestions":[]}, "dependency_suggestions":{"suggestions":[]}},
        "link_history":[], "dependency_history":[],
        "ownership":{"status":"NOT_SCANNED", "entities":[], "people":[]},
    }
    return guide, bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--facts", type=Path, default=EXAMPLE / "facts.json")
    parser.add_argument("--out", type=Path, required=True, help="New output directory outside this example")
    args = parser.parse_args()
    output = args.out.resolve()
    if output.is_relative_to(EXAMPLE) or output == args.facts.resolve().parent:
        parser.error("Choose an output directory separate from the input example.")
    names = ("facts.json", "guide.md", "bundle.json")
    if any((output / name).exists() for name in names):
        parser.error("Output context files already exist; choose a new output directory.")
    facts_bytes = args.facts.read_bytes()
    facts = json.loads(facts_bytes)
    guide, bundle = render(facts)
    output.mkdir(parents=True, exist_ok=True)
    (output / "facts.json").write_bytes(facts_bytes)
    (output / "guide.md").write_text(guide, encoding="utf-8", newline="\n")
    (output / "bundle.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"out": str(output), "guide_characters": len(guide), "fact_count": len(facts["facts"])}))


if __name__ == "__main__":
    main()

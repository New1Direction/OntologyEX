"""Check source evidence and native context compatibility without executing the app.

The three checked-in data files preserve the recorded experiment's inputs. This
portable verifier uses this checkout's unmodified OntologyEX tools and writes new
audit and verification files only to an explicitly supplied output directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

EXAMPLE = Path(__file__).resolve().parent
KIT = EXAMPLE.parents[1]
sys.path.insert(0, str(KIT / "ontology-extraction/scripts"))
sys.path.insert(0, str(EXAMPLE))
import agent_tools
from render_context import render


def require(condition, message):
    """Keep verification enabled when Python is invoked with -O."""
    if not condition:
        raise ValueError(message)


def source_path(repo, name):
    path = (repo / name).resolve()
    require(path.is_relative_to(repo.resolve()), f"Source escapes repository: {name}")
    require(path.is_file(), f"Source is missing: {name}")
    return path


def verify_evidence(facts, repo):
    """Verify every cited source file and inclusive one-based evidence span."""
    sources = {}
    for source in facts["sources"]:
        name = source["path"]
        require(source["alias"] not in sources, f"Duplicate source alias: {source['alias']}")
        data = source_path(repo, name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == source["sha256"], f"Source hash mismatch: {name}")
        sources[source["alias"]] = source
    spans = 0
    for fact in facts["facts"]:
        require(len(fact["evidence"]) <= 4, "Native context exposes at most four direct quotes per fact")
        for evidence in fact["evidence"]:
            name = evidence["path"]
            require(evidence["source"] in sources, f"Unknown source alias: {evidence['source']}")
            require(sources[evidence["source"]]["path"] == name, f"Evidence/source mismatch: {name}")
            lines = source_path(repo, name).read_text(encoding="utf-8").splitlines(keepends=True)
            start, end = evidence["start_line"], evidence["end_line"]
            require(type(start) is int and type(end) is int and 1 <= start <= end <= len(lines),
                    f"Evidence span is outside source: {name}:{start}-{end}")
            span = "".join(lines[start - 1:end])
            require(hashlib.sha256(span.encode("utf-8")).hexdigest() == evidence["span_sha256"],
                    f"Evidence hash mismatch: {name}:{start}-{end}")
            spans += 1
    return {"source_files": len(sources), "evidence_spans": spans, "all_hashes_match": True}


def verify_native(context, output):
    """Exercise the real read tools, with audit output outside the input context."""
    context, output = context.resolve(), output.resolve()
    require(not output.is_relative_to(context), "Audit output must be outside the input context")
    require(not output.is_relative_to(EXAMPLE), "Audit output must be outside the checked-in example")
    require(not output.exists() or not any(output.iterdir()), "Verification output must be a new or empty directory")
    facts = json.loads((context / "facts.json").read_text(encoding="utf-8"))
    bundle = json.loads((context / "bundle.json").read_text(encoding="utf-8"))
    guide = (context / "guide.md").read_bytes().decode("utf-8")
    rendered_guide, rendered_bundle = render(facts)
    require(rendered_guide == guide, "Guide differs from the common fact inventory")
    require(rendered_bundle == bundle, "Native bundle differs from the common fact inventory")
    output.mkdir(parents=True, exist_ok=True)
    native = agent_tools.Tools(
        agent_tools.Source(None, context / "bundle.json"), agent_tools.load_policy(None),
        agent_tools.Audit(output / "native_read_audit.jsonl", "context-verifier", "portable-auth-example"), None,
    )
    results = {}
    search = native.call("search_entities", {"query": "Access JWT"})
    require(any(row["id"] == "auth:fact:F04" for row in search["results"]), "Access JWT fact was not found")
    results["search_entities"] = {"query": "Access JWT", "matched_ids": [row["id"] for row in search["results"]]}

    root = native.call("get_entity_context", {"id": facts["root_entity_id"]})
    reassembled = "# " + facts["title"] + "\n\n" + "\n\n".join(row["statement"] for row in root["entity"]["rules"]) + "\n"
    require(reassembled == guide, "Native root rules do not exactly reconstruct the Markdown guide")
    results["root_get_entity_context"] = {
        "id": facts["root_entity_id"], "guide_exactly_reconstructed_from_native_rule_statements": True,
        "guide_characters": len(guide), "native_json_compact_characters": len(json.dumps(root, ensure_ascii=False)),
        "native_json_indented_characters": len(json.dumps(root, ensure_ascii=False, indent=2)),
        "fact_count": len(facts["facts"]), "rule_sections": len(root["entity"]["rules"]),
        "native_response_sha256": hashlib.sha256(json.dumps(root, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
    }
    leaf = native.call("get_entity_context", {"id": "auth:fact:F07"})
    require(leaf["entity"]["summary"] == next(fact["statement"] for fact in facts["facts"] if fact["id"] == "F07"),
            "Current-user fact changed in native context")
    require(any(row["other"]["id"] == "auth:fact:F04" and row["direction"] == "out" for row in leaf["relationships"]),
            "Current-user fact is missing its outgoing access-token dependency")
    require(all(row["standing"] == "SOURCE" for row in leaf["relationships"]), "A source relationship has unexpected standing")
    results["leaf_get_entity_context"] = {"id": "auth:fact:F07", "relationships": len(leaf["relationships"]),
                                          "evidence": leaf["entity"]["quotes"], "standings": leaf["standing_counts"]}

    impact = native.call("analyze_impact", {"id": "auth:fact:F04"})
    impact_ids = {row["id"] for row in impact["relied_on_by"]}
    require({"auth:fact:F02", "auth:fact:F07", "auth:fact:F08", "auth:fact:F14"} <= impact_ids,
            "Access-token reverse reachability is missing expected consumers")
    results["analyze_impact"] = {"id": "auth:fact:F04", "relied_on_by": impact["relied_on_by"], "semantics": impact["semantics"]}

    change = native.call("analyze_change", {"files": "backend/app/core/security.py"})
    require(any(row["id"] == "auth:fact:F04" for row in change["touched"]), "Security-file mapping missed the access-token fact")
    results["analyze_change"] = {"files": ["backend/app/core/security.py"], "touched_total": change["touched_total"],
                                 "impacted_total": change["impacted_total"], "touched_ids": [row["id"] for row in change["touched"]]}
    answer = native.call("check_answerable", {"question": "Who owns authentication in production?"})
    require(any(need["source"] == "ownership" and not need["present"] for need in answer["needs"]),
            "Answerability did not retain missing ownership evidence")
    results["check_answerable"] = answer
    node_ids = set(agent_tools.entity_context.entity_ids(bundle))
    require(all(edge["source"] in node_ids and edge["target"] in node_ids for edge in bundle["business"]["graph"]["edges"]),
            "Graph contains an edge with a missing endpoint")
    results["boundary"] = {"application_executed": False, "tools_modified": False, "network_used": False,
                           "execution_authorized": False,
                           "validation_scope": "Source evidence hashes, common-guide parity, and native read-tool compatibility only."}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="Pinned FastAPI source checkout or export; read only")
    parser.add_argument("--context", type=Path, default=EXAMPLE, help="Directory containing facts.json, guide.md and bundle.json")
    parser.add_argument("--out", required=True, type=Path, help="New or empty directory for audit and verification outputs")
    args = parser.parse_args()
    try:
        facts = json.loads((args.context / "facts.json").read_text(encoding="utf-8"))
        evidence = verify_evidence(facts, args.repo)
        results = verify_native(args.context, args.out)
        results["evidence"] = evidence
        (args.out / "native_validation.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps({"status": "PASS", "out": str(args.out.resolve()), **evidence,
                      **results["root_get_entity_context"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()

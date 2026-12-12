#!/usr/bin/env python3
"""Render a verified domain skill as one offline, read-only HTML file on stdout."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import graph_view
import ontology_diff
import rdf_export
from policy_check import MAX_TOTAL, digest, relative, require, safe_file


def _quotes(skill: Path, manifest: dict, evidence: list[dict]) -> dict:
    """Check each cited span against its packaged source before displaying it."""
    sources = {}
    quotes = {}
    for item in evidence:
        path = "references/sources/" + relative(item["path"])
        require(path in manifest["files"] and manifest["files"][path] == item["sha256"],
                "citation does not match the source inventory")
        if path not in sources:
            data = safe_file(skill, path, MAX_TOTAL)
            require(digest(data) == item["sha256"], "source changed during verification")
            sources[path] = data.decode("utf-8").splitlines()
        lines = sources[path]
        start, end = item["start_line"], item["end_line"]
        require(type(start) is int and type(end) is int and
                1 <= start <= end <= len(lines) and end - start < 80, "invalid citation span")
        quote = "\n".join(lines[start - 1:end])
        require(quote == item["quote"], "citation does not match the packaged lines")
        quotes[item["id"]] = quote
    return quotes


def inspect(skill: Path, *, previous: Path | None = None, include_quotes: bool = False) -> dict:
    manifest, model = graph_view.load_bundle(skill)
    graph = rdf_export.from_model(model, manifest["bundle_id"])
    nodes = {node["id"]: node for node in graph["nodes"]}

    def get(kind, item):
        return nodes[graph_view.stable_id(graph["root_goal_id"], kind, item["id"])]

    # Only explicitly selected display fields enter the page. Never embed the model.
    for layer, collection, kind in graph_view.SPECS:
        for item in model["layers"][layer].get(collection, []):
            node = get(kind, item)
            field = "verb_phrase" if kind == "task" else "definition"
            if isinstance(item.get(field), str):
                node["description"] = item[field]
            if kind == "task":
                node["inputs"] = model["inputs"][item["id"]]
            if kind == "relation" and isinstance(item.get("cardinality"), str):
                node["cardinality"] = item["cardinality"]
    for rule in model["rules"]:
        get("rule", rule)["check"] = ontology_diff.predicate_text(rule["check"])
    if include_quotes:
        quotes = _quotes(skill, manifest, model["evidence"])
        for item in model["evidence"]:
            get("evidence", item)["quote"] = quotes[item["id"]]

    if previous is not None:
        diff = ontology_diff.compare(previous, skill)
        require(diff["to_bundle"] == graph["bundle_id"], "bundle changed during comparison")
        # The browser highlights current records. Keep removals separate from the graph.
        graph["comparison"] = {
            "from_bundle": diff["from_bundle"], "status": diff["status"],
            "removed": [row["id"] for row in diff["changes"] if row["change"] == "removed"],
            "added_links": len(diff["edges"]["added"]), "removed_links": len(diff["edges"]["removed"]),
            "model_fields": diff["model_fields"],
        }
        for row in diff["changes"]:
            if row["change"] != "removed":
                node = nodes[row["id"]]
                node["change"] = row["change"]
                node["fields"] = row["fields"]
                if row["kind"] == "rule" and row["before"] and "check" in row["fields"]:
                    node["previous_check"] = ontology_diff.predicate_text(row["before"]["check"])
    return graph


def render(skill: Path, *, previous: Path | None = None, include_quotes: bool = False) -> str:
    graph = inspect(skill, previous=previous, include_quotes=include_quotes)
    # A JSON script block is still HTML raw text. Never let a label end the element.
    payload = json.dumps(graph, sort_keys=True, separators=(",", ":"), allow_nan=False)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("__ONTOLOGY_DATA__", payload.replace("<", "\\u003c"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path, help="compiled domain skill")
    parser.add_argument("--previous", type=Path, help="highlight differences from this earlier bundle")
    parser.add_argument("--include-quotes", action="store_true",
                        help="include cited source lines in the HTML (may contain private information)")
    args = parser.parse_args()
    try:
        page = render(args.skill, previous=args.previous, include_quotes=args.include_quotes)
        sys.stdout.buffer.write(page.encode("utf-8"))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(f"Ontology explorer refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

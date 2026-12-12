#!/usr/bin/env python3
"""Compare compiled ontologies and trace changes to tasks in each version."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import sys

import graph_view
import rdf_export
from policy_check import require

# Starting at a task, follow only dependencies. For example, a class can
# reach its relation declaration, but cannot cross it to an unrelated class.
OUTGOING = {"CONSUMES", "PRODUCES", "ACTOR_ROLE", "DECOMPOSES_TO",
            "ANCHORED_TO", "IMPLEMENTS", "BINDS_TO", "SUPPORTED_BY"}
INCOMING = {"CONCERNS_TASK", "USED_BY_TASK", "APPLIES_TO", "DOMAIN", "RANGE"}
MAX_TRACES_PER_TASK = 16
MAX_HOPS = 12


def _snapshot(skill: Path) -> tuple[dict, dict, dict]:
    manifest, model = graph_view.load_bundle(skill)
    graph = rdf_export.from_model(model, manifest["bundle_id"])
    records = {}

    def record(kind, item):
        uid = graph_view.stable_id(graph["root_goal_id"], kind, item["id"])
        if kind == "task":
            # Keep the typed contract schema distinct from declaration fields.
            item = {"input_schema": model["inputs"][item["id"]],
                    **{"declaration." + k: v for k, v in item.items()}}
        records[uid] = item

    # The graph omits definitions, typed checks and task input schemas.
    # Compare their original records by scoped ID, independently of list order.
    metadata = {k: v for k, v in model.items() if k not in
                {"layers", "inputs", "evidence", "rules", "unknowns", "conflicts"}}
    layers = {k: dict(v) for k, v in model["layers"].items()}
    for layer, collection, kind in graph_view.SPECS:
        for item in layers[layer].pop(collection, []):
            record(kind, item)
    metadata.update(layers)
    for collection, kind in (*rdf_export.CONTRACT, ("evidence", "evidence")):
        for item in model[collection]:
            record(kind, item)
    return graph, records, metadata


def _fields(a: dict, b: dict) -> list[str]:
    # Python equates True and 1. Contract predicates must preserve JSON types.
    return sorted(key for key in a.keys() | b.keys() if key not in a or key not in b
                  or json.dumps(a[key], sort_keys=True) != json.dumps(b[key], sort_keys=True))


def _detail(kind: str, item: dict | None) -> dict | None:
    """Retain review data without copying quotations, prose or extension values."""
    if item is None:
        return None
    if kind == "evidence":
        fields = ("path", "sha256", "kind", "start_line", "end_line")
    elif kind in rdf_export.CONTRACT_KINDS:
        fields = ("task", "check", "status", "evidence")
    elif kind == "task":
        return {"source": item.get("declaration.source"), "input_schema": item["input_schema"]}
    else:
        fields = ("source",)
    return {k: item[k] for k in fields if k in item}


def _traces(graph: dict, changed: set[str]) -> tuple[list, dict]:
    """One shortest witness per changed origin and task, preserving edge direction."""
    if not changed:
        return [], {}
    dependencies = defaultdict(list)
    for edge in sorted(graph["edges"], key=lambda e: e["id"]):
        source, relation, target = edge["source"], edge["relation"], edge["target"]
        require(relation in OUTGOING or relation in INCOMING, "unknown review relation")
        start, end = (source, target) if relation in OUTGOING else (target, source)
        dependencies[start].append((end, {"source": source, "relation": relation, "target": target}))

    traces, omitted = [], {}
    for task in sorted(n["id"] for n in graph["nodes"] if n["kind"] == "task"):
        seen = {task}
        queue = deque([(task, [])])
        count = 0
        while queue:
            node, path = queue.popleft()
            if node in changed:
                if path is None or count >= MAX_TRACES_PER_TASK:
                    omitted[task] = omitted.get(task, 0) + 1
                else:
                    traces.append({"task": task, "origin": node, "path": path})
                    count += 1
            for other, step in dependencies[node]:
                if other not in seen:
                    seen.add(other)
                    # Keep counting omitted origins, including beyond the path limit.
                    trail = [step, *path] if path is not None and len(path) < MAX_HOPS else None
                    queue.append((other, trail))
    return traces, omitted


def compare(old: Path, new: Path) -> dict:
    before, a, old_meta = _snapshot(old)
    after, b, new_meta = _snapshot(new)
    require(before["root_goal_id"] == after["root_goal_id"] and before["skill"] == after["skill"],
            "cannot compare unrelated domain goals")
    changes = []
    for uid in sorted(a.keys() | b.keys()):
        _, kind, local_id = uid.split(":")
        fields = _fields(a.get(uid, {}), b.get(uid, {}))
        if not fields:
            continue
        changes.append({
            "id": uid, "kind": kind, "local_id": local_id,
            "change": "added" if uid not in a else "removed" if uid not in b else "modified",
            "fields": fields, "before": _detail(kind, a.get(uid)), "after": _detail(kind, b.get(uid)),
        })
    old_edges, new_edges = ({e["id"] for e in g["edges"]} for g in (before, after))
    changed = {item["id"] for item in changes}
    traces, omitted = {}, {}
    for side, graph in (("before", before), ("after", after)):
        traces[side], omitted[side] = _traces(graph, changed)
    return {
        "schema_version": 1, "kind": "ONTOLOGY_CHANGE_REVIEW",
        "status": "UNCHANGED" if before["bundle_id"] == after["bundle_id"] else "REVIEW_REQUIRED",
        "root_goal_id": before["root_goal_id"], "skill": before["skill"],
        "from_bundle": before["bundle_id"], "to_bundle": after["bundle_id"],
        "model_fields": _fields(old_meta, new_meta), "changes": changes,
        "edges": {"added": sorted(new_edges - old_edges), "removed": sorted(old_edges - new_edges)},
        "unresolved_before": before["unresolved"], "unresolved_after": after["unresolved"],
        "task_traces": traces, "traces_omitted": omitted,
        "limits": {"traces_per_task": MAX_TRACES_PER_TASK, "hops": MAX_HOPS},
        "impact_completeness": "NOT_ESTABLISHED", "runtime_impact": "UNKNOWN",
        "promotion": "NOT_PERFORMED", "execution_authorized": False,
    }


def _code(text: str) -> str:
    # Extension keys, paths and check literals can contain arbitrary text.
    escaped = json.dumps(text)[1:-1].replace("`", "\\u0060")
    return f"`{escaped}`"


def predicate_text(check: dict | None) -> str:
    """Format here so a browser never rounds a 64-bit literal."""
    if check is None:
        return "no typed check"
    operators = {"eq": "==", "ne": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
    right = check["right"]
    if "subtract" in right:
        value = " - ".join(right["subtract"])
    elif "field" in right:
        value = right["field"]
    else:
        value = json.dumps(right["value"], ensure_ascii=False)
    return f"{check['left']} {operators[check['op']]} {value}"


def _path(trace: dict) -> str:
    node = trace["origin"]
    text = f"`{node.split(':', 1)[1]}`"
    for edge in trace["path"]:
        forward = edge["source"] == node
        node = edge["target"] if forward else edge["source"]
        arrow = "→" if forward else "←"
        text += f" {arrow} {edge['relation']} {arrow} `{node.split(':', 1)[1]}`"
    return text if trace["path"] else text + " · direct edit"


def markdown(review: dict) -> str:
    lines = [f"## Ontology review · {review['status']}", "",
             f"`{review['from_bundle'][:12]}` → `{review['to_bundle'][:12]}`",
             "", f"{len(review['changes'])} changed records, {len(review['edges']['added'])} links added, "
             f"{len(review['edges']['removed'])} links removed. "
             f"Unresolved references {len(review['unresolved_before'])} → {len(review['unresolved_after'])}."]
    if review["model_fields"]:
        lines.extend(["", "Other changes in " + ", ".join(map(_code, review["model_fields"]))])
    if review["changes"]:
        lines.extend(["", "### Changed records", ""])
    file_only = {row["id"] for row in review["changes"]
                 if row["kind"] == "evidence" and row["fields"] == ["sha256"]}
    for row in sorted(review["changes"], key=lambda r: r["kind"] == "evidence"):
        if row["id"] in file_only:
            continue
        action = row["change"]
        title = f"- {action.capitalize()} {row['kind']} `{row['local_id']}`"
        if action == "modified":
            title += " · " + ", ".join(map(_code, row["fields"]))
        if row["kind"] == "evidence":
            title += " · " + " → ".join(
                _code(f"{e['path']}:{e['start_line']}-{e['end_line']}")
                for e in (row["before"], row["after"]) if e)
        lines.append(title)
        if row["kind"] == "rule":
            for side in ("before", "after"):
                detail = row[side]
                if detail:
                    lines.append(f"  - {side.capitalize()} · `{detail['task']}` · {detail['status']} · "
                                 f"{_code(predicate_text(detail['check']))}")
    if file_only:
        lines.append(f"- Only the file hash changed for {len(file_only)} other evidence records. "
                     "Their cited text and line numbers are unchanged.")
    for side in ("before", "after"):
        rows = review["task_traces"][side]
        omitted = review["traces_omitted"][side]
        if rows or omitted:
            lines.extend(["", f"### Task references {side} the change", ""])
        hash_tasks = set()
        for trace in rows:
            if trace["origin"] in file_only:
                hash_tasks.add(trace["task"].split(":")[-1])
            else:
                lines.append("- " + _path(trace))
        if hash_tasks:
            lines.append("- File hash changes reach " + ", ".join(map(_code, sorted(hash_tasks))))
        for task, count in sorted(omitted.items()):
            lines.append(f"- `{task.split(':')[-1]}` · trace limits hide {count} more "
                         f"{'origin' if count == 1 else 'origins'}")
    lines.extend(["", "These paths follow declared references. Runtime impact is unknown. "
                  "No execution or promotion is authorized."])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--markdown", action="store_true", help="render a Markdown review")
    parser.add_argument("--fail-on-change", action="store_true", help="exit 2 for different bundle IDs")
    args = parser.parse_args()
    try:
        result = compare(args.old, args.new)
        print(markdown(result) if args.markdown else json.dumps(result, sort_keys=True))
        return 2 if args.fail_on_change and result["status"] != "UNCHANGED" else 0
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(f"Ontology comparison refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

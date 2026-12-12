# Ontology change impact planning (experimental)

OntologyEX already compares frozen domain skills with the conservative
domain_skill.py compare OLD NEW command. This optional planner adds a more
specific **declared-reference impact map** useful for reviewer triage.

It borrows the *plan before apply* workflow idea from
[Open Ontologies](https://github.com/fabio-rovai/open-ontologies)
and the explicit entity/relationship/version inspection ideas from
[Helix Foundry](https://github.com/HelixDB/helix-foundry).
It does **not** copy either runtime, import their libraries, query a graph
database, or claim formal reasoning.

## Review a policy change

```bash
python examples/payments-domain/demo.py --out build/refunds
python ontology-extraction/scripts/ontology_diff.py build/refunds/v1/payments-domain build/refunds/v2/payments-domain --markdown
```

The review identifies the new `request-limit` rule, its `amount_minor <= 1000` check,
the task it concerns and its evidence. A change from `>` to `>=` also appears here,
even when both versions export identical RDF. The declaration-only graph omits rules,
and RDF records whether a check exists without encoding its expression.

Omit `--markdown` for JSON. Both versions must have the same skill name and root goal.
By default the command returns 0 on successful comparison and 1 for an invalid input.
For CI, `--fail-on-change` returns 2 when bundle IDs differ, including metadata-only changes.
This gives reviewers a chance to inspect changes that produce no node edits.

The JSON groups `changes` by scoped identity. It reports field names and selected before/after
values, plus added and removed edge IDs, unresolved references and other changed model fields.
Paths and check literals can be sensitive. Free-text statements, definitions and evidence
quotes stay in the bundles. Compare those directly when listed as changed.

The `task_traces` entries give one shortest reference path per changed record and reachable
task in each version, with original edge directions. A task can reach its inputs, outputs,
actors, subtasks, code bindings, rules, open questions and conflicts. Classes lead to anchors,
interfaces and relation declarations. A relation does not carry the search to an unrelated class.
Each visited item can lead to its cited evidence. The search handles cycles, keeps up to 16
paths per task and 12 links per path, and counts omitted origins in `traces_omitted`.
Use the conservative rerun list below for changes beyond this projection.

## Run the conservative planner

Compile two distinct OntologyEX skills for the **same root goal**, using the
existing authoring and evidence review process. Then:

    python ontology-extraction/scripts/change_plan.py /path/to/old-skill /path/to/new-skill

The command verifies both complete bundle manifests and root-goal identity by
calling the existing domain_skill.compare. It exits nonzero on failure. It
does not fetch live sources, run arbitrary code from snapshots, call a model,
write to either bundle, promote a version, or execute modeled actions.

The JSON result preserves the existing comparison output and adds
**declared_impact** with:

- Changed upper anchors, domain classes, interfaces, relations, tasks and
  application bindings, keyed by their stable authored IDs.
- Each changed item's old/new evidence ID (when present).
- Possibly affected classes, relations, tasks and application bindings,
  traversing **both** versions so removed objects retain old consumers.
- Original conservative task reruns, including for changed sources,
  provenance and generator metadata.
- Explicit boundaries: semantic_conservativity = NOT_EVALUATED,
  runtime_impact = UNKNOWN, execution_authorized = false.

## Interpretation

This is **not** a soundness or completeness certificate for ontology effects.
It computes a useful, bounded *structural adjacency estimate* over L0-L3
references. It does not reason over RDFS/OWL entailments, natural-language
rules, source semantics, production state, or unknown integrations. It is not
a replacement for the existing conservative rerun list.

A change in source text can force all tasks to rerun even when no authored
ontology class changed. That is expected. The two sets answer different
questions: what **declared links** changed, and which tasks must be rechecked
**conservatively** before a new version is accepted.

Neither a successful plan nor a successful domain-skill compilation authenticates
a reviewer, approves a policy, or grants execution authority. Keep semantic
review, code-level tests and human approval outside the compiler.

## Test

    python -m unittest tests.test_change_plan tests.test_ontology_diff -v

The focused tests cover edits and removals across all modeled layers,
legacy-consumer retention, deterministic ordering, conservative source-drift
reruns, and explicit unknown/prohibited execution states. These fixture tests
do not establish production effectiveness or independent semantic validity.

## Later integrations

If operational graph data is introduced, add stable component identity,
observations, and temporal edges with explicit observation freshness. Model
a project-specific read-only adapter separately. Do not silently convert trace
extraction into approvals or runtime policy. A future optional Open Ontologies
RDF/SHACL bridge should preserve source attribution and report exactly which
inferences were verified; it must never silently substitute a semantic risk
score for proven impact.

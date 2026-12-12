# Review a business ontology

A workflow has more than a list of classes. In the [refund example](../examples/payments-domain/README.md),
a support agent requests a refund against a payment. The task reads the ledger, checks a limit
and calls a function. A separate task handles exceptions. The requirements never name the approver.

One compiled domain skill holds the declarations, evidence and rules. Start with the
[interactive example](https://new1direction.github.io/OntologyEX/docs/examples/refund-ontology.html)
or generate the same files from a checkout with Python 3.11+ and PyYAML 6.0.3.

```bash
python examples/payments-domain/demo.py --out build/refunds
```

| Question | Where to look |
|---|---|
| What changed? | Open `build/refunds/changes.md`. An added rule and a change to a task's preconditions are separate from changes to file hashes. |
| Which requirement sets the limit? | In `explorer.html`, follow **IssueRefund** → **request-limit** → **E-request-limit**. The demo includes the cited line from `requirements.md`. |
| What does the implementation touch? | Follow **payments.apply_refund** to **Refund** and **IssueRefund**. This is an authored binding. Runtime calls require separate observations. |
| Who can approve an exception? | **Needs review** lists **exception-authority**. The answer is unknown. |
| Does a request for 2,000 still pass? | Compare the `exact-remainder` case in `v1/evaluation.json` and `v2/evaluation.json`. The new cap changes the outcome. |

## Inspect your own workflow

[Compile a candidate](../ontology-extraction/references/guided-onboarding.md) first. The following
commands read compiled directories, not a source checkout. The explorer and comparison tools
use the Python standard library. Choose new, private output paths outside the bundles.

```bash
python ontology-extraction/scripts/ontology_explorer.py SKILL > explorer.html
python ontology-extraction/scripts/ontology_explorer.py NEW --previous OLD > comparison.html
python ontology-extraction/scripts/ontology_diff.py OLD NEW --markdown > changes.md
python ontology-extraction/scripts/rdf_export.py SKILL > graph.nt
```

The standalone HTML needs JavaScript and works offline. Filters narrow the index. The diagram
keeps the selected node's direct connections visible. **Needs review** selects open questions,
conflicts, inferred rules, rules without typed checks and nodes with unresolved references.
**Changed** selects added or edited nodes in the current bundle. The inspector lists removals
separately. A record can keep its own fields and gain or lose incoming links.
The static `report.html` inside a compiled bundle works without JavaScript.

Add `--include-quotes` to display cited lines. The explorer checks the hash, range and text
against each packaged source before including it. It never fetches current sources.
Keep all outputs private unless cleared for sharing. Names, paths, statements, definitions and
check literals can contain sensitive text even with quotes disabled.

## Choose a representation

| Representation | Use it for |
|---|---|
| [Four layers](../ontology-extraction/METHOD.md) | Author upper anchors, domain classes and relations, tasks, and application bindings. |
| [Typed JSON graph](../docs/typed-evidence-graph.md) | Inspect declarations and missing references. Native tools share this projection. |
| [Version review](../docs/change-planning.md) | Compare declarations, check expressions, input types, rule status, conflicts and citations. Trace references on each side. |
| [RDF, SHACL and SPARQL](../docs/rdf-interop.md) | Exchange typed declarations and contract items. Validate their structure and query their provenance. |
| [Domain skill](../ontology-extraction/references/domain-skill.md) | Inspect the full model and evaluate its typed checks against supplied inputs. |

The [v1 vocabulary](v1/vocabulary.ttl) defines the terms emitted by the RDF exporter.
The [v1 shapes](v1/shapes.ttl) describe a complete data export. Validate the data graph
alone. Identifiers include the goal, kind and local ID. Use the full identifier when joining
different scopes. The compiler's file hashes detect changes to packaged bytes. They cannot
authenticate the author or establish that the interpretation is correct.

## Rebuild the published example

Follow the [rebuild instructions](../CONTRIBUTING.md#update-the-example) to refresh the interactive
explorer and static report together. The validator compares both pages with the fixture and
checks that two independent builds agree. Only the fictional fixture includes quotes here.

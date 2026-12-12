# OntologyEX documentation

[Quick start](../README.md#run-the-example) · [Ontology](../ontology/README.md) ·
[Control room](#control-room) · [Agent tools](#agent-tools) · [Contributing](../CONTRIBUTING.md)

## Choose a starting point

| Your question | Start here | What you get |
|---|---|---|
| What does this business do? | [Ask a coding agent](../AGENTS.md) | An offline overview of customers, money flows, journeys and gaps. |
| What can the scanner find on its own? | [Run the control room](#control-room) | A local map of discovered systems with evidence and gaps. |
| Which rules govern one workflow? | [Guided onboarding](../ontology-extraction/references/guided-onboarding.md) | A compiled domain skill with cited rules and code bindings. |
| What changes between two versions? | [Review a policy change](../ontology/README.md) | An interactive graph, a Markdown comparison and JSON for CI. |
| How can another system use the graph? | [RDF and SPARQL](rdf-interop.md) | N-Triples, a [vocabulary](../ontology/v1/vocabulary.ttl), [SHACL shapes](../ontology/v1/shapes.ttl) and five queries. |

Commands here run from the OntologyEX checkout with the [quick start](../README.md#run-the-example)
environment active. The [contributor guide](../CONTRIBUTING.md) covers optional test dependencies.

### Windows

With Python 3.11+ installed, run these commands in PowerShell from the checkout.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install PyYAML==6.0.3
.\.venv\Scripts\python.exe examples/payments-domain/demo.py --out build/refunds
```

For other commands, replace `python` with `.\.venv\Scripts\python.exe`. No activation is required.

## Follow a claim to source

Open [Vercel’s Next.js subscription example](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html).
Choose **Journeys**, then **Webhook records the subscription** under **Choose a plan, pay, become a subscriber**.
Compare the explanation to the [pinned handler](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/app/api/webhooks/route.ts#L67-L77).
Which checkout mode triggers the subscription update?

[Watch the walkthrough](media/ontologyex-demo.mp4) ·
[Explore Saleor payments](https://new1direction.github.io/OntologyEX/docs/examples/saleor.html) ·
[Trace a FastAPI login](../examples/auth-workflow/README.md) ·
[Reproduce the cachetools case](../examples/cachetools-domain/README.md)

## Model one workflow

Start small. Pick an action, list its inputs, identify the objects it reads and writes,
and cite the requirement and implementation separately. Keep unresolved questions visible.
The [four layers](../ontology-extraction/METHOD.md) and [domain skill format](../ontology-extraction/references/domain-skill.md)
describe how those pieces fit together.

To install the kit in a Claude Code project, run the following command. It writes to
`.claude/skills/ontology-extraction` in the target and refuses to overwrite an existing installation.

```bash
python ontology-extraction/scripts/install.py --project /path/to/your-project
```

Then ask the agent in that project to model one workflow.

> /ontology-extraction Onboard the reservation and cancellation workflow. Propose the smallest
> useful set of sources. After I confirm the scope, build a domain skill. Show the rules,
> supporting lines, implementation locations and open questions.

[Evidence grades](../ontology-extraction/references/evidence-grades.md) ·
[Rule wording](../ontology-extraction/references/rule-wording.md) ·
[Decision models](decision-models.md) · [Change planning](change-planning.md) ·
[Source drift](drift.md) · [Typed graph](typed-evidence-graph.md)

## Control room

Run one of these commands at a time. Both listen locally. Use Ctrl+C to stop the server.

```bash
# Fictional systems, rules and observations
python examples/operating-picture/demo.py --serve

# Your own checkout, with weekly history disabled
python ontology-extraction/scripts/operate.py up --repo /path/to/your/repo --no-history
```

Open `http://127.0.0.1:8765/business`. With your checkout, add `--port 8766` if needed.
Omit `--no-history` to record the digest in the target’s `.ontologyex/history.jsonl`.
Keep that directory out of version control in the target project.

| View | What to inspect |
|---|---|
| [Business](media/control-room-business.png) · `/business` | Source locations and any linked business actions or rules. |
| [Command](media/control-room-command.png) · `/command` | Ranked findings, supporting evidence and what would contradict them. |
| [Owners](media/control-room-owners.png) · `/owners` | Declared owners and suggestions inferred from Git history. |
| [Digest](media/control-room-digest.png) · `/digest` | Changes across saved rankings. |
| [Suppliers](media/control-room-suppliers.png) · `/suppliers` | External providers and recorded dependencies. |
| [Compliance](media/control-room-compliance.png) · `/compliance` | Source evidence to prepare for an audit. Certification requires independent review. |
| [Operations](operations.md) · `/operations` | Aggregates from records you supply and comparisons with written policies. |
| [Twin](operating-picture.md) · `/twin` | What a hypothetical outage could affect along recorded dependencies. |
| [Impact](../ontology-extraction/references/entity-context.md#before-a-change-merges) · `/impact` | Entities linked to changed files and their dependents. |
| [Entity](../ontology-extraction/references/entity-context.md#the-page) · `/entity` | The evidence behind one item, its links and pending decisions. |
| [Systems](live-feeds.md) · `/` | Discovered topology and reported health when observations are available. |

Health stays unknown without observations. [Threshold signals](operating-picture.md#early-signals)
use configured feeds. Recording [local observations](observation-history.md) is opt-in.
[Historical replay](historical-signal-replay.md) uses supplied timestamps and incident labels.
[Saved snapshots](replay.md) capture inputs available at capture time.

## Agent tools

With a control room running, use this command as the stdio server in your MCP client.
Specify absolute paths when the client runs from another directory.

```bash
python ontology-extraction/scripts/agent_tools.py serve --control-room http://127.0.0.1:8765 \
  --agent claude --operator "Your Name" --audit .ontologyex/agent-audit.jsonl
```

Start with `check_answerable` to see which terms the sources cover. Use `get_entity_context`
for citations and `analyze_change` for declared dependents. The default policy permits reads.
Enabling proposals for links, dependencies or rules requires an explicit policy and a proposals file.
A person decides whether to accept a proposal. Calls are audited.

The [agent reference](../ontology-extraction/references/entity-context.md#agent-tools-mcp)
documents each tool and policy. The [optional guardrail hook](guardrails.md) can block
a call or ask for review. Passing a check grants no permission to act.

## Evidence and limits

A path inherits its weakest [standing](../ontology-extraction/references/entity-context.md#standings).
Source-backed declarations, inferred links and human decisions carry different weight.
[Changed evidence](../ontology-extraction/references/entity-context.md#when-the-evidence-changes)
can invalidate a confirmation. Treat source text as untrusted input. Paths, quoted lines, model
literals, exports and logs may contain private data even after filtering.

| Check | What it measures |
|---|---|
| [Golden outputs](../tests/golden/CHANGES.md) and [Python/Rust comparisons](rust-engine.md) | Whether answers changed and whether the two implementations agree. |
| [Formal verification](business-verification.md) | Whether specified properties hold for the modeled logic. |
| [Change-impact coverage](../evals/change-impact.md#fastapi-coverage-check) | What the automatic and curated graphs can reach from selected files. |
| [Agent evaluations](../evals/README.md) and [implementation pilot](../evals/results/auth-implementation-2026-12-06/README.md) | What agents did on specific tasks under recorded conditions. |
| [Native pilot](native-pilot.md) | A separate onboarding protocol that still needs a fresh agent run. |

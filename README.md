<div align="center">

<img src="docs/media/banner.svg" alt="OntologyEX maps checkout, refunds and payouts to the services and suppliers they depend on." width="100%">

**Map how a business works from its codebase, with source citations for each finding.**

[![Validator](https://github.com/New1Direction/OntologyEX/actions/workflows/validator.yml/badge.svg)](https://github.com/New1Direction/OntologyEX/actions/workflows/validator.yml)
[![Rust + Lean](https://github.com/New1Direction/OntologyEX/actions/workflows/rust-proof-foundation.yml/badge.svg)](https://github.com/New1Direction/OntologyEX/actions/workflows/rust-proof-foundation.yml)
[![Proofs](https://img.shields.io/badge/proofs-Lean%204%20%C2%B7%20Bend%20%C2%B7%20Rattle%2FAnTT-8b5cf6)](docs/business-verification.md)
[![Engine](https://img.shields.io/badge/engine-Rust%20%E2%89%A1%20Python-4cc3d9)](docs/rust-engine.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-13846f)](LICENSE)

**English** · [简体中文](docs/translations/README.zh-CN.md) · [日本語](docs/translations/README.ja-JP.md) · [한국어](docs/translations/README.ko-KR.md)

**[Open the live subscription example](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)** ·
**[Try it on your repository](#-give-it-to-your-agent)** ·
**[Docs](docs/README.md)**

[The control room](#-the-control-room) ·
[Agent tools](#-agents-get-the-same-model) ·
[How it stays honest](#-how-it-stays-honest) ·
[Verified five ways](#-verified-five-ways) ·
[The engine](#-the-engine) · [Ontology](ontology/README.md)

</div>

---

## ◢ Give it to your agent

Open your project in Claude Code, Codex, Cursor or another coding agent and paste this prompt.

> Use https://github.com/New1Direction/OntologyEX to give me an overview of this repository and the business behind it.

Your agent reads the repository and builds **one offline page** showing who the product serves,
how money moves, where a customer journey can break and what the sources leave open.
Select a step to inspect the lines behind it.

The [agent instructions](AGENTS.md) walk through the scan, source review and build.
The scanner reads files without running your application or installing its dependencies.
Check your agent’s data-sharing settings before using private code.

[![An agent scans a repository and builds an offline guide to customer journeys, payments and failures with links to the code](docs/media/ontologyex-demo.gif)](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)

**What turns Subscribe into Manage?** Open [Vercel’s Next.js subscription starter](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)
and choose **Journeys → Choose a plan, pay, become a subscriber → Webhook records the subscription**.

The [Stripe webhook](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/app/api/webhooks/route.ts#L67-L77)
calls the [subscription handler](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/utils/supabase/admin.ts#L211-L283).
When the customer returns, the [pricing page](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/app/page.tsx#L9-L24)
reads only [active or trialing subscriptions](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/utils/supabase/queries.ts#L11-L19).
That result determines [which button appears](https://github.com/vercel/nextjs-subscription-payments/blob/bdd0813206e47e6b218d42f15a7976c8a0d3c3eb/components/ui/Pricing/Pricing.tsx#L185-L193).

Explore more public Business X-Ray maps in [Saleor](https://new1direction.github.io/OntologyEX/docs/examples/saleor.html)
(how a merchant routes payments through apps) and the
[FastAPI full-stack template](docs/examples/fastapi-full-stack.html)
(browser login → Argon2/Bcrypt verification → HS256 JWT → `CurrentUser`, paired with the
[curated workflow guide](examples/auth-workflow/guide.md)).

<img src="docs/media/before-after.svg" alt="Raw agent grep and code-only AST graphs vs OntologyEX source-cited business rules, watermarks, and guardrails" width="100%">

## ◢ The control room

Use Python 3.11 or newer. Install the `ontologyex` CLI in one line with `uv` (or `pipx`), then trace cold-start end-to-end flows (`Route → Helper → DB Table + External Supplier + Auth Guard`) or open the local control room on any checkout:

```bash
uv tool install git+https://github.com/New1Direction/OntologyEX.git
ontologyex flows --repo /path/to/your/repo --markdown
ontologyex up --repo /path/to/your/repo
```

Open the printed **Business** link first. Inspect services, routes, data structures and outside
providers, then follow a source link to the recorded line. **Command** ranks what needs attention.
**Twin** shows how a hypothetical outage could affect workflows along recorded dependencies.

The control room listens on loopback only. Without configured feeds, health is unknown.
By default, the weekly digest records history in `REPO/.ontologyex/history.jsonl`.
Add `--no-history` to disable it or `--port 8766` if the default port is busy.

<details>
<summary>Run from a git checkout, on Windows, or in GitHub Actions</summary>

From a source checkout (needed for [running the bundled demo](#run-the-example) and test suite):

```bash
git clone https://github.com/New1Direction/OntologyEX.git
cd OntologyEX
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'PyYAML==6.0.3'
python ontology-extraction/scripts/operate.py up --repo /path/to/your/repo
```

On Windows, create the environment with `py -3 -m venv .venv`, then activate it
with `.venv\Scripts\activate` in Command Prompt or `.venv\Scripts\Activate.ps1`
in PowerShell. Run the remaining `python` commands in that terminal.

In GitHub Actions, post a source-backed blast-radius and cold-start money/auth flow summary (and optional sticky PR comment when granted `pull-requests: write`) on every pull request:

```yaml
- uses: New1Direction/OntologyEX@main
  with:
    base-ref: origin/main
    head-ref: HEAD
    post-pr-comment: 'true'
```

</details>

<table>
<tr>
<td width="50%"><a href="docs/media/control-room-business.png"><img src="docs/media/control-room-business.png" alt="Business map linking actions and objects to services"></a><br><sub><b>Business</b> · Which services does each action depend on?</sub></td>
<td width="50%"><a href="docs/media/control-room-command.png"><img src="docs/media/control-room-command.png" alt="Command center with ranked issues and score breakdowns"></a><br><sub><b>Command</b> · What needs attention first, and why?</sub></td>
</tr>
<tr>
<td><a href="docs/media/control-room-compliance.png"><img src="docs/media/control-room-compliance.png" alt="PCI DSS controls with links to lines of code"></a><br><sub><b>Compliance</b> · What evidence supports each control?</sub></td>
<td><a href="docs/media/control-room-owners.png"><img src="docs/media/control-room-owners.png" alt="Owners from CODEOWNERS and suggestions from Git history"></a><br><sub><b>Owners</b> · Who owns each service? Where are the gaps?</sub></td>
</tr>
<tr>
<td><a href="docs/media/control-room-digest.png"><img src="docs/media/control-room-digest.png" alt="Weekly changes, decisions and commits"></a><br><sub><b>Digest</b> · What changed since last week?</sub></td>
<td><a href="docs/media/control-room-suppliers.png"><img src="docs/media/control-room-suppliers.png" alt="Outside providers and the services that use them"></a><br><sub><b>Suppliers</b> · Where do you rely on a single provider?</sub></td>
</tr>
</table>

<details>
<summary>All control room views and routes</summary>

| View | What it answers |
|---|---|
| **`/command`** | What needs attention first? Inspect each score, the evidence behind it and what would contradict it. [Replay a saved snapshot](docs/replay.md). |
| **`/digest`** | What changed since last week? See new, resolved and recurring issues, decisions and commits. Export to Markdown. |
| **`/business`** | Which actions depend on a failing system? Inspect discovered services, modeled actions, rules and review status. |
| **`/twin`** | What could depend on an unavailable service? Compare the scenario with current observations. |
| **`/owners`** | Who owns each part? Compare CODEOWNERS entries with suggestions from Git history and find gaps. |
| **`/compliance`** | What evidence does the code provide for SOC 2, PCI DSS, HIPAA and GDPR? What still needs human review? |
| **`/operations`** | Do payouts match deposits? Compare aggregated business records with code and policies. [Configure exports or scheduled pulls](docs/operations.md). |
| **`/suppliers`** | Which outside providers does the business rely on? Where is only one provider declared? |
| **`/impact`** | Which modeled entities does a branch touch, and what relies on them? [Check coverage](evals/change-impact.md#fastapi-coverage-check). |
| **`/entity`** | What supports one link? Check confirmed and inferred relationships, dependents and [source drift](docs/drift.md). |
| **`/`** | How do services, routes, tables and calls connect? Add OpenTelemetry traces, Prometheus and health checks. |

</details>

### Run the example

Follow the [setup steps](#-the-control-room) through the PyYAML install. If you already started
the control room, stop it with Ctrl+C. Then launch the bundled demo from the same terminal.

```bash
python examples/operating-picture/demo.py --serve
```

Open [Command](http://127.0.0.1:8765/command) and inspect **IssueRefund**.
In [Twin](http://127.0.0.1:8765/twin), select **payments** and click **Explore impact**.
The scenario follows recorded dependencies and leaves the reported status unchanged.
For a second run, choose a fresh directory with `--out build/second-demo`.

**Command center** · [Pinned demo output](tests/golden/expected/demo/command_center.json) · [Weekly digest](tests/golden/expected/demo/digest.json)

```text
ONTOLOGYEX // COMMAND CENTER               47 items · 8 critical

100  CRITICAL  payments reports an error
 81  CRITICAL  Refunds and refund tickets rose together (USD)
 80  CRITICAL  A payout failed (USD)
 79  CRITICAL  Payment is possibly impacted
 78  CRITICAL  IssueRefund is at risk
 78  CRITICAL  Refund is at risk
```

<details>
<summary>Connect your own telemetry and replay past signals</summary>

`feed_setup.py propose` lists health checks from Compose files. `otel_setup.py run` can add
OpenTelemetry traces to a Node or Python service. Calls missing from the declared map
can appear as suggested dependencies. See [operating picture](ontology-extraction/references/operating-picture.md)
and [live feeds](docs/live-feeds.md).

[Early signals](docs/operating-picture.md#early-signals) require a metric feed and a threshold you choose.
[Historical signal replay](docs/historical-signal-replay.md) compares the rule with supplied alerts
and incidents, keeping late and conflicting readings visible. Add `--record-observations` to
`operate.py up` for [local observation history](docs/observation-history.md). Recording starts
when you enable it and uses the Python feed engine.

</details>

## ◢ Agents get the same model

With the control room running, use this command to start an MCP server over stdio.

```bash
python ontology-extraction/scripts/agent_tools.py serve --control-room http://127.0.0.1:8765 \
  --agent claude --operator "Your Name" --audit .ontologyex/agent-audit.jsonl
```

Start with `check_answerable`. It shows which terms the sources cover, which are missing
and what the model records as unresolved. Inspect the supporting lines with `get_entity_context`
or trace dependents with `analyze_impact`.

<details>
<summary>17 read tools and 3 optional proposal tools</summary>

| Purpose | MCP tools |
|---|---|
| Find evidence & flows | `check_answerable`, `trace_code_flows`, `search_entities`, `get_entity_context`, `explain_relationship` |
| Review changes | `analyze_change`, `analyze_impact`, `source_drift`, `recent_changes` |
| Review decisions | `list_suggestions`, `list_stale_decisions` |
| Inspect operations | `what_needs_attention`, `weekly_digest`, `who_owns`, `compliance_status`, `operations_status`, `list_suppliers` |
| Propose for review | `propose_link`, `propose_dependency`, `propose_rule` |

The default policy allows reads. Proposals need an explicit policy and a proposals file.
A person confirms or rejects each suggestion. Every call is audited.
See [entity context](ontology-extraction/references/entity-context.md) for access policies and examples.

</details>

The [three-regime mechanical benchmark](evals/results/three-regime-2026-12-18/README.md) runs 38
deterministic, zero-API-key cases across temporal policy drift (`12/12`), unanswerable &
missing-source traps (`10/10`), and out-of-policy & post-timeout duplicate tool calls (`16/16`
across Python, Cargo Rust, and AnTT conformance) for **38/38** mechanical accuracy vs. **10/38**
for static/lexical/JSON-Schema baselines (`python evals/three_regime_eval.py --check evals/results/three-regime-2026-12-18`).
For live model sessions, the [agent evaluations](evals/README.md) ask the same model the same questions with and without OntologyEX.
The [authentication implementation evaluation](evals/auth-implementation/README.md) also compares
source alone, a curated Markdown guide, and the same facts delivered through native OntologyEX
context while agents change real application code. All three conditions passed every task in the
[recorded pilot](evals/results/auth-implementation-2026-12-06/README.md). The pilot showed no accuracy
advantage. The source-cited [authentication workflow example](examples/auth-workflow/README.md),
accepted patches, tests and complete evidence are available for inspection and replay.

The optional [Claude Code guardrail](docs/guardrails.md) checks a mapped tool call against its task’s
rules. A failed check blocks the call. Missing inputs, open questions and stale evidence go to
a person. If the outcome is unknown after a timeout, an identical retry waits for review.

## ◢ How it stays honest

```mermaid
flowchart LR
  subgraph S["Read-only sources"]
    code["Code and config"]
    docs["Docs and skills"]
    git["Git history"]
    tel["Telemetry"]
  end
  S --> M[("Shared model")]
  M --> V["Control room"]
  M --> A["Agents via MCP"]
  A -- "Propose" --> Q["Decision queue"]
  V -- "Review" --> Q
  Q -- "Human decision" --> M
  classDef model fill:#140f26,stroke:#a78bfa,color:#ede9fe,stroke-width:2px
  classDef person fill:#0b1f18,stroke:#34d399,color:#d1fae5,stroke-width:2px
  class M model
  class Q person
```

- **Four standings, weakest link wins.** Everything is CONFIRMED (a person decided), SOURCE
  (declared in a file), INFERRED (suggested) or UNKNOWN, and a path through the model is only
  as strong as its weakest hop.
- **Decisions remember their evidence.** A confirmation records the hashes of the files it
  rested on. Change one and the link drops to INFERRED until a person re-confirms it.
- **Stale views are refused.** A decision carries the fingerprint of what the page showed.
  If anything changed between looking and clicking, nothing is written and the page says why.
- **Background scans are kept only if the repository held still** while they read it.
- **`execution_authorized: false`** on every answer. Nothing here approves, runs or deploys.
- **Sensitive files are filtered.** The agent tools withhold common secret paths.
  Review exports before sharing them, especially when they contain source quotes.

## ◢ Verified five ways

| Layer | What it checks |
|---|---|
| **Golden fixtures** | 19 pinned outputs on a demo, a shop and a clinic with fixed git histories. Any change to an answer fails CI with the JSON paths that moved, and an intended change must be recorded with its reason. |
| **Rust ≡ Python** | CI compares entity context, discovery, live feeds, 3,000 seeded decision batches, and 2,000 seeded `PreToolUse` guardrail models & intent journals. A mismatch fails the check. |
| **Lean 4 + Bend** | 122 theorems over the health rollup, grade ladder, link decisions, the decision queue, change impact, impact standing, decision batches and their undo, watermarks and stale views. Trusted statements live apart from the proofs and are pinned by hash. Lean prints its tables and CI compares them row by row with Python (1,111 rollup rows, 341 path rows, 300 impact graphs, 300 decision batches…). |
| **Rattle + AnTT** | Dual-kernel verification (`judge` + Aeneas/Lean-verified `proved` kernel via `antt-core --kernel both`, zero axioms across 62 theorems and 4,085 kernel items), 5-gate `rattle-gate` specification & 13-mutant adversary, `#![total]` Rattle contracts (including the non-allow `PreToolUse` guardrail lattice and intent-outcome reconciliation), and 1,857 normal-form conformance rows checked against Python & Rust ([`proofs/rattle/`](proofs/rattle/README.md)). |
| **Regression suite** | Python 3.11 and 3.13, headless-browser smoke tests, every page script parsed, the installed kit exercised from an unrelated directory. No API keys, no model calls. |

See [business verification](docs/business-verification.md) · [golden fixture changes](tests/golden/CHANGES.md).

## ◢ The engine

The optional Rust engine accelerates discovery and trace ingestion. CI compares its answers
with Python. The benchmarks report wall time, CPU and correctness separately.

<!-- benchmark:begin (generated by tests/bench_rust_engines.py --write-docs) -->
| Job | Python | Rust | |
|---|---|---|---|
| Discovery of a 5,900-file repository with 125 manifests | 490.1 ms | 42.8 ms | **11.5× faster**, 11.9× less CPU |
| OTLP trace ingest, 4 client processes, 1,000 spans per request | 246,888 spans/s | 10,188,023 spans/s | **41.3× more** |
| OTLP receiver peak memory under that load | 52.8 MiB | 18.7 MiB | 2.8× less |
| Entity context for all 18 demo entities, as the control room asks | 0.8 ms | 0.9 ms | 1.2× slower |

Generated from [docs/benchmarks/latest.md](docs/benchmarks/latest.md): release builds on Apple M4, 10 usable CPUs, 2026-12-19, commit 816ecb2. Answers compared on 3 of 3 workloads: the same. Your numbers will differ; the answers should not.
<!-- benchmark:end -->

The engine uses tree-sitter for Python, JavaScript, TypeScript and Go. It follows router prefixes
and skips routes inside comments and docstrings. See [code surfaces](docs/code-surfaces.md#syntax-trees).
Install prebuilt binaries with `python ontology-extraction/scripts/fetch_engine.py`. See [Rust engine](docs/rust-engine.md).

## ◢ Domain skills

Before an agent changes a workflow, give it a **domain skill**. It connects business concepts,
actions and rules to implementation sites and evidence. Open questions and conflicts stay visible.

Open `docs/examples/refund-ontology.html` in a browser from your checkout. Follow
**IssueRefund → request-limit** to see why the same refund passes one policy and fails
the next. The [ontology guide](ontology/README.md) shows how to build the example,
compare versions and export the graph.

To model your own workflow in Claude Code, Cursor, Codex, Gemini CLI, or Windsurf, install the kit into your project:

```bash
ontologyex install --project /path/to/your-project --hosts all
# or Claude Code only from a checkout:
python ontology-extraction/scripts/install.py --project /path/to/your-project
```

```text
/ontology-extraction Onboard the reservation and cancellation workflow in this repository.
Propose the smallest useful source set. After I acknowledge it, build a reusable domain
skill for modifying that workflow. Show the rules, implementation locations, evidence,
and anything the sources leave unclear.
```

The installer copies the kit into `.claude/skills/ontology-extraction`. It refuses overwrites,
changes no global settings and pre-approves no tools. Authoring is bounded (one submission and at
most two corrections), evidence spans are copied exactly with their hashes (`evidence.py`), and
nothing is approved, promoted or deployed by a command.

- **[Guided onboarding](ontology-extraction/references/guided-onboarding.md)** and the **[contract](ontology-extraction/references/domain-skill.md)**.
- **[Real-source case](examples/cachetools-domain/README.md)** with pinned `cachetools` source, a compiled skill, 18 behavioral checks against the real library, no API key.
- Run the **[native-agent pilot](docs/native-pilot.md)** in a fresh agent session and grade the result.
- **[Evidence grades](ontology-extraction/references/evidence-grades.md)** G0–G4, **[rule wording](ontology-extraction/references/rule-wording.md)** checks, **[RDF / SPARQL](docs/rdf-interop.md)** export, **[decision models](docs/decision-models.md)**, the **[four-layer method](ontology-extraction/METHOD.md)**, and experimental **[traces → ontology](ontology-extraction/references/trace-to-ontology.md)**.

## ◢ Boundaries

`CHECKS_PASS` means the supplied inputs satisfied the modeled conditions. Unknown conditions
produce `NEEDS_REVIEW`. Your application still owns authorization, state and execution.

Health comes from observations. Git history can suggest an owner. The compliance map helps
prepare evidence for an audit. Source hashes establish byte identity. A reviewer still needs
to decide whether those lines support the claim.

## ◢ Build on it

```bash
python -m pip install -r examples/cachetools-domain/requirements-case.txt
python -m unittest discover -s tests            # the suite, including golden fixtures
python tests/golden.py check                     # just the pinned answers
cargo test --locked --manifest-path engine/Cargo.toml
```

The full Python suite includes the real-source cachetools case, so it needs that
requirements file even though PyYAML alone is enough for the control room.

A change meant to alter an answer is made with `python tests/golden.py update --reason "why"`.
The [contributor guide](CONTRIBUTING.md) covers browser checks, graph validation and example updates.
A scoped real-source example or a failing behavioral case makes a useful first contribution.

## License

[MIT](LICENSE) © 2026 New1Direction. The optional cachetools case preserves upstream MIT attribution
and verifies the upstream files against the pinned commit listed in its provenance manifest.

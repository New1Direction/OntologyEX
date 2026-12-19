# OntologyEX GitHub Trending Launch & Distribution Playbook

This kit contains ready-to-copy metadata, directory submissions, and coordinated 24-hour launch copy for `New1Direction/OntologyEX`.

---

## 1. Pre-Launch Checklist (5 Minutes)

1. **Upload Custom Social Preview (GitHub UI only):**
   Open `https://github.com/New1Direction/OntologyEX/settings` → **Social preview → Edit → Upload an image** → select `docs/media/social-preview.png` (or `docs/media/refund-review.png`).
2. **Apply Repository Metadata, Topics & Discussions (`gh` CLI):**
   ```bash
   gh repo edit New1Direction/OntologyEX \
     --description "Map how a business works from its codebase — money flows, blast radius, compliance, and MCP guardrails with line-level citations, a Rust engine, and Lean 4 + Rattle/AnTT proofs." \
     --homepage "https://new1direction.github.io/OntologyEX/" \
     --enable-discussions \
     --add-topic claude-code,cursor,codex,mcp-server,agent-skills,tree-sitter,code-analysis,developer-tools,software-architecture,lean4,rust,opentelemetry
   ```
3. **Cut a Fresh Release Tag (`v0.3.0`):**
   ```bash
   gh release create v0.3.0 --repo New1Direction/OntologyEX \
     --title "OntologyEX v0.3.0 — Unified CLI, Multi-Host Installer, Handler Blast Radius & Rattle/AnTT Proofs" \
     --generate-notes
   ```
4. **Embed Native Playable MP4 in `README.md` (Optional polish):**
   Drag `docs/media/ontologyex-demo.mp4` into an empty GitHub comment draft to mint a `https://github.com/user-attachments/assets/...` URL and paste that bare URL on its own line in `README.md` for a crisp inline 1080p video player.

---

## 2. Directory & Ecosystem Submissions (Open T-2 Days Before Launch)

| Directory / Registry | Entry Line / Command |
|---|---|
| **`ComposioHQ/awesome-claude-skills`** | `- **[OntologyEX](https://github.com/New1Direction/OntologyEX)** - Map how a business works from its codebase (money flows, policy rules, compliance, and handler-scoped blast radius) with line-level citations, a local control room, and 19 MCP tools.` |
| **`travisvn/awesome-claude-skills`** | `- [OntologyEX](https://github.com/New1Direction/OntologyEX) — Source-cited business overview, workflow onboarding, and PreToolUse policy guardrails for Claude Code.` |
| **`punkpeye/awesome-mcp-servers`** | `- [New1Direction/OntologyEX](https://github.com/New1Direction/OntologyEX) 🐍 🦀 🏠 - Source-cited codebase & business graph exposing 16 read-only evidence/blast-radius/compliance tools and 3 human-reviewed proposal tools.` |
| **Official MCP Registry** | Uses root `server.json` (`mcp-publisher publish` once `ontologyex` is live on PyPI). |
| **Claude Code Plugin Marketplace** | Uses `.claude-plugin/marketplace.json` (`/plugin marketplace add New1Direction/OntologyEX`). |
| **`skills.sh` (`vercel-labs/skills`)** | `npx skills add New1Direction/OntologyEX` (auto-discovers `ontology-extraction/SKILL.md`). |

---

## 3. Coordinated 24-Hour Launch Copy (Tuesday or Wednesday)

### A. Hacker News (`08:15 PT` — `news.ycombinator.com/submit`)

**Title (79 chars):**
`Show HN: OntologyEX – Map the business behind a codebase (Rust, MCP, Lean 4)`

*(Alternate formal-verification angle if Rattle is still front-page hot:)*
`Show HN: OntologyEX – Codebase business graph verified in Lean 4 and Rattle/AnTT`

**URL:** `https://github.com/New1Direction/OntologyEX`

**First Comment (post immediately after submitting):**
> Hi HN — I built OntologyEX because AST-only codebase graphs and `rg` are great at telling an engineer or coding agent *which file imports which helper*, and terrible at telling them *how the business actually works* or *when a policy rule forbids an action*.
>
> Give OntologyEX a repository (or run `ontologyex up --repo .` locally on `127.0.0.1` without executing target code) and it builds a source-cited model across both systems and business workflows:
>
> - **Live static demos (zero install):**
>   - Vercel Next.js + Stripe + Supabase subscriptions: https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html
>   - Saleor commerce (5,900+ files): https://new1direction.github.io/OntologyEX/docs/examples/saleor.html
>
> - **Epistemic honesty built into the data model:**
>   1. Every relationship has one of four standings (`CONFIRMED` by a person, declared in `SOURCE`, `INFERRED`, or `UNKNOWN`), and a multi-hop path is never stronger than its weakest link.
>   2. Every human confirmation records SHA-256 watermarks of the cited files/spans. Edit one line underneath an approved compliance or architecture link and it automatically drops back to `INFERRED` until re-confirmed.
>   3. Every response carries `execution_authorized: false`. Agents query the model over 16 read-only MCP tools (`check_answerable` flags open questions instead of guessing) and can only *propose* links/rules into a compare-and-set human review queue. An optional `PreToolUse` guardrail blocks agent tool calls that violate modeled task preconditions (e.g. a $2,000 refund after a policy cap drops to $1,000).
>
> - **Verified 5 ways in CI:**
>   - 19 golden fixtures across fixed-history repositories
>   - Differential parity between the Python reference and optional Rust engine (Tree-sitter discovery, persistent view worker, 2.3M spans/s OTLP receiver, and 3,000 seeded compare-and-set batches)
>   - 122 Lean 4 theorems + Bend laws + an AnTT/Rattle dual-kernel (`judge` + Aeneas/Lean-verified `proved` kernel + mutation adversary) checked row-by-row against Python & Rust conformance tables.
>
> We also publish null results openly: on a saturated 6/6 FastAPI auth implementation pilot (`evals/results/auth-implementation-2026-12-06`), raw source alone scored the same as OntologyEX—where OntologyEX earns its keep is abstaining on unspecified policy traps, catching drifted confirmations, scoping change blast radius down to the calling route handler, and blocking out-of-policy tool calls.
>
> Happy to answer questions on the SHA-256 watermark model, Rust/Python parity testing, or comparing Lean 4 vs. Bend vs. AnTT/Rattle on the same kernel!

---

### B. X / Twitter Launch Thread (`09:00 PT`)

**Post 1 (attach 45s screen recording or `docs/media/before-after.svg`; no external link in Post 1):**
> Codebase AST graphs tell your AI agent which function calls which file.
> They don't tell it how money moves, that a $2,000 refund violates a new $1,000 policy cap, or that an approved SOC 2 link drifted 3 commits ago.
>
> Introducing **OntologyEX** — a source-cited business & blast-radius control room for codebases and coding agents. 🧵

**Post 2 (the link + 2-line install):**
> Run it locally on `127.0.0.1` without executing your app's code, or install the skill across Claude Code, Cursor, Codex, Gemini CLI & Windsurf in two lines:
>
> ```
> uv tool install git+https://github.com/New1Direction/OntologyEX.git
> ontologyex up --repo .
> ```
>
> Repo (MIT): https://github.com/New1Direction/OntologyEX
> Live Next.js + Stripe X-Ray: https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html

**Post 3 (the formal verification & Rust hook):**
> How do you keep an architecture + policy graph from lying like a stale Confluence page?
>
> • SHA-256 watermarks auto-downgrade `CONFIRMED → INFERRED` the instant cited lines change
> • `check_answerable` surfaces `OPEN_QUESTION` instead of hallucinating policy
> • Verified 5 ways in CI: 19 golden fixtures, Rust ≡ Python (2.3M OTLP spans/s), 122 Lean 4 theorems, Bend, and Anthropic's new Rattle + AnTT dual kernel.

---

### C. Targeted Reddit & Asia Community Wave

- **`r/ClaudeAI` / `r/mcp` (`10:30 PT`):** Lead with the `/ontology-extraction` skill + 19-tool MCP server + `PreToolUse` guardrail hook blocking out-of-policy tool calls + `/plugin marketplace add New1Direction/OntologyEX`.
- **`r/rust` (`12:00 PT`):** Lead with differential parity engineering (porting PyYAML's scanner edge cases to Rust for byte-identical discovery + 2.3M OTLP spans/s in 11 MiB RSS + persistent stdio view worker + cross-checking against Lean 4 and Rattle/AnTT).
- **V2EX (`/go/create`) / Juejin / Zenn / GeekNews (`18:00 PT`):** Share the localized [`README.zh-CN.md`](translations/README.zh-CN.md), [`README.ja-JP.md`](translations/README.ja-JP.md), and [`README.ko-KR.md`](translations/README.ko-KR.md) walkthroughs + the zero-install Saleor & Next.js interactive X-Ray pages to sustain 24-hour UTC star velocity.

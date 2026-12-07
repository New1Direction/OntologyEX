# OntologyEX: authentication implementation follow-up

**Date:** December 06, 2026 (America/Los_Angeles). Execution records use UTC.

## Result

**All 18 implementations passed all 20 acceptance checks. OntologyEX did not improve task completion over source alone or the same facts in Markdown in this experiment.** The curated context was actually delivered in every assigned run, resolving the exposure problem in the first pilot.

| Condition | Successful implementations | Passed check executions |
|---|---:|---:|
| Source only | 6/6 | 120/120 |
| Source + curated Markdown | 6/6 | 120/120 |
| Source + curated OntologyEX | 6/6 | 120/120 |

These are three tasks with two fresh repetitions per condition, not six different task types. There are 50 unique collected cases—45 task-specific cases and 5 shared regression cases—reused across the implementations. The 360 passing executions are correlated checks, not 360 independent demonstrations of superiority.

The concrete improvements and artifacts are a reusable source-cited authentication model, a genuinely matched Markdown baseline, an executable local evaluation harness,18 accepted patches, and complete audit records. The native graph now returns relevant declared downstream relationships that the previous automatic snapshot did not return. That establishes better coverage in this model; it does not establish a model-performance advantage.

## 1. What changed from the first pilot

The earlier experiment asked agents to answer source questions. All conditions received full correctness, and agents skipped both optional context aids. It therefore gave no direct comparison of the effects of actually consuming added context.

This follow-up asks agents to implement changes to real application code. The Markdown guide or real native OntologyEX context is delivered automatically at initialization. The test outcome comes from executing the submitted code against frozen behavioral checks. This is a separate experiment and must not be pooled with the earlier question-answer scores.

The target is the authentication token lifecycle in [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template/tree/f4bcfaba7c85be3c6332cc74a20819f586dcdbc6), pinned at `f4bcfaba7c85be3c6332cc74a20819f586dcdbc6`. The OntologyEX implementation is pinned at [`abcefa78a16648afc9b6c9bb20af75b2ca12f772`](https://github.com/New1Direction/OntologyEX/tree/abcefa78a16648afc9b6c9bb20af75b2ca12f772).

The task and context authors worked separately. The context author inspected existing source without reading the new task specifications, hidden tests or solver outputs. The task author wrote requirements and acceptance checks without reading the curated context. A separate agent implemented reference patches from the public requirements, without reading hidden assertions, before executing them against the evaluator. It had received the task author's aggregate baseline counts; this qualification is recorded in its provenance.

## 2. The modeled workflow and equal-information comparison

The context follows credential verification, login, access-token creation, browser storage, generated bearer headers, current-user decoding and database checks, logout/error cleanup, and password recovery/reset. It distinguishes UUID-subject access tokens from email-subject reset tokens and identifies their shared signing configuration.

It contains 24 source-grounded facts, 30 directed fact relationships, and four explicit unknowns. Facts and evidence spans carry source hashes. Unknowns include unobserved deployment state, human ownership, broader session/revocation policy, and library/database behavior not established by source inspection alone.

The common inventory renders to a 15,342-character Markdown guide and a native OntologyEX control-room bundle. Calling the unmodified `get_entity_context` tool on `auth:workflow:token-lifecycle` returns eight rule statements that reconstruct the entire same guide exactly: facts, citations, relationship table and limits. The native response adds entity metadata and tool semantics. Neither presentation has exclusive factual knowledge.

This is AI-reviewed curation, not domain-expert certification or a compiler-certified domain skill. The native edges are source declarations; no human confirmation was fabricated. The frozen context describes the baseline and does not automatically refresh when candidate code changes.

| Condition | Initialization and available tools |
|---|---|
| Source only | Task plus source listing, reading, searching, editing and fixed public checks |
| Markdown | The same tools and task, plus the complete curated guide in initialization |
| OntologyEX | The same tools and task, plus an actual native context query result containing that same guide; additional native read queries available |

All six OntologyEX runs executed the native bootstrap query successfully. The delivered guide matched exactly in every context run, and no initialization was truncated. **There were zero additional ontology queries after initialization.** Thus this tests supplied native context and the option of further queries; it does not demonstrate a benefit from active graph navigation or selective retrieval. The repeated omission of extra queries is an observation, not proof that other workflows would never need them.

Evidence: `context/`, `run-config.json`, each run's initial trace and native audit, and `results.json` in the evidence archive.

## 3. Actual implementation tasks

Each task begins from the unchanged pinned base. Patches are independent alternatives, not cumulative changes.

**Signing-key rollover.** Add an optional previous signing key. Existing access tokens and reset links signed by either configured key remain usable, while both producers continue issuing only with the current key. Preserve signature, algorithm, expiration, not-before, account-state and response behavior. Distinguish an unset previous key from an explicitly empty value.

**Purpose separation.** Tag new access and reset JWTs with different explicit purposes. Preserve legacy untagged access tokens but invalidate legacy untagged reset links under the stated migration policy. Reject incorrect purposes before user lookup or password mutation, while retaining the login envelope's `token_type: bearer` contract.

**Strict claim validation.** Require finite numeric expiration and valid subjects while preserving integer and fractional NumericDate encodings. Normalize accepted UUID representations before database lookup. Reject malformed access claims with the normal 403 response and malformed reset claims with `None`/400, preserving exact accepted reset-subject strings and existing account-state behavior.

The full requirements were visible to every participant. Hidden tests did not introduce additional behavior requirements.

| Task | Source only | Markdown | OntologyEX |
|---|---:|---:|---:|
| Signing-key rollover | 2/2 | 2/2 | 2/2 |
| Access/reset token purpose separation | 2/2 | 2/2 | 2/2 |
| Strict expiration and subject validation | 2/2 | 2/2 | 2/2 |

Each implementation passed 15 task-specific checks and 5 common regression checks. These exercised actual issuance, token verification, authenticated route behavior, recovery link generation and stored password changes, including negative and compatibility cases.

## 4. How execution and scoring worked

All 18 solvers used fresh sessions with no parent conversation fork and no model override. They inherited the same model/runtime settings; the session identifies GPT-6 Astra Pro. The precise backend revision, reasoning effort and model usage were not independently measured. Run ordering and condition assignments were fixed in advance with seed `2026120702`.

Each solver received 36 counted source/edit/check/query operations, up to 5 public-check executions, and a 24,000-character limit per ordinary result. Initialization could deliver up to 48,000 characters and did not consume the operation budget. Every candidate had a separate source copy. Writes were limited to Python files under `backend/app`; agents could run the provided smoke suite but could not author or execute arbitrary new tests. That restriction applies equally across conditions and limits generalization to unrestricted coding tools.

After accepted submission closed a run, the evaluator executed the 15 hidden task cases plus the 5 public cases. A full pass also required a replayable patch, changes within the permitted scope, matching state/trace operation counts, and compliance with the recorded budget. Hidden results were not returned to solvers. No candidate was retried or replaced because of its outcome.

The actual project requires Python 3.14. The runtime used CPython 3.14.10 and application dependencies constrained by the project's lockfile, plus PyYAML 6.0.3 for the OntologyEX runner. No application source transpilation was used.

The tests execute the real Settings class, models, JWT and password functions, SQLModel/CRUD, templates, and login/recovery routes. Synthetic local configuration replaces deployment settings, implicit dotenv reads are disabled, and a real in-memory SQLite engine replaces the lazy PostgreSQL engine. A documented session adapter reproduces the baseline UUID-string driver boundary; the strict-UUID check disables that adapter and requires normalization by the candidate itself. Email is captured locally and outbound socket connections are blocked. This is not a production, browser or PostgreSQL-specific certification.

Before freezing, the unchanged baseline passed 26 of 45 task-specific cases and all 5 public cases, with 19 expected failures for requested new behavior. All three independently authored reference implementations passed their 15 task-specific and 5 public checks. This establishes that the evaluator runs, detects missing requested behavior, and admits a feasible solution; it does not establish exhaustive coverage.

A preflight method review found and resolved concurrent budget undercounting, missing-final-newline patch serialization, omission of new empty files from patches, and duplicate unset/empty environment coverage. All were resolved before solver execution. Per-run interprocess locks now protect counters, and emitted patches are replayed and compared to the exact evaluated source.

## 5. Resource observations

| Condition | Budgeted operations | Automatic native bootstrap queries | Additional native queries | Recorded response characters, including initialization | Median solver elapsed seconds |
|---|---:|---:|---:|---:|---:|
| Source only | 101 | 0 | 0 | 208,221 | 54.8 |
| Source + curated Markdown | 76 | 0 | 0 | 259,798 | 56.6 |
| Source + curated OntologyEX | 73 | 6 | 0 | 308,787 | 58.0 |

The source condition used 101 counted operations, Markdown 76, and OntologyEX 73. That is fewer operations in the context conditions in this sample: Markdown used 24.8% fewer and OntologyEX27.7% fewer than source alone. The difference between the two context conditions is only three operations across six implementations each.

These counts exclude free initialization. OntologyEX also executed six automatic native bootstrap queries, and both context conditions received a complete guide before their counted work began. Fewer later calls should therefore not be presented as an unqualified measure of total work saved.

Both context conditions delivered more recorded response text overall. OntologyEX's native response and query catalog add metadata beyond the shared guide. The wrapper's character counts exclude some outer transport framing and do not measure model tokens, model reasoning, billing or total input/output usage. **No token or dollar saving is established.**

Elapsed time includes model work, tool startup, checks and scheduling variation on a shared host. The small differences in these medians do not establish a speed advantage or disadvantage. Context preparation and maintenance effort were not measured as an amortized cost, so the pilot does not establish a return on that investment.

The defensible secondary observation is that providing curated context coincided with fewer wrapper operations. Task completion was unchanged, and the available measurements do not show a net cost or latency benefit.

## 6. The graph coverage improvement

A separate deterministic probe compared the old automatic snapshot with the new curated model. The probe was never shown to solvers and is not an extra agent trial.

| Changed file | Old downstream count | Curated downstream count | File mapping |
|---|---:|---:|---|
| `backend/app/core/security.py` | 0 | 17 | Unmapped → mapped |
| `backend/app/core/config.py` | 0 | 13 | Unmapped → mapped |
| `backend/app/api/deps.py` | 0 | 5 | Unmapped → mapped |
| `backend/app/utils.py` | 0 | 3 | Unmapped → mapped |
| `backend/app/api/routes/login.py` | 0 | 10 | Mapped in both |

For the security implementation file, the automatic snapshot had no mapping; the curated model mapped source facts and returned 17 declared downstream entities. Native impact queries now connect token creation with login, current-user checks and related consumers.

These counts describe declared reachability in the respective graphs. They do not measure runtime blast radius, establish a precise executable dependency slice, or imply that every returned entity changes for every edit to the file. The added relationships came from source curation, not a change to OntologyEX's automatic extractor.

Evidence: `coverage-comparison.json` and the two coverage audit logs.

## 7. What this supports

Supported within this setup:

- A source-cited model of this real workflow can be represented and queried through the actual OntologyEX implementation.
- Its complete facts can be matched exactly to a readable Markdown baseline.
- All 18 submitted patches passed the frozen behavioral checks and integrity gates.
- Source alone was sufficient for all three requested changes in both repetitions.
- Added context reduced counted operations in this sample while increasing recorded response text.

**The experiment did not establish a correctness advantage for OntologyEX, an advantage over the equivalent Markdown guide, or a cost/speed improvement.** It also did not establish that all three approaches are equivalent on other tasks. This is one public repository, one subsystem, three clearly specified tasks and two repetitions. Several requirements name the relevant public helpers, reducing the navigation burden. Prior model familiarity with the public project is uncontrolled, and the selected model was strong enough to reach the scoring ceiling.

The comparison used an adapted wrapper and automatic complete-context delivery, not the original Anthropic/Docker harness or a natural MCP discovery session. All relevant facts were delivered upfront, so the experiment does not assess the potential token benefit of selective graph retrieval on a much larger body of knowledge. Agents made no subsequent ontology queries.

Separate source copies and fresh prompts do not constitute OS isolation. The host filesystem was shared, with instructions forbidding access outside the wrapper. The wrapper logs and hashes support the recorded procedure, but are not a complete independent host-access audit. Acceptance tests are finite and do not constitute a full security review or a production-readiness claim.

## 8. Practical conclusion

For these changes, a capable agent using source inspection already succeeded. The current evidence does not justify positioning OntologyEX as an accuracy improvement over that baseline. A clear guide containing the same facts also matched its completion results.

The reusable deliverable is now concrete: an authentication model with source-backed cross-file relationships, an equivalent guide, a controlled implementation harness and an auditable set of successful patches. The model can support explicit dependency inspection; this pilot has not shown that its structure produces better implementations.

I would keep source inspection and a maintained guide as the baseline for this workflow. Further product claims should come from a real recurring workload where those approaches miss necessary relationships or evidence boundaries, selected before seeing comparative results. Repeating these same tasks or adding features merely to obtain a winning score would not resolve the uncertainty.

## Integrity and reproduction

The protocol was frozen at `2026-12-07T02:24:47.537045+00:00`, before every solver initialized. Its SHA-256 is:

`b02b5cf29e249271e5881253a36998c343c0fdd19c4f525c99914bccb13e3945`

All 35 frozen input hashes still match. All 18 patches replay exactly to their evaluated code, all operation counters reconcile with traces, and every assigned context delivery matches the intended condition without truncation. Both original repositories remain clean at the pinned revisions. A separate read-only agent audit independently reconciled the XMLs, traces, initial context, native response hashes and every patch against candidate contents; it found no discrepancies and reran no tests.

The evidence package includes the full protocols and prompts, matched context artifacts, runner/evaluator, hidden and public checks, independent reference patches and preflight logs, all 18 candidate patches and traces, native audits, acceptance XML/logs, merged results, environment metadata, and reconstruction instructions. It omits the reproducible source checkouts and installed interpreter/virtualenv. Hashes provide local consistency checks, not external timestamp attestation.

## Appendix: recorded runs

These observations are descriptive and should not be treated as independent benchmark tasks or causal latency estimates.

| Run | Task | Condition | Repetition | Checks passed | Budgeted operations | Response characters including initialization | Elapsed seconds |
|---|---|---|---:|---:|---:|---:|---:|
| e01 | strict_claim_contract | ontology | 1 | 20/20 | 13 | 60,845 | 114.214 |
| e02 | strict_claim_contract | markdown | 1 | 20/20 | 13 | 54,738 | 118.360 |
| e03 | strict_claim_contract | source | 1 | 20/20 | 23 | 42,832 | 96.166 |
| e04 | token_purpose_separation | markdown | 1 | 20/20 | 10 | 33,325 | 34.975 |
| e05 | token_purpose_separation | ontology | 1 | 20/20 | 10 | 44,377 | 47.184 |
| e06 | token_purpose_separation | source | 1 | 20/20 | 13 | 22,232 | 39.900 |
| e07 | signing_key_rollover | source | 1 | 20/20 | 18 | 41,072 | 56.648 |
| e08 | signing_key_rollover | markdown | 1 | 20/20 | 14 | 48,593 | 46.111 |
| e09 | signing_key_rollover | ontology | 1 | 20/20 | 11 | 44,580 | 45.621 |
| e10 | signing_key_rollover | source | 2 | 20/20 | 19 | 41,404 | 53.048 |
| e11 | signing_key_rollover | markdown | 2 | 20/20 | 16 | 38,433 | 67.086 |
| e12 | signing_key_rollover | ontology | 2 | 20/20 | 17 | 60,166 | 68.849 |
| e13 | token_purpose_separation | markdown | 2 | 20/20 | 11 | 36,202 | 40.249 |
| e14 | token_purpose_separation | ontology | 2 | 20/20 | 9 | 41,487 | 32.634 |
| e15 | token_purpose_separation | source | 2 | 20/20 | 13 | 21,866 | 42.231 |
| e16 | strict_claim_contract | ontology | 2 | 20/20 | 13 | 57,332 | 149.501 |
| e17 | strict_claim_contract | markdown | 2 | 20/20 | 12 | 48,507 | 116.053 |
| e18 | strict_claim_contract | source | 2 | 20/20 | 15 | 38,815 | 128.174 |

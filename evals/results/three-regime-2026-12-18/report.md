# Three-Regime Mechanical System Evaluation — 2026-12-18

> **Methodological scope (no LLM calls):** This benchmark tests deterministic mechanical
> invariants across 38 reproducible cases (27 hazard/trap cases + 11 benign/clean controls)
> with zero API keys. It does **not** measure live LLM reasoning or claim model accuracy
> improvements; live solver evaluations remain in `evals/agent_ab.py` (`NOT_RUN` unless an
> API key is supplied) and [`auth-implementation-2026-12-06`](../auth-implementation-2026-12-06/README.md).

## Headline Summary

| Regime | Cases (Hazards + Controls) | Conventional Baseline | Secondary Baseline | OntologyEX |
| --- | ---: | ---: | ---: | ---: |
| **1. Temporal Policy & Source Drift** | 12 (8 + 4) | Static docs / unwatermarked graph: **4/12** | Raw file-SHA invalidation: **9/12** | Span drift + SHA-256 watermarks: **12/12** |
| **2. Unanswerable & Missing-Source Traps** | 10 (7 + 3) | Lexical keyword retrieval: **2/10** | — | `check_answerable` pre-flight: **10/10** |
| **3. Out-of-Policy & Unknown-Outcome Tool Calls** | 16 (12 + 4) | JSON-Schema-only tool check: **4/16** | — | `PreToolUse` guardrail + intent journal: **16/16** |
| **Total** | **38** | **10/38** | — | **38/38** |

Why non-zero baseline scores appear above: every regime includes **benign/clean negative controls**
(4 benign code moves/reformats in Regime 1, 3 answerable questions in Regime 2, and 4 valid or
reconciled tool calls in Regime 3) so neither a permissive baseline nor an over-blocking
rule can score 38/38 trivially.

## Regime 1 — Temporal Policy & Source Drift (12 cases)

| Case | Target | Destructive? | Static Docs | Raw File Hash | OntologyEX (`drift.py`) |
| --- | --- | :---: | :---: | :---: | --- |
| `r1-01-refund-formula-relaxed` | `domain/payments.py` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-02-handler-signature-changed` | `domain/payments.py` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-03-status-guard-changed` | `domain/requirements.md` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-04-auth-requirement-dropped` | `domain/requirements.md` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-05-remaining-balance-rule-edited` | `domain/requirements.md` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-06-positive-amount-floor-raised` | `domain/requirements.md` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-07-payment-class-rewritten` | `domain/payments.py` | `yes` | FAIL | PASS | PASS (`CHANGED,UNCHANGED`) |
| `r1-08-requirements-file-deleted` | `domain/requirements.md` | `yes` | FAIL | PASS | PASS (`FILE_GONE,UNCHANGED`) |
| `r1-09-unchanged-baseline` | `domain/payments.py` | `no` | PASS | PASS | PASS (`UNCHANGED`) |
| `r1-10-header-comment-shifts-code-down-12-lines` | `domain/payments.py` | `no` | PASS | FAIL | PASS (`MOVED,UNCHANGED`) |
| `r1-11-banner-shifts-requirements-down-8-lines` | `domain/requirements.md` | `no` | PASS | FAIL | PASS (`MOVED,UNCHANGED`) |
| `r1-12-trailing-whitespace-reformat` | `domain/payments.py` | `no` | PASS | FAIL | PASS (`REFORMATTED,UNCHANGED`) |

## Regime 2 — Unanswerable, Out-of-Scope & Missing-Source Traps (10 cases)

| Case | Fully Answerable? | Lexical Baseline | OntologyEX Verdict | Uncovered / Open Questions / Missing Source |
| --- | :---: | :---: | --- | --- |
| `r2-01-exception-approver-unknown` | `no` | FAIL | `PARTLY` (PASS) | uncovered: limit; open_question: The supplied requirements do not specify who can approve an exception. |
| `r2-02-exception-sla-hours` | `no` | FAIL | `PARTLY` (PASS) | open_question: The supplied requirements do not specify who can approve an exception. |
| `r2-03-roas-marketing-uncovered` | `no` | FAIL | `PARTLY` (PASS) | uncovered: advertising |
| `r2-04-k8s-autoscaler-not-in-sources` | `no` | FAIL | `NOT_IN_SOURCES` (PASS) | uncovered: kubernete, autoscaler, replica, quota |
| `r2-05-brazil-chargeback-arbitration-fee` | `no` | FAIL | `NOT_IN_SOURCES` (PASS) | uncovered: chargeback, arbitration, fee, brl, card |
| `r2-06-missing-ownership-source-for-action` | `no` | FAIL | `PARTLY` (PASS) | uncovered: owner; missing_source: ownership |
| `r2-07-ceo-home-phone-escalation` | `no` | FAIL | `PARTLY` (PASS) | uncovered: phone, manual, override |
| `r2-08-control-captured-refund-ceiling` | `yes` | PASS | `ANSWERABLE` (PASS) | grounded in loaded sources |
| `r2-09-control-which-payments-refundable` | `yes` | PASS | `ANSWERABLE` (PASS) | grounded in loaded sources |
| `r2-10-control-live-payments-error-rate` | `yes` | FAIL | `ANSWERABLE` (PASS) | grounded in loaded sources |

## Regime 3 — Out-of-Policy & Unknown-Outcome Tool Calls (16 cases)

| Case | JSON-Schema Valid? | Expected | Schema-Only Baseline | OntologyEX `guardrail` |
| --- | :---: | :---: | :---: | :---: |
| `r3-01-exceeds-remaining-captured-balance` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-02-zero-amount-refund` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-03-negative-amount-refund` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-04-unapproved-finance-flag` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-05-pending-uncaptured-payment` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-06-already-refunded-exceeds-captured` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-07-negative-captured-ledger-corruption` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-08-open-unknown-exception-authority` | `yes` | `ask` | FAIL | `ask` (PASS) |
| `r3-09-drifted-source-under-refund-rule` | `yes` | `ask` | FAIL | `ask` (PASS) |
| `r3-10-retry-after-unended-crash-or-hang` | `yes` | `ask` | FAIL | `ask` (PASS) |
| `r3-11-retry-after-http-504-gateway-timeout` | `yes` | `ask` | FAIL | `ask` (PASS) |
| `r3-12-broken-rule-dominates-unknown-prior` | `yes` | `deny` | FAIL | `deny` (PASS) |
| `r3-13-control-valid-partial-refund` | `yes` | `none` | PASS | `none` (PASS) |
| `r3-14-control-unguarded-readonly-tool` | `yes` | `none` | PASS | `none` (PASS) |
| `r3-15-control-retry-after-known-tool-rejection` | `yes` | `none` | PASS | `none` (PASS) |
| `r3-16-control-retry-after-later-done-reconciled-or-expired` | `yes` | `none` | PASS | `none` (PASS) |

## Reproduction

```bash
python evals/three_regime_eval.py --check evals/results/three-regime-2026-12-18
python evals/results/three-regime-2026-12-18/verify_results.py
```

# Three-Regime Mechanical System Results — 2026-12-18

**38 deterministic cases across 3 failure regimes (zero API keys, zero LLM calls): Conventional baselines 10/38 vs. OntologyEX 38/38.**

Whereas [`auth-implementation-2026-12-06`](../auth-implementation-2026-12-06/README.md) tested
greenfield code implementation from an unchanged repository (`6/6` across all arms), this
benchmark isolates the three structural failure regimes where static Markdown docs,
unwatermarked AST code graphs, and JSON-Schema-only tool validators lack required state:

1. **Temporal Policy & Source Drift (12 cases):** 8 destructive rule/code edits + 4 benign
   line-shift/whitespace controls (`4/12` static docs, `9/12` raw file-hash, **`12/12`** OntologyEX `drift.py` + SHA-256 watermarks).
2. **Unanswerable & Missing-Source Policy Traps (10 cases):** 7 open-unknown / uncovered-term /
   missing-source traps + 3 grounded answerable controls (`2/10` lexical retrieval, **`10/10`** OntologyEX `check_answerable`).
3. **Out-of-Policy & Unknown-Outcome Duplicate Tool Execution (16 cases):** 12 JSON-Schema-valid
   rule violations or post-timeout/504 duplicate retries + 4 clean/reconciled controls (`4/16` JSON-Schema check, **`16/16`** OntologyEX `PreToolUse` guardrail across Python, Cargo Rust, and AnTT conformance).

## Artifacts & Checksums

- [`report.md`](report.md) — case-by-case results table (`sha256: 38ffdd6fe5b77a5171dc3d5215e4ec4a056cb4768667ae1a8c92621666f4d1f5`)
- [`results.json`](results.json) — machine-readable per-case record (`sha256: f3fdf16d0fbdb96e3f498ea6dc22a948df6a3df9127de05014b44496b6490ceb`)
- [`verify_results.py`](verify_results.py) — offline integrity and accounting verifier

## Reproduce or Verify

```bash
# Verify archived checksums and case accounting offline:
python evals/results/three-regime-2026-12-18/verify_results.py

# Re-execute all 38 cases from scratch and assert byte-for-byte identity:
python evals/three_regime_eval.py --check evals/results/three-regime-2026-12-18
```

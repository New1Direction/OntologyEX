# Rattle + AnTT verified trust kernel (`proofs/rattle`)

This package adds an AnTT / Rattle formal verification layer alongside `proofs/lean` and
`proofs/bend`, checked by **both** AnTT kernels (`judge` and the Aeneas/Lean-verified
`proved` kernel via `antt-core --kernel both`) and the 5-gate specification adversary
(`rattle-gate`).

## What it verifies

1. **Telemetry freshness and conflict gate** (`may_show_healthy`): stale, conflicting, or
   unreported samples never show healthy.
2. **Action health rollup** (`rollup`): no linked systems yields `UNLINKED`; any failing
   linked system forces `AT_RISK` regardless of sibling status; `REPORTED_OK` requires at
   least one linked system with no failures, warnings, staleness, unknowns, or upstream
   impacts.
3. **Evidence grade ladder** (`ladder`): bounded at `G3` (`NO_G4_PRODUCER`); rejections and
   unreviewed rules force `G0`; inferred rules stop at `G1`; passing checks are monotone and
   failing checks are antitone.
4. **Relationship origin and weakest-link path standing** (`standing_of`, `weaker`,
   `path_standing`): only `person_decision` yields `CONFIRMED`; `agent_proposal` is always
   `INFERRED`; no hop on a path reads weaker than the path itself.
5. **SHA-256 decision watermarks** (`watermark_standing`): any mismatch between the recorded
   evidence hash and the current file hash immediately downgrades `CONFIRMED` to `INFERRED`.
6. **Multi-source observation fusion** (`fuse`): fresh errors dominate fresh warnings and
   fresh `ok` readings; all-expired samples report `stale`.
7. **Compare-and-set decision slot** (`cas_apply` / `rattle/lib.rt::cas_slot`): stale or
   presence-mismatched expectations fail closed (`none`) without mutating state.

## Files

| Path | Purpose |
|---|---|
| `src/Spec.antt` | Domain types, ranks, and specification predicates |
| `src/Impl.antt` | Executable AnTT trust kernels |
| `src/Proof.antt` | 40+ zero-axiom theorems + concrete liveness witness |
| `src/Conformance.antt` | Normal-form evaluation of 1,781 conformance rows (`antt nf`) |
| `rattle/lib.rt` | `#![targets("x86_64-linux")]` `#![total]` imperative Rattle contracts |
| `gate.manifest` | `rattle-gate` dual-kernel + mutation-adversary manifest |

## Running locally

With [`New1Direction/rattle`](https://github.com/New1Direction/rattle) installed (`antt`,
`antt-core`, `rattle-gate`):

```bash
rattle-gate check proofs/rattle
python tests/rattle_conformance.py check
```

## Boundaries

- `rattle-gate check` elaborates from an empty cache, checks every emitted `.oantt` item in
  both `judge` and `proved` kernels with zero axioms, tests hypothesis non-vacuity (`⊥`),
  rejects trivial/domain mutants, and checks concrete normal forms.
- `tests/rattle_conformance.py` evaluates all 1,111 rollup rows, 64 grade-ladder rows,
  259 observation-fusion rows, 341 path-standing rows, and 6 watermark rows via `antt nf`
  and checks exact equality against `tests/conformance.py` (Python, Cargo Rust, and Lean 4).
- Upstream Rattle targets `x86_64-linux` only and is an unaudited research preview. Cargo
  Rust (`engine/`) remains OntologyEX's cross-platform runtime engine for macOS, Linux, and
  Windows.

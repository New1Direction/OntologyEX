# OntologyEX engine benchmark

Measured 2026-12-19T04:18:38Z on Apple M4 (10 usable CPUs), macOS-26.5.1-arm64-arm-64bit-Mach-O; CPython 3.13.13; rustc 1.95.0 (59807616e 2026-04-14); release build; commit 816ecb24116c.

Time, cost and correctness are reported apart. Times are medians with the p10–p90 range (nearest rank) in brackets. A comparison is given only when both engines gave the same answers.

## Repository discovery

CLI to CLI, process start included, on a generated repository (synthetic). Input: files 5,900, manifests 125.

| | Python | Rust |
|---|---|---|
| Wall time | 490.1 ms (463.4 ms–514.4 ms) | 42.8 ms (41.8 ms–43.4 ms) |
| CPU time | 484.2 ms (460.9 ms–502.4 ms) | 40.6 ms (39.8 ms–41.5 ms) |
| Cores used | 0.99 | 0.95 |
| Peak memory | 26.4 MiB | 15.5 MiB |

**Answers: SAME.** Byte-identical output in every run (1,319,391 bytes, sha256 9cd6efd8d929).

Rust: 11.5× faster, 11.9× less CPU, 1.7× less memory.

## Entity context, every entity of the demo

As the control room computes it: Python in its own process, Rust through a persistent ontologyex-view worker over a prepared bundle; the demo bundle (synthetic). Input: entities 18.

| | Python | Rust |
|---|---|---|
| Wall time | 0.8 ms (0.8 ms–0.8 ms) | 0.9 ms (0.8 ms–1.0 ms) |
| CPU time | 0.8 ms (0.8 ms–0.8 ms) | 0.3 ms (0.3 ms–0.3 ms) |
| Cores used | 1.0 | 0.33 |
| Peak memory | not measured | not measured |

**Answers: SAME.** The same answer for all 18 entities, in every run.

Rust: 1.2× slower, 2.5× less CPU.

## OTLP receiver under load

OTLP/HTTP protobuf from Python client processes on the same machine, a fresh receiver per run (synthetic spans). Input: spans per request 1,000, clients 4, seconds 8.0.

| | Python | Rust |
|---|---|---|
| Spans per second | 246,888 (220,520–247,116) | 10,188,023 (10,087,280–10,683,035) |
| Receiver CPU, cores used | 1.01 | 2.3 |
| Spans per CPU-second | 244,557 | 4,517,242 |
| Peak memory | 52.8 MiB | 18.7 MiB |
| Client processes, cores used | 0.06 | 1.36 |
| Failed requests | 0 | 0 |

**Answers: SAME.** Every acknowledged span was counted, and the observation each engine emitted after the load equals the Python reference window computed on the same spans.

Rust: 41.3× the throughput, 18.5× the work per CPU-second, 2.8× less memory.

## Caveats

- None found.

## Conditions

| | |
|---|---|
| ontologyex-discover | release, 5,058,528 bytes, sha256 `9ed403b1f23d4f79` |
| ontologyex-view | release, 1,240,272 bytes, sha256 `3b1acea439603ce5` |
| ontologyex-feeds | release, 3,213,584 bytes, sha256 `f406eded76778f22` |
| Engine crate version (engine/Cargo.toml) | 0.1.0 |
| Load average at start | [2.14, 2.89, 3.12] |
| Settings | repo_modules 165, runs 10, context_runs 10, receiver_runs 3, seconds 8.0, clients 4, quick False |

Reproduce: `python tests/bench_rust_engines.py --engine-dir engine/target/release` after `cargo build --release --locked --manifest-path engine/Cargo.toml --bins`. Numbers depend on the machine; the answers should not.

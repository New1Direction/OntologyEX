# Independent authentication change benchmark

The three public task prompts are in `../tasks-public.json`, keyed by task ID. Each
task starts independently from commit
`f4bcfaba7c85be3c6332cc74a20819f586dcdbc6`. The evaluator mapping is in
`task_specs.json`. There are 15 collected hidden pytest cases for each task and
five shared public smoke cases. No reference implementation or gold patch is
provided by the task author.

## Execution

Use the [portable harness](../README.md) to run these cases with their recorded
runtime and candidate environment. `benchmark.py replay` runs the selected
15 task-specific cases plus all five public cases for each archived patch in a
fresh source copy. `benchmark.py evaluate` scores a closed new solver session.

These tests were hidden from the original solver sessions. They are now public
for audit and reproduction. Future solvers must not inspect this directory or
the published results. Because the host filesystem is shared, that restriction
is instruction-based; this wrapper is not an OS sandbox.

The task prompts explicitly state migration policies, accepted and rejected
claim forms, configuration names, response contracts, and compatibility
obligations. A candidate is scored only against its own task, not all three
independent alternative changes.

## Runtime substitutions and limits

The harness imports the candidate's real `config`, `security`, `models`,
`core.db`, `crud`, `utils`, `deps`, and login router. It uses the real pinned
PyJWT, Pydantic, SQLModel, FastAPI, Argon2/bcrypt and Python 3.14 dependencies.
No source is rewritten or translated for an older Python version.

1. **Settings environment.** The fixture supplies synthetic, local test values
   for the ordinary Settings inputs. It keeps the actual Settings class and
   Pydantic environment parsing. During construction it forces `_env_file=None`
   to prevent reading a host dotenv file. Tests of `PREVIOUS_SECRET_KEY` set the
   actual environment before importing the candidate; the field is never
   injected into a candidate that has not implemented it.
2. **Database engine.** The real `app.core.db` module is imported, creating only
   its lazy PostgreSQL engine. Its unused pool is disposed and its `engine` is
   replaced with a real in-memory SQLite engine before `deps` imports it. No
   PostgreSQL connection is opened. Real SQLModel tables, sessions, queries,
   account mutations, and password hashes execute against SQLite.
3. **UUID driver boundary.** The original PostgreSQL flow passes a UUID string
   to `Session.get`; SQLite's UUID binder expects a UUID object. A real Session
   subclass records the caller's value, then normalizes this one driver
   difference for the shared regression checks. The strict-claims UUID
   normalization case disables the adaptation and requires the candidate's
   actual lookup to work with the real SQLite driver. This does not require a
   particular helper function or query implementation.
4. **Application assembly.** A small actual FastAPI application mounts the
   candidate's real login router. Only its database dependency is overridden
   to use the test session. OAuth bearer extraction, access-token dependency,
   login, recovery, reset, serialization and HTTP error handling are real.
5. **Email transport.** `send_email` is replaced with a local message collector.
   Recovery token production, Jinja template rendering, link extraction and
   subsequent HTTP reset all run. No email is sent.
6. **Network denial.** Socket `connect`, `connect_ex`, and `create_connection`
   raise an assertion. FastAPI TestClient and SQLite run in process.
7. **Isolation.** Each test loads fresh application modules and real database
   metadata under fresh settings, then closes the client, session and engine.
   Candidate files are read only by the evaluator; bytecode and pytest cache
   writing are disabled. Tests create no files in the candidate checkout.

The expiration tests use current UTC NumericDates with large margins (five
minutes expired or at least thirty minutes in the future), not mocked clocks.
Issuance checks allow a fifteen-second tolerance around the configured
lifetime. The harness does not test a live PostgreSQL server, actual SMTP
delivery, frontend behavior, deployment, or unrelated routes.

## Evaluation integrity

The task author inspected only the pinned source tree and its own public and
private evaluator files. No context-author output, context folder, solver
output, or candidate implementation informed the tests. Baseline and any
independent specification-based validation must finish before the evaluator
is frozen and solver runs begin. Tests must not be changed in response to
solver performance.

## Baseline evidence

The untouched pinned source collected all 50 cases with no fixture or import
errors. The failures are requested changes that the original code does not
implement; each task also has passing regression controls.

| Suite | Passed | Expected new-behavior failures | Total |
| --- | ---: | ---: | ---: |
| Signing-key rollover | 12 | 3 | 15 |
| Token-purpose separation | 6 | 9 | 15 |
| Strict claim contract | 8 | 7 | 15 |
| Public smoke | 5 | 0 | 5 |

Detailed results are in `ontologyex-followup/private/baseline-results.xml` and
`baseline-summary.json` inside the [historical evidence archive](../../results/auth-implementation-2026-12-06/evidence.zip). A pre-freeze method review found that the initial
fixture used an empty environment value for both the unset and explicitly
empty previous-key cases. The fixture was corrected to delete the variable
for the unset case. The two affected cases and all five public smoke checks
were rerun: six passed and the absent-setting baseline failure remained as
expected. That run is in `unset-empty-baseline-results.xml`. The public task
requirements and hidden test expectations did not change. Git status for the
pinned source remained clean after evaluation.

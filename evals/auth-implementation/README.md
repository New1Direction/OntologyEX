# Authentication implementation evaluation

This package reexecutes the submitted patches from a three-condition coding
pilot and prepares the same tasks for new, independently driven model sessions.
The [recorded experiment](../results/auth-implementation-2026-12-06/README.md)
contains the original frozen code, prompts, traces, patches and scores. These
portable scripts were written afterward; they are not the scripts whose hashes
appear in the original protocol.

The historical result was a tie: all 18 implementations passed their 15
task-specific cases and five shared regression cases. There were three tasks,
three conditions and two fresh sessions per task/condition. Fifty unique cases
were reused across the runs; 360 executions are not 360 independent samples.
No accuracy, speed, token-cost or dollar-cost advantage was established.

## Set up the recorded application runtime

Requires Git, `uv`, and Linux or macOS (`runner.py` uses `fcntl` locks).
The harness itself uses Python 3.11+, but the pinned application's real code and
dependencies require the recorded CPython 3.14.10 environment. Setup downloads
public source and dependencies. Reexecution makes no model calls and the tests
use synthetic settings, SQLite, captured email and blocked socket connections.

Set `AUTH_KIT` to this OntologyEX checkout and choose a disposable directory
outside the source checkout. These commands work from any current directory:

```bash
AUTH_KIT=/absolute/path/to/OntologyEX
AUTH_WORK=/absolute/path/to/auth-eval-work
mkdir -p "$AUTH_WORK"

git clone --no-checkout https://github.com/fastapi/full-stack-fastapi-template.git "$AUTH_WORK/source"
git -C "$AUTH_WORK/source" checkout --detach f4bcfaba7c85be3c6332cc74a20819f586dcdbc6

uv venv --python 3.14.10 "$AUTH_WORK/venv"
uv pip install --python "$AUTH_WORK/venv/bin/python" \
  -r "$AUTH_KIT/evals/auth-implementation/auth-requirements.txt" \
  -c "$AUTH_KIT/evals/auth-implementation/locked-constraints.txt"
```

`installed-versions.json` records the 44 distributions actually needed by the
evaluation. Preparation checks those versions and Python exactly. The larger
constraint list was derived from the application's lockfile; unneeded packages
are not installed merely because they appear in the constraints.

## Reexecute all 18 archived patches

```bash
"$AUTH_WORK/venv/bin/python" "$AUTH_KIT/evals/auth-implementation/benchmark.py" replay \
  --source "$AUTH_WORK/source" --work-dir "$AUTH_WORK/replay" \
  --python "$AUTH_WORK/venv/bin/python"
```

An existing checkout matching all 252 recorded source entries can replace
`$AUTH_WORK/source`. The four dangling source symlinks are copied as symlinks;
setup does not follow them or copy a virtualenv. Only pinned source entries are
copied, so unrelated untracked files never enter candidates.

The replay command verifies the published archive hash, copies each patch and
its original solver trace into a new directory, applies the patch to its own
fresh baseline, and executes the actual task tests. It never copies historical
acceptance results into the new run. Scoring also verifies that the submitted
patch recreates the candidate exactly, edits remain in scope, and recorded
operation/check counts satisfy the limits. Existing nonempty work directories
and existing evaluation results are refused.

The new directory contains `reexecution.json`, `results.json`, and separate
`runs/eNN/acceptance.xml`, `acceptance.log` and `evaluation.json` files. The
reexecution summary identifies new test results. Copied solver counts, timings
and traces remain historical observations; rerunning tests does not rerun the
models or provide new accuracy samples. `--only e01 e02 e03` permits a named
subset and the output records the selected run count. The default is all 18.

## Prepare new model sessions

```bash
"$AUTH_WORK/venv/bin/python" "$AUTH_KIT/evals/auth-implementation/benchmark.py" prepare \
  --source "$AUTH_WORK/source" --work-dir "$AUTH_WORK/new-trials" \
  --python "$AUTH_WORK/venv/bin/python"
```

This creates 18 independent source copies, the fixed task assignment and
schedule, and a new hash manifest. It records the portable scripts, actual
native OntologyEX Python sources, copied context, task/test files, runtime and
configuration. Worker invocations and scoring reject changed frozen inputs.
The old OntologyEX commit is recorded as historical provenance; new runs use
the native tools in the current checkout, whose file hashes are recorded.

Use an external model driver to start one fresh session for each assignment
in `run-config.json`. Keep the model, effort, source tools and budget consistent
and record exact provider/version, prompts and usage separately. This package
does not contain a model API client or reproduce the original ChatGPT backend.
Do not expose published tests, reference patches, recorded solver outputs or
other sessions to participants. The driver must expose only the worker command
and return its full response. Example first request:

```bash
"$AUTH_WORK/venv/bin/python" "$AUTH_KIT/evals/auth-implementation/runner.py" \
  --work-dir "$AUTH_WORK/new-trials" --run e01 <<'JSON'
{"op":"init"}
JSON
```

The worker accepts one JSON request or an array on stdin. Initialization returns
the public task, source/edit/check tool schemas and the assigned context:

| Condition | Initial context | Optional native read queries |
| --- | --- | --- |
| `source` | None | None |
| `markdown` | Entire curated guide | None |
| `ontology` | Actual native `get_entity_context` response containing the same complete guide | Six read tools |

The common guide is [the authentication example](../../examples/auth-workflow/README.md).
Initialization and submission are free; source reads, searches, edits, public
test calls, check-file reads and optional native queries each use one of 36
operations. At most five public test calls are allowed. Initial responses are
limited to 48,000 characters; other responses to 24,000. The driver must avoid
applying a smaller hidden output limit, especially during initialization.
Failed operations inside an initialized, open session consume budget. The
ontology bootstrap query is separately audited and is not a budgeted follow-up
query. Supplied context describes the baseline and does not refresh after edits.

Participants may write only `backend/app/**/*.py`, run only the fixed public
checks, then close the run with a nonempty `submit` summary. They must use the
wrapper for all evidence and edits. They must not inspect sibling files, the
wrapper code, hidden tests, other agents or results, browse or run arbitrary
shell code. The wrapper restricts its own operations and serializes updates
with a lock. These instructions are not an OS sandbox or a comprehensive
host-access audit. A separate hardened sandbox is needed for hostile code or
participants; this package runs trusted public experimental patches locally.

After every participant has submitted, score and aggregate:

```bash
"$AUTH_WORK/venv/bin/python" "$AUTH_KIT/evals/auth-implementation/benchmark.py" evaluate \
  --work-dir "$AUTH_WORK/new-trials"
"$AUTH_WORK/venv/bin/python" "$AUTH_KIT/evals/auth-implementation/benchmark.py" report \
  --work-dir "$AUTH_WORK/new-trials"
```

`evaluate --run e01` selects a single closed run. Every task starts from the
same baseline; their changes are independent alternatives, not a cumulative
authentication patch. The [evaluator notes](private/README.md) explain the real
application modules exercised and the environmental substitutions.

## Porting changes and interpretation

The application tests, public requirements, context content, source manifest,
case counts and operation/output limits preserve the original assets. Porting
adds explicit work/source/interpreter paths, source/dependency verification,
native-code hashes, fresh-only replay outputs and robust handling of symlinks.
It also fixes bookkeeping for calls rejected before initialization, after
closure or after budget exhaustion: they are logged as attempts but do not
falsely increment the trace's consumed-operation count. The original 18 traces
did not hit this bookkeeping edge. Failed operations within the available
budget still count. Executed checks are recorded separately from rejected check
attempts, and check-count reconciliation is enforced during scoring. Git patch
sections are explicitly delimited so adding an empty Python file before other
changed files also replays correctly. Git application ignores any enclosing
checkout, allowing the disposable work directory to live under `build/`.

New experiments must freeze their own inputs before solving and report all
assigned outcomes. The original task author was separate from the context
author, but these are three authored tasks on one workflow, not a random sample
of production work. The source-only arm also succeeded in every historical
run. Ontology initialization returned more text; fewer budgeted operations
therefore do not establish lower total context, token use, cost or latency.
The original ontology participants made no extra graph queries after the
bootstrap, so the experiment did not test selective graph navigation.

No production settings or real credentials are used. FastAPI template source
is MIT-licensed; its license is included with the historical evidence archive
and is present in every prepared source copy. Nothing here deploys or merges
the recorded candidate patches.

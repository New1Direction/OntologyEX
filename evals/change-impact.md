# Change-impact agent comparison

`impact_ab.py` compares the same model on source-grounded change-impact tasks.
Both arms have a real shell with `rg`, Git and Python, running in a fresh,
offline Docker container with a read-only root and a read-only repository. The
treatment additionally receives OntologyEX's read-only tools, including
`analyze_change` and `analyze_impact`. No domain skill is supplied by default.
The arm that goes first alternates by question.

The predeclared questions and expected source references are in
[`datasets/change-impact.json`](datasets/change-impact.json). Preflight checks
the pinned commit, clean checkout, and each evidence anchor before making model
calls. `answers.jsonl` records responses, tool names, tokens, time, and whether
cited files and line ranges exist. `trace.jsonl` contains the full tool inputs
and outputs; the OntologyEX audit is separate. These artifacts contain the
repository content seen by the model. Citation existence does **not** prove the
cited text supports a claim. Review the answers and evidence semantically and
record unsupported claims separately; the benchmark does not calculate a
phrase-matching accuracy score.

The model provider receives questions and tool output. Use public repositories
or obtain explicit authorization before sending any private source. The staged
repository and its parent directories must be readable by the Docker daemon;
only make a public, disposable copy world-readable. Do not place credentials in
that copy or the image. The image has no network connection and cannot access
the local API key when run by the harness.

## FastAPI coverage check

If `create_access_token` changes, which route should a reviewer inspect?
The FastAPI template [defines the function in security.py](https://github.com/fastapi/full-stack-fastapi-template/blob/f4bcfaba7c85be3c6332cc74a20819f586dcdbc6/backend/app/core/security.py#L22-L26).
The [login handler calls it on line 39](https://github.com/fastapi/full-stack-fastapi-template/blob/f4bcfaba7c85be3c6332cc74a20819f586dcdbc6/backend/app/api/routes/login.py#L23-L42).
The automatic graph left `security.py` unmapped. Across the
[five recorded file probes](results/auth-implementation-2026-12-06/coverage-comparison.json),
four files were unmapped and none returned downstream entities. The curated
graph returned downstream entities for all five.

To reproduce the first probe, prepare the [pinned FastAPI checkout](../examples/auth-workflow/README.md#verify-from-a-source-checkout)
and run this from the OntologyEX root with Python 3.11+ and PyYAML.
It scans source without running the app, calling a model or starting Docker.

```bash
PYTHONPATH=evals python - <<'PY'
import json, tempfile
from pathlib import Path
from impact_ab import Ontology, build_bundle, check_dataset

repo = Path("build/auth-source").resolve()
dataset = json.loads(Path("evals/datasets/change-impact.json").read_text())
errors = check_dataset(dataset, "fastapi-template", repo)
if errors:
    raise SystemExit(errors)
with tempfile.TemporaryDirectory() as tmp:
    auto = Path(tmp) / "automatic.json"
    build_bundle(repo, auto)
    for bundle in (auto, Path("examples/auth-workflow/bundle.json")):
        tools = Ontology(bundle, Path(tmp) / "audit.jsonl")
        result = json.loads(tools.call("analyze_change", {"files": "backend/app/core/security.py"}))
        print(bundle.name, result["touched_total"], result["impacted_total"], result["unmapped_files"])
PY
```

The automatic graph returned **0 touched and 0 downstream** for this file.
The curated graph returned **6 touched and 17 downstream**. The graphs
represent different levels of detail. These whole-file counts measure
declared reachability. They cannot establish relevance, runtime effects
or better agent decisions.

The next acceptance test should narrow the change to `create_access_token`.
Require a cited path from its definition through the [import](https://github.com/fastapi/full-stack-fastapi-template/blob/f4bcfaba7c85be3c6332cc74a20819f586dcdbc6/backend/app/api/routes/login.py#L10)
and call to `POST /login/access-token`. The other four routes in that file
should stay out of the direct caller list.

## Express coverage check

A second check uses the [pinned Express checkout](https://github.com/expressjs/express/tree/43fca52d28a422c8be48fd489cbd4f2d6152bab6)
from the same dataset. Substitute its path, the dataset ID `express` and
`lib/utils.js` in the probe above. Use just the automatic bundle. Two runs
reported this file as unmapped. The [parser definition](https://github.com/expressjs/express/blob/43fca52d28a422c8be48fd489cbd4f2d6152bab6/lib/utils.js#L162)
has a [direct caller](https://github.com/expressjs/express/blob/43fca52d28a422c8be48fd489cbd4f2d6152bab6/lib/application.js#L368).
Search the Express checkout to verify the reference and follow the setting
to its [consumer](https://github.com/expressjs/express/blob/43fca52d28a422c8be48fd489cbd4f2d6152bab6/lib/request.js#L231).

```bash
rg -n -F 'compileQueryParser(' lib
rg -n -F 'query parser fn' lib
```

These searches start with known names. To measure improvement, give both
methods the same edit, score the first five cited locations against a reviewed
answer key and count unrelated suggestions. Reserve unseen edits for evaluation.

## Prepare and run

Requires Linux, Docker, Python 3.11+, PyYAML, ripgrep and the Anthropic SDK. Build
an image from installed local commands and libraries; this step does not download
packages. It refuses to reuse an existing tag.

```bash
python evals/impact_sandbox.py --tag ontologyex-impact-eval:local
```

Clone the public repositories at the commits named in the dataset, create clean
copies accessible to the Docker daemon, and provide the path of each copy. For a
rootless daemon, this may require a world-readable copy in `/tmp`; use this only
for public source. Set `ANTHROPIC_API_KEY` through a private environment or
credential facility, not in an answer, script, or repository file.

```bash
python evals/impact_ab.py --repo-id fastapi-template --repo /path/to/public-fastapi-copy \
  --image ontologyex-impact-eval:local --out evals/runs/impact-fastapi \
  --key-env ANTHROPIC_API_KEY
```

```bash
python evals/impact_ab.py --repo-id express --repo /path/to/public-express-copy \
  --image ontologyex-impact-eval:local --out evals/runs/impact-express \
  --key-env ANTHROPIC_API_KEY
```

`--only ID ...` selects questions for a pilot. Existing nonempty output
folders are never overwritten. Remove the temporary image and copies after the
evaluation if they are no longer needed. This small, author-prepared question
set is a diagnostic, not an independent user study or a general benchmark.

`--arms control` or `--arms treatment` is available for a documented retry.
For a separate diagnostic, `--only ID --arms treatment --direct-impact-file
PATH` instructs the agent to call `analyze_change` before answering. That run
has a different prompt and must be reported separately from the paired test.

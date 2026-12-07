# Authentication workflow context

This example maps the authentication token lifecycle in the public
[FastAPI full-stack template](https://github.com/fastapi/full-stack-fastapi-template/tree/f4bcfaba7c85be3c6332cc74a20819f586dcdbc6).
It covers form login, access-token creation, browser storage and bearer requests,
the server's current-user dependency, logout cleanup, and password recovery.

The [fact inventory](facts.json) contains **24 source-grounded facts, 30 directed
fact relationships, and four explicit unknowns**. Every fact has inclusive,
one-based source references and SHA-256 hashes for its evidence spans. The
inventory also records hashes for all 20 cited source files. Its
[Markdown guide](guide.md) and [native bundle](bundle.json) present the same
information. The native root entity is `auth:workflow:token-lifecycle`; its eight
rule statements reconstruct the entire Markdown guide exactly when prefixed by
the guide's title.

This is AI-reviewed source curation in OntologyEX's control-room bundle format.
It is not a compiler-certified domain skill. It contains no human-confirmed
system links, live observations, production owner assignments, or execution
authorization. The tools' `NO_CONFIRMED_LINK` gaps are intentional. Relationships
describe declared source dependencies: reverse traversal gives source
reachability, not measured runtime impact. The bundle also has 51 fact-to-file
dependencies so a file change can be mapped to the facts that cite it.

## Verify from a source checkout

Reading and verifying this context requires Python 3.11+ and the kit's usual
`PyYAML==6.0.3` dependency. It does not install or run the FastAPI application.
The separate [implementation evaluation](../../evals/auth-implementation/README.md)
runs the app's behavior under Python 3.14.

From the OntologyEX repository root, prepare the pinned public source:

```bash
git clone https://github.com/fastapi/full-stack-fastapi-template.git build/auth-source
git -C build/auth-source checkout --detach f4bcfaba7c85be3c6332cc74a20819f586dcdbc6
python examples/auth-workflow/verify_context.py \
  --repo build/auth-source --out build/auth-context-verification
```

An existing checkout or exported source tree also works with `--repo`. The
verifier checks each cited file and evidence span against the recorded hashes;
Git metadata is not required for an export. It then uses this OntologyEX
checkout's actual read tools to check guide parity, entity lookup, dependency
direction, file mapping, and the missing ownership evidence. A mismatch exits
with a nonzero status, including under `python -O`.

The output directory must be new or empty. It receives `native_validation.json`
and `native_read_audit.jsonl`; the input context and source checkout remain
unchanged. These are new verification outputs, separate from the original
experiment's recorded audit. The command works from another working directory
when given paths to this script, the source tree, and the output directory.

## Regenerate the two presentations

The renderer is deterministic and reads the authored inventory without reading
or executing application code:

```bash
python examples/auth-workflow/render_context.py --out build/auth-context-rendered
python examples/auth-workflow/verify_context.py \
  --context build/auth-context-rendered \
  --repo build/auth-source --out build/auth-context-rendered-verification
```

`--facts /path/to/facts.json` selects another inventory with the same schema.
The renderer writes a copy of that inventory alongside `guide.md` and
`bundle.json`. It refuses to overwrite the input example or existing context
files. Editing an inventory creates a new context; it does not retroactively
change the evidence supporting the recorded experiment.

## Query the bundle

The native bundle works with the existing
[agent read tools](../../ontology-extraction/references/entity-context.md).
For example, a Python caller can use:

```python
from pathlib import Path
import sys

kit = Path("/path/to/OntologyEX")
sys.path.insert(0, str(kit / "ontology-extraction/scripts"))
import agent_tools

audit = Path("/path/to/new-output/auth-queries.jsonl")
audit.parent.mkdir(parents=True, exist_ok=True)
tools = agent_tools.Tools(
    agent_tools.Source(None, kit / "examples/auth-workflow/bundle.json"),
    agent_tools.load_policy(None),
    agent_tools.Audit(audit, "example-reader", "auth-workflow"),
    None,
)
context = tools.call("get_entity_context", {"id": "auth:workflow:token-lifecycle"})
impact = tools.call("analyze_change", {"files": "backend/app/core/security.py"})
```

Individual facts use `auth:fact:F01` through `auth:fact:F24`; source entities
use `auth:source:<key>` from the guide's source table. Calling `check_answerable`
checks lexical coverage and recorded gaps. Its result is not proof that an
answer is entailed by the source.

## Provenance and measured limits

The three data files are byte-for-byte copies of the inputs frozen before the
implementation trials. The context author did not receive hidden task
specifications, hidden tests, or solver outputs. The application source was
pinned to `f4bcfaba7c85be3c6332cc74a20819f586dcdbc6`; the original native tools
were pinned to OntologyEX commit `abcefa78a16648afc9b6c9bb20af75b2ca12f772`.
The `source_root_name` in `facts.json` records the historical directory label;
the portable scripts use the supplied `--repo` path.

The renderer and verifier here are portable adaptations of the original
scripts. The untouched original scripts, construction notes, manifests, audit,
and results are in the [recorded evidence](../../evals/results/auth-implementation-2026-12-06/).
Verification in a newer checkout tests compatibility with that checkout; it
does not reproduce the identity of the historical tool code.

In the recorded implementation evaluation, all three conditions passed all
their tasks. That result did not demonstrate an accuracy advantage from this
context. Native graph navigation after the initial root response was not used
by the solvers, so that run did not test selective retrieval's value. See the
[evaluation instructions and limitations](../../evals/auth-implementation/README.md).

The upstream source is MIT licensed; its
[copyright and permission notice](LICENSE-fastapi-template) is included here.

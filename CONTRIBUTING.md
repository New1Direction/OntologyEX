# Contributing to OntologyEX

A good first contribution is a small example where a reviewer would get the wrong answer.
Show the input, the current answer, the expected answer and the source lines that settle it.
Include a nearby case that should stay unchanged. The [FastAPI coverage check](evals/change-impact.md#fastapi-coverage-check)
illustrates the difference between finding a file and finding the right caller.

## Find the right layer

| Change | Start here |
|---|---|
| Extraction, compilation, review tools or control room | [Python scripts](ontology-extraction/scripts/) and [tests](tests/) |
| RDF terms, shapes or queries | [Ontology guide](ontology/README.md) and [SPARQL examples](examples/sparql/) |
| Discovery or performance | [Rust engine](engine/) and [parity checks](.github/workflows/rust-proof-foundation.yml) |
| Formal properties | [Verification guide](docs/business-verification.md) and [Lean proofs](proofs/lean/) |
| Comparative evidence | [Agent evaluations](evals/README.md) and [recorded results](evals/results/) |

## Run the checks

From the repository root, use Python 3.11 or newer in a [virtual environment](README.md#run-the-example).
Install the case dependencies even if the demo already works.

```bash
python -m pip install -r examples/cachetools-domain/requirements-case.txt
python -m unittest discover -s tests
python tests/golden.py check
```

Optional integrations skip when unavailable. To exercise the ontology and browser checks
that the [validator](.github/workflows/validator.yml) requires, put `chromium` or `google-chrome`
on your PATH and run the following in Bash.

```bash
python -m pip install -r examples/sparql/requirements-validation.txt 'sparq-rdf==0.1.6' 'playwright==1.55.0'
export ONTOLOGYEX_REQUIRE_BROWSER=1 ONTOLOGYEX_REQUIRE_SHACL=1
python -m unittest discover -s tests
```

For layout changes run `node --test tests/layout_engine.test.cjs`. For Rust changes run
`cargo test --locked --manifest-path engine/Cargo.toml`. The [maintainer notes](AGENTS.md#working-on-ontologyex-itself)
cover parity, benchmark generation and pinned Lean statements.

## Update the example

Rebuild into an unused directory. Check the version comparison and open the explorer before
replacing either published page. Only this fictional example should include source quotes here.

```bash
python examples/payments-domain/demo.py --out build/review
pyshacl -s ontology/v1/shapes.ttl -df nt -i none -m build/review/graph.nt
cmp build/review/explorer.html docs/examples/refund-ontology.html
cmp build/review/v2/payments-domain/report.html docs/payments-demo.html
```

If an intended change affects the output, copy the corresponding generated files to those
destinations and rerun the comparisons. For a deliberate change to a golden answer,
run `python tests/golden.py update --reason "describe the change"` and review the recorded diff.

## Before opening a pull request

- Include the regression test, the commands you ran and any skipped checks.
- Distinguish recorded facts from inferences. Keep unsupported claims open for review.
- Use fictional or redistributable fixtures. Cite the pinned revision and preserve upstream
  licenses for public examples. Keep private source, agent transcripts and audit logs out of Git.
- Check `git status --short` and `git diff --check`. Include only files needed for the change.

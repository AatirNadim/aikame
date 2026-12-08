# Dependency security

The dependency refresh replaces PyPDF2 with the maintained `pypdf` package,
removes unused LangGraph and the old LangChain umbrella package, and updates
the Poetry lockfile. Commit `pyproject.toml` and `poetry.lock` together.

## Known unresolved advisories

As of 8 December 2026, ChromaDB has no published patched version for these
advisories. ChromaDB is retained to preserve the existing local storage format;
the associated Dependabot alerts must remain open.

| Advisory | Issue |
| --- | --- |
| [GHSA-36p7-vc44-83pf](https://github.com/advisories/GHSA-36p7-vc44-83pf) | Server-side code injection through collection updates |
| [GHSA-2wm9-hf6c-p5cr](https://github.com/advisories/GHSA-2wm9-hf6c-p5cr) | Missing tenant authorization |
| [GHSA-xph7-9rjv-w5fr](https://github.com/advisories/GHSA-xph7-9rjv-w5fr) | Authorization scope checks |

Aikame uses an in-process `PersistentClient`. These advisories describe server
API and authorization paths; this does not constitute a patched dependency.
Do not expose the bundled ChromaDB package as a network service. Revisit the
alerts when upstream publishes a fix or a storage migration is planned.

## Local validation

After installing the locked dependencies, run:

```sh
poetry check --lock
HF_HUB_OFFLINE=1 ANONYMIZED_TELEMETRY=False poetry run python -m unittest discover -s tests -v
poetry build
```

The tests exercise PDF/text ingestion, Chroma storage/query/deletion, CLI
commands, FAISS persistence, and actual embedding inference using a tiny model
created locally. CLI tests substitute the downloaded embedding model. No hosted
LLM calls, credentials, or pretrained model downloads are required.

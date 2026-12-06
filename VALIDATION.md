# Local validation

## 2026-12-06: live Anthropic API check

Ran the opt-in tests in `tests/test_live.py` against the live Anthropic API with
agentsims 0.1.1 source, CPython 3.13.12 on Windows, and Anthropic SDK 2.16.0.

| Check | Result |
|---|---|
| Simulation tick | Run completed. Northland (FULL, `claude-sonnet-4-6`) used 878 tokens and returned 2 actions. Trade Council (LITE, `claude-haiku-4-5`) used 866 tokens and returned 3 actions. Both replies were valid JSON; the RULE agent used 0 tokens |
| Retrieval | Query formulation returned 3 queries, and synthesis turned the fixture into 1 event with a UTC timestamp |
| Cost | Simulation US$0.00955 (991 input, 753 output tokens); retrieval US$0.00167 (717 input, 190 output tokens). Estimated from the package's price table, not a billing record |
| Default suite | Without `AGENTSIMS_LIVE=1`: 19 passed, 2 skipped |

## 2026-12-03: 0.1.1

Validated the changes listed in [RELEASE.md](RELEASE.md#011-2026-12-03) on Windows,
with every dependency resolved fresh from PyPI into a new virtual environment for
each Python version.

| Check | Result |
|---|---|
| Offline pytest regression suite | 19 passed on each of CPython 3.10.19, 3.11.14, 3.12.12, 3.13.12, and 3.14.6, including two new tests and the four notebook executions |
| Warnings | No `datetime.utcnow()` deprecation or pytest-asyncio configuration warnings; only Matplotlib's headless-backend notice in three notebooks |
| New tests against 0.1.0 code | The report-path test, the UTC timestamp test, and the extended retrieval test fail on the 0.1.0 source and pass on 0.1.1 |
| Distribution build | Source distribution and wheel built with Hatchling 1.33.0; `twine check` passed for both files |
| Wheel installation | Installed the wheel into a clean Python 3.12 environment; the offline example run with `--db out/demo-run.db` reports `persisted to out\demo-run.db` |
| Ruff | Same findings as 0.1.0 under ruff 0.17.6 default rules, except the removed `utcnow` finding and one unused `noqa` on a new import that follows the existing pattern |

## 2026-12-02: pre-publication fixes

Revalidated after the fixes listed in [RELEASE.md](RELEASE.md#pre-publication-fixes-2026-12-02),
with Python 3.14.6 on Windows. Every dependency was resolved fresh from PyPI into new
virtual environments; the checks ran on a copy of this directory.

| Check | Result |
|---|---|
| Offline pytest regression suite | 17 passed, no skipped tests, including the four notebook executions |
| Supported Python versions | 17 passed on each of CPython 3.10.19, 3.11.14, 3.12.12, 3.13.12, and 3.14.6 (Windows, `uv`-managed interpreters) |
| Distribution build | Source distribution and wheel built with Hatchling 1.33.0 |
| Package metadata | `License-Expression: MIT`, `License-File: LICENSE`; author, project URLs, and 10 valid trove classifiers; `retriever` extra requires `ddgs>=9.16`; `twine check` passed for both files |
| Wheel installation | Installed wheel into a clean environment and ran the offline example outside the source directory |
| Live retrieval backend | `DuckDuckGoFetcher` returned three results for one live query |
| Line endings and checksums | No CR characters in any file; every entry in `SHA256SUMS.txt` verified |

Key tested dependency versions: Anthropic SDK 2.16.0, Pydantic 2.14.4, HTTPX 0.29.0,
Rich 15.0.0, FastAPI 0.165.0, Uvicorn 0.55.0, ddgs 9.16.1, pytest 9.2.0,
pytest-asyncio 1.5.0, Matplotlib 3.11.2, and twine 7.0.0.

Not exercised locally: live Anthropic or Tavily calls, Linux/macOS, a Jupyter
browser, or public hosting. The GitHub Actions workflow in
`.github/workflows/tests.yml` runs the suite on Linux for Python 3.10–3.14; its
first run happens after the initial push.

## 2026-11-24: initial extraction

Validated on 2026-11-24 with Python 3.14.6 on Windows. Dependencies were supplied
from the local wheel cache and existing Python installation in a dedicated
validation environment. This was not a clean online dependency resolution.

| Check | Result |
|---|---|
| Offline pytest regression suite | 17 passed, no skipped tests |
| Four scenario scripts | Two ticks each, fake LLM, persisted actions verified |
| Four notebooks | All code cells executed with fake LLM/retrieval backends |
| Notebook file format | All four pass nbformat 4.5 validation |
| Retrieval workflow | Queries and synthesized events persisted to SQLite |
| Database readers / API | Active run status preserved; read-only writes rejected; missing DB remains absent; connections close after query failure |
| Async usage | Public async entry point and nested synchronous failure behavior verified |
| Distribution build | Source distribution built, then wheel built from that distribution |
| Wheel installation | Installed wheel and ran offline example outside the source directory |
| Release hygiene | Local links, Python syntax, notebook outputs, unwanted artifacts, and credential/private-path patterns checked |
| Original inputs | 46 original files unchanged; archived source ZIP checksum verified |

Key tested dependency versions: Anthropic SDK 2.12.0, Pydantic 2.13.4,
HTTPX 0.28.1, Rich 15.0.0, FastAPI 0.141.1, Uvicorn 0.40.0,
pytest 9.0.3, Hatchling 1.32.4, and Matplotlib 3.11.0.

The tests produce existing `datetime.utcnow()` deprecation warnings, and the
headless plot backend warns that figures cannot be displayed. Neither prevented
cell execution or test completion. This validation did not exercise a Jupyter
browser, Linux/macOS, older supported Python versions, live model/search APIs,
or public hosting. The secret scan checks recognizable patterns and excluded
file types; it is not a guarantee about every possible sensitive string.

## Rerun

From the repository root (on macOS, use `shasum -a 256 -c` for the last step):

```sh
python -m pip install -e "./packages/agentsims[dev,demo]" matplotlib build
python -m pytest -q
python -m build ./packages/agentsims
sha256sum -c SHA256SUMS.txt
```

`python -m pytest -q` skips the two live API tests. To run them (billed, at most
about US$0.05), set `ANTHROPIC_API_KEY` in the environment or `.env`, then run
`AGENTSIMS_LIVE=1 python -m pytest -m live -v -s`.

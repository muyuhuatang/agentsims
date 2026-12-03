# Source release notes

This is a standalone extraction of the original AgentSims 0.1.0 Python source.
It is prepared for source distribution; no public repository, package upload,
or server deployment is performed as part of this extraction.

## Included

- Python simulator, role cards, memory, world updates, SQLite persistence,
  Anthropic adapter, and adaptive retrieval.
- Four scenario scripts and four notebooks with outputs and execution metadata
  removed.
- Nine cookbook guides, updated for the paths in this release.
- Local FastAPI demo, an offline example, and regression tests.
- Existing MIT license text, consistent with the source package's MIT metadata.

## Excluded

Existing environment files, credentials, tool settings, databases and exported
runs, the old website and its dependencies/builds, deployment packages, internal
planning notes, manuscript drafts and figures, and OS-generated metadata.
The original materials remain in their source location. No website or server
version is replaced by this package.

## Corrections made during extraction

- Added a synchronous adapter for custom async `BaseLLM` implementations so
  they work with the harness's worker threads. Its default token counts are zero;
  override `complete_json_sync` to report measured usage.
- Replaced global event-loop patching with an isolated loop for synchronous
  notebook calls, and added `await sim.run_async()` for async callers. Failures
  propagate without retrying the run or changing later asyncio/API behavior.
- Added explicit read-only database access for API readers and analysis tools.
  Reader connections do not initialize schema or change active run status.
- Closed API connections through a request dependency, bound the direct launcher
  to loopback, removed wildcard CORS and filesystem paths from health output.
- Fixed notebook handling of already-decoded database records and tick counts,
  corrected cookbook replay paths, and made project
  root discovery work from either the root or the notebooks directory.
- Added package README/license files and optional demo/notebook dependencies.
- Removed assumed public package/repository locations and unsupported scale or
  current-price claims from the main setup instructions.

## Pre-publication fixes (2026-12-02)

- The `retriever` extra now depends on `ddgs>=9.16`, the renamed successor of
  `duckduckgo_search`. `DuckDuckGoFetcher` imports `DDGS` from `ddgs`; its search
  call and result fields are unchanged.
- Package metadata declares the license as the SPDX expression `MIT` with
  `license-files`, instead of embedding the full license text. Building requires
  Hatchling 1.27 or later.
- Text files use LF line endings, enforced by `.gitattributes`, so `SHA256SUMS.txt`
  verifies on any platform.
- Restored the em dashes in `cookbook/08-website-demo.md`, which an earlier save
  had replaced with `?`.
- Added the author, project URLs, keywords, and classifiers for
  <https://github.com/muyuhuatang/agentsims>, plus clone instructions in the READMEs.
- Added a GitHub Actions workflow that runs the offline tests and the build on
  Python 3.10–3.14.

## 0.1.1 (2026-12-03)

- `SimulationResults.report()` now names the database file the run was written
  to. It used to say `agentsims.db` even when `--db` or `db_path` chose another
  file; the data itself was always written to the chosen file. `SimDatabase`
  exposes that location as the read-only `path` property.
- Event timestamps are timezone-aware UTC values from `datetime.now(timezone.utc)`
  instead of naive `datetime.utcnow()` values, which Python 3.12 deprecates.
  Timestamps serialized in persisted world states, retrieval records, and exports
  now end in `Z` (for example `2026-12-03T01:00:00.123456Z`). Records written by
  0.1.0 have no offset.
- `pytest.ini` sets `asyncio_default_fixture_loop_scope = function`, which removes
  the pytest-asyncio configuration warning.
- The package README, shown on PyPI, starts with `pip install agentsims` and the
  optional extras. It describes the source checkout as the way to get the offline
  example, scenarios, notebooks, and demo API.
- The demo API reports the installed package version instead of a fixed `0.1.0`.

## Known limitations

The scenarios and mock retrieval snippets are synthetic examples, not forecasts
or verified news. This extraction does not establish simulation accuracy or
performance at large agent counts. The harness allocates one worker per agent.

One writer should own a database at a time. Opening a regular read-write
`SimDatabase` marks existing `running` rows interrupted immediately; use
`SimDatabase(path, read_only=True)` for analysis while a simulation is active.

Agent exceptions are logged when verbose mode is enabled and replaced with empty
responses. Inspect recorded actions when diagnosing live provider failures.
The static token-cost table is an estimate and does not include retrieval costs.
The `llm` string argument does not override the FULL/LITE tier model mapping;
edit `TIER_MODELS` or provide a custom backend if another routing policy is needed.

Live Anthropic and Tavily calls require separate integration checks. On
2026-12-02, `DuckDuckGoFetcher` returned three results for one live query with
`ddgs` 9.16.1; search results and availability depend on that external service.
The local regression suite exercises the simulator and API with fake LLMs and
scripted fetch results, without provider credentials.

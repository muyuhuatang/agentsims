# AgentSims

A Python framework for time-stepped, LLM-powered multi-agent simulations.
Define actors with role cards, run them against a shared world state, and inspect
their actions through SQLite records, terminal replay, or a local HTTP API.

This source release contains the original Python simulator, four example
scenarios, four notebooks, nine cookbook guides, and a FastAPI demo. It does not
include the separately deployed website, historical run data, or deployment
archives.

Source: <https://github.com/muyuhuatang/agentsims> ·
PyPI: <https://pypi.org/project/agentsims/> ·
Website: <https://agentsims.agentsnet.org>

## Install

Requires Python 3.10 or later. To use the library in your own code:

```sh
python -m pip install agentsims
```

Optional extras: `agentsims[demo]` for the FastAPI demo, `agentsims[notebooks]`
for JupyterLab and Matplotlib, and `agentsims[retriever]` for DuckDuckGo search.

The PyPI package contains only the library. To run the offline example, scenario
scripts, notebooks, or demo API, install from source instead.

## Install from source

Clone the repository, then create and activate a virtual environment:

```sh
git clone https://github.com/muyuhuatang/agentsims.git
cd agentsims
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell: ./.venv/Scripts/Activate.ps1
python -m pip install -e ./packages/agentsims
```

Optional extras (run from this same directory):

```sh
python -m pip install -e "./packages/agentsims[demo]"
python -m pip install -e "./packages/agentsims[notebooks]"
python -m pip install -e "./packages/agentsims[retriever]"
```

## Start offline

This example uses a deterministic custom LLM backend, makes no network calls,
and needs no API key. It writes a new two-tick run to `agentsims.db`:

```sh
python examples/offline_simulation.py
```

Use `--db path/to/demo.db` to choose another database location. Parent directories
must already exist.

## Run an LLM scenario

Copy `.env.example` to `.env` and fill `ANTHROPIC_API_KEY` locally. The bundled
scenario scripts and notebooks load this file; library callers should set the
environment variable themselves. Live LLM calls use the provider's paid API.

```sh
python scenarios/geopolitics/us_china_trade.py
python scenarios/markets/global_market_crash.py
python scenarios/health/pandemic_outbreak.py
python scenarios/science/medical_breakthrough.py
```

Each script accepts `--retriever`, `--replay`, and `--export`. Run commands from
the repository root to keep the default database in the same location as the
demo API expects. Exported files and databases are ignored by Git.

The scenario retrieval examples use scripted `MockFetcher` responses. These are
synthetic fixtures, even when they use news outlet names or URLs. Retrieval query
generation and synthesis still call an LLM. `RetrieverEngine()` uses
`DuckDuckGoFetcher` by default; install the `retriever` extra to try that backend,
or explicitly supply a different fetcher.

## Python API

```python
from agentsims import RoleCard, Scenario, Simulation, Tier

scenario = Scenario(
    name="Policy discussion",
    ticks=3,
    initial_metrics={"tension_level": 0.3},
    agents=[
        RoleCard(name="Council", type="institution", tier=Tier.FULL,
                 goals=["Agree on a shared resource plan"]),
        RoleCard(name="Observers", type="public", tier=Tier.RULE),
    ],
)
results = Simulation(scenario).run()  # requires ANTHROPIC_API_KEY
try:
    results.report()
    print(results.db_summary())
finally:
    results.db.close()
```

`FULL` and `LITE` use the model identifiers in
`packages/agentsims/agentsims/core/harness.py`; `RULE` emits deterministic actions.
Provider availability and pricing can change. Cost figures in the source are
estimates from a static table, not billing records. No large-scale performance
claim is made by this release.

Each tick crawls events, runs agents in worker threads, optionally retrieves
context, updates the world and memories, then persists a world snapshot and
actions. `BaseLLM`, `BaseCrawler`, `BaseWorldUpdater`, and `BaseWebFetcher` are
replaceable. See the offline example for a minimal custom backend. In async
applications or notebooks, `await sim.run_async()` runs on the current event loop.

## Inspect results

After generating a database, start the API locally:

```sh
python -m uvicorn main:app --app-dir apps/demo-api --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/docs>. The API reads an existing database in SQLite
read-only mode. Set `AGENTSIMS_DB` in your shell to read a database elsewhere.
It provides local access without authentication; public hosting is outside this
source package's setup.

For notebooks, install the `notebooks` extra and launch from their directory:

```sh
cd notebooks
python -m jupyterlab
```

Notebook outputs and execution metadata are cleared in this release. Running all
cells invokes the live LLM unless you supply your own backend.

## Guides and layout

| Directory | Contents |
|---|---|
| `packages/agentsims/` | Installable Python library and MIT license |
| `scenarios/` | Geopolitics, markets, public health, medical research |
| `examples/` | Offline example |
| `notebooks/` | Interactive scenario walkthroughs |
| `apps/demo-api/` | Read-only FastAPI service |
| `cookbook/` | [Quickstart](cookbook/01-quickstart.md), [scenarios](cookbook/02-custom-scenario.md), [tiers](cookbook/03-agent-tiers.md), [world updates](cookbook/04-world-updater.md), [crawlers](cookbook/05-custom-crawler.md), [database](cookbook/06-skynet-db.md), [replay](cookbook/07-replay-analysis.md), [API](cookbook/08-website-demo.md), [retrieval](cookbook/09-retrieval-engine.md) |
| `tests/` | Offline regression checks |

## Validate and build

```sh
python -m pip install -e "./packages/agentsims[dev,demo]" build
python -m pytest -q
python -m build ./packages/agentsims
```

Tests use fake LLMs and temporary databases, with no credentials or paid calls.
Install `matplotlib` (or the `notebooks` extra) to include notebook execution tests;
otherwise those four checks are skipped.

Two opt-in tests in `tests/test_live.py` call the real Anthropic API, so they are
billed: one simulation tick with a FULL, a LITE, and a RULE agent, and one
retrieval query formulation and synthesis. They read `ANTHROPIC_API_KEY` from the
environment or `.env`. A run costs at most about US$0.05, and each test fails if
its measured cost exceeds US$0.10. They are skipped unless you opt in:

```sh
AGENTSIMS_LIVE=1 python -m pytest -m live -v -s
# Windows PowerShell: $env:AGENTSIMS_LIVE = "1"; python -m pytest -m live -v -s
```

The wheel contains the library; the source repository also contains examples,
notebooks, and the API. See [RELEASE.md](RELEASE.md) for extraction scope and
known limitations and [VALIDATION.md](VALIDATION.md) for the local test record.
MIT license: [LICENSE](LICENSE).

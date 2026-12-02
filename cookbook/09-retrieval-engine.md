# 09 — Adaptive Retrieval Engine

How to use the `RetrieverEngine` to automatically detect when agents are looping or lacking information, fetch relevant context, and inject it back into the simulation.

## The problem it solves

LLM agents have two failure modes over long runs:

**Behavioral loops** — an agent repeats the same action type and content across 3+ ticks because its context hasn't changed enough to force a new decision. The simulation stagnates: tension stops moving, agents issue identical statements, relationships never update.

**Information gaps** — an agent's reasoning reveals it is guessing. It says "assuming...", "without knowing...", or asks questions it can't answer. Its decisions are built on fabricated assumptions rather than facts.

The `RetrieverEngine` monitors every agent response, detects these failure modes, and automatically retrieves and injects the specific information that would resolve them — before the next tick.

## Quickstart

```python
from agentsims import Simulation, RetrieverEngine

sim = Simulation(scenario, retriever=RetrieverEngine())
results = sim.run()
```

The default fetcher is `DuckDuckGoFetcher` (free, no API key). Install it:

```bash
python -m pip install -e "./packages/agentsims[retriever]"   # adds ddgs
```

## How it works

After every tick's agent responses are collected, the engine runs for each non-RULE agent:

```
1. LoopDetector.check()     →  behavioral loop? (same actions, no stance updates)
2. InfoGapDetector.check()  →  info gap in reasoning? (uncertainty phrases)
       ↓ triggered
3. QueryFormulator (Haiku)  →  generate 1–3 targeted search queries
4. WebFetcher               →  fetch results from web
5. ResultSynthesizer (Haiku)→  compress snippets into 1–2 simulation events
6. Inject                   →  events added to agent memory + global event log
                                (visible at the NEXT tick)
```

## Detection: when does it trigger?

### Loop detection (4 signals, any one fires)

| Signal | Description |
|---|---|
| Action type repetition | Same primary action type (`statement`, `policy`, etc.) in all 3 recent ticks |
| Content similarity | Jaccard similarity of action content across consecutive ticks ≥ 0.70 |
| Stance stagnation | No `stance_update` entries across all 3 ticks |
| Reasoning similarity | First 80 chars of reasoning near-identical across 3 ticks |

### Info gap detection (21 phrase patterns)

Fires when `reasoning` contains any of:

```
"i don't have information", "assuming that", "without knowing",
"i am uncertain", "it's unclear", "need real-time", "need current",
"what is the current", "if i had to guess", ...
```

## Configuration

```python
RetrieverEngine(
    fetcher=DuckDuckGoFetcher(),  # web backend (see below)
    loop_window=3,                # ticks to look back for loop detection
    loop_threshold=0.70,          # Jaccard similarity threshold (0.0–1.0)
    cooldown_ticks=2,             # min ticks between triggers per agent
    max_results_per_query=3,      # web results fetched per query
    verbose=True,                 # print trigger/inject lines to console
    enabled=True,                 # global on/off switch
)
```

**`loop_window`** — lower = more sensitive, fires sooner. Set to 2 for short runs, 4 for long ones.

**`loop_threshold`** — lower = more sensitive. Default 0.70 catches near-identical responses. Raise to 0.85 if you're getting false positives on legitimate repetitive behavior (e.g., an institution that genuinely issues the same type of statement each tick).

**`cooldown_ticks`** — prevents the engine from firing on every tick for a persistent loop. Default 2 means after a trigger at tick 5, the next earliest trigger for the same agent is tick 8.

## Web fetcher backends

### MockFetcher — testing (no network, no API key)

Returns scripted results keyed by query substring. Use this for development and integration tests.

```python
from agentsims.retriever.fetcher import MockFetcher, FetchResult

fetcher = MockFetcher(
    responses={
        "tariff": [
            FetchResult("Reuters", "https://reuters.com", "US imposes 25% tariffs on Chinese goods."),
            FetchResult("Bloomberg", "https://bloomberg.com", "China retaliates with 20% tariffs on US soybeans."),
        ],
        "semiconductor": [
            FetchResult("FT", "https://ft.com", "US expands chip export controls to all sub-7nm nodes."),
        ],
        "wto": [
            FetchResult("WTO", "https://wto.org", "WTO panel rules Section 301 tariffs violate GATT."),
        ],
    },
    # Fallback snippets when no key matches:
    default_snippets=[
        "Diplomatic sources report continued tensions between parties.",
        "Economic indicators show heightened uncertainty.",
    ],
)

sim = Simulation(scenario, retriever=RetrieverEngine(fetcher=fetcher))
```

### DuckDuckGoFetcher — free, no API key

```bash
python -m pip install -e "./packages/agentsims[retriever]"
```

```python
from agentsims.retriever.fetcher import DuckDuckGoFetcher

sim = Simulation(scenario, retriever=RetrieverEngine(
    fetcher=DuckDuckGoFetcher(timeout=10),
))
```

Free and requires no API key. Rate-limited for high-volume use — suitable for development and moderate production loads.

### TavilyFetcher — production quality

[Tavily](https://tavily.com) is designed specifically for LLM use. Returns clean, dense snippets and supports `search_depth="advanced"` for deeper context.

```bash
export TAVILY_API_KEY=tvly-...
```

```python
from agentsims.retriever.fetcher import TavilyFetcher

sim = Simulation(scenario, retriever=RetrieverEngine(
    fetcher=TavilyFetcher(api_key="tvly-..."),  # or reads from TAVILY_API_KEY
))
```

Free tier: 1,000 searches/month. Paid plans available.

### Custom fetcher

Subclass `BaseWebFetcher` to use any search API:

```python
from agentsims.retriever.fetcher import BaseWebFetcher, FetchResult
import httpx

class MyFetcher(BaseWebFetcher):
    async def search(self, query: str, top_k: int = 3) -> list[FetchResult]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get("https://my-search-api.com/search",
                                        params={"q": query, "n": top_k})
                resp.raise_for_status()
                return [
                    FetchResult(r["title"], r["url"], r["snippet"])
                    for r in resp.json()["results"]
                ]
        except Exception:
            return []  # always fail silently
```

## Reading terminal output

When retrieval fires you'll see:

```
  [retriever] United States | behavioral_loop — no stance updates in 3 consecutive ticks
    ↳ injected: US Commerce Dept expands chip export controls to all sub-7nm process nodes...
    ↳ injected: WTO panel rules Section 301 tariffs violate GATT Articles I and II...

  [retriever] China | behavioral_loop — same action type 'statement' in all 3 ticks
    ↳ injected: China redirects $180B in trade to ASEAN partners under RCEP framework...
```

The first line names the agent, trigger type, and reason. The `↳ injected:` lines are the synthesized events added to memory.

To suppress this output: `RetrieverEngine(verbose=False)`.

## Querying retrieval events from the DB

All triggers are persisted to `retrieval_events` in Skynet DB:

```python
from agentsims.db.database import SimDatabase

db = SimDatabase("agentsims.db")
records = db.get_retrieval_events(run_id)

for r in records:
    print(f"Tick {r['tick']} | {r['agent_name']} | {r['trigger_type']}")
    print(f"  Rationale: {r['rationale']}")
    print(f"  Queries: {r['queries']}")
    for ev in r["injected_events"]:
        print(f"  → {ev['content']}")
```

Filter by tick:

```python
records = db.get_retrieval_events(run_id, tick=5)
```

## Cost model

A retrieval trigger normally makes two LLM calls: query formulation and result
synthesis. Provider pricing, usage, and search fees determine the actual cost.
The simulation's token summary does not include these retrieval calls.

Run installation commands from the repository root. The scripted `MockFetcher`
examples below contain synthetic snippets, not verified news. They avoid web
search requests, but query formulation and synthesis still use a live LLM unless
you pass a custom backend.

## Integration test reference

The US-China scenario ships with `--retriever` support:

```bash
cd scenarios/geopolitics
python us_china_trade.py --retriever
```

Historical example observations (not reproduced by this release validation):
- 11 retrieval triggers across ticks 5, 8, 11, 14
- All triggered by stance stagnation (`behavioral_loop`)
- 22 events injected (2 per trigger)
- Agents referenced injected facts in subsequent reasoning (semiconductor controls, WTO rulings, rare earth threats)
- tension_level stabilized at 0.21 vs. collapsing to 0.00 in the baseline run

## Next steps

- [06 — Skynet DB](06-skynet-db.md) — query all retrieval_events after a run
- [05 — Custom Crawler](05-custom-crawler.md) — proactive data injection (complements reactive retrieval)

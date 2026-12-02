# 07 — Replay & Analysis

How to inspect, replay, and export simulation results.

## In-memory replay (terminal)

After `sim.run()`, replay the simulation tick by tick in the terminal:

```python
results = sim.run()

# Full replay from tick 1
results.replay()

# Replay a specific range
results.replay(start=5, end=10)
```

The replay prints each tick's world state diff and all agent actions in rich terminal output.

## Token usage report

```python
results.print_token_summary()
```

```
────────── Token Usage & Cost ──────────
Agent (tier)              Input    Output    Cost (USD)
United States (full)     35,680   11,567    $0.28
China (full)             40,503   13,668    $0.33
WTO (lite)               37,188   12,396    $0.10
Global Markets (rule)         0        0    $0.00
─────────────────────────────────────────
TOTAL                   113,371   37,631   $0.71
```

Programmatic access:

```python
summary = results.token_summary()
print(summary["total_cost_usd"])
print(summary["per_agent"])
```

## Export to JSON

```python
results.export("my_run.json")
```

The JSON file contains the full in-memory log: all ticks, all agent responses, all events. It is structured as:

```json
[
  {
    "tick": 1,
    "world_state": { ... },
    "agent_responses": {
      "<agent_id>": {
        "reasoning": "...",
        "actions": [...],
        "stance_update": {...}
      }
    }
  },
  ...
]
```

## DB-backed replay

The in-memory log and the Skynet DB are both available after a run:

```python
# In-memory (only available in the same process as the run)
results.replay()

# From the DB (survives crashes, available in any process)
replay = results.db_replay()
for entry in replay:
    print(f"Tick {entry['tick']}: {entry['world_state']['world_state']['metrics']}")
```

## Analyzing tension dynamics

```python
import json
from agentsims.db.database import SimDatabase

db = SimDatabase("agentsims.db")
run_id = "..."  # from results.run_id or db.list_runs()

replay = db.replay(run_id)
for entry in replay:
    tick = entry["tick"]
    metrics = entry["world_state"]["world_state"]["metrics"]
    tension = metrics.get("tension_level", 0)
    print(f"Tick {tick:3d}: tension={tension:.3f}")
```

## Analyzing agent reasoning

```python
actions = db.get_actions(run_id, tick=5)
for a in actions:
    print(f"\n{a['agent_name']} ({a['agent_tier']})")
    print(f"  Reasoning: {a['reasoning'][:200]}")
    for act in a["actions"]:
        print(f"  → {act['type']} [{act['intensity']:.1f}]: {act['content'][:80]}")
```

## Analyzing stance evolution

Stance updates are stored per agent per tick. Trace how relationships evolved:

```python
conn = __import__("sqlite3").connect("agentsims.db")
rows = conn.execute("""
    SELECT tick, agent_name, stance_update FROM agent_actions
    WHERE run_id = ? ORDER BY tick, agent_name
""", (run_id,)).fetchall()

for tick, name, stance_json in rows:
    stances = json.loads(stance_json)
    if stances:
        print(f"Tick {tick} | {name}: {stances}")
conn.close()
```

## Plotting metrics with matplotlib

```python
import matplotlib.pyplot as plt
import json
import sqlite3

conn = sqlite3.connect("agentsims.db")
rows = conn.execute(
    "SELECT tick, metrics FROM ticks WHERE run_id=? ORDER BY tick",
    (run_id,)
).fetchall()
conn.close()

ticks = [r[0] for r in rows]
tension = [json.loads(r[1]).get("tension_level", 0) for r in rows]
trade   = [json.loads(r[1]).get("trade_volume", 0) for r in rows]

plt.figure(figsize=(10, 4))
plt.plot(ticks, tension, label="tension_level", color="red")
plt.plot(ticks, trade, label="trade_volume", color="blue")
plt.xlabel("Tick")
plt.ylabel("Metric")
plt.title("World Metrics Over Time")
plt.legend()
plt.tight_layout()
plt.savefig("metrics.png", dpi=150)
```

## Comparing multiple runs

```python
db = SimDatabase("agentsims.db")
runs = db.list_runs(limit=5)

for run in runs:
    rid = run["id"]
    summary = db.get_run_summary(rid)
    final = run.get("final_metrics") or {}
    print(
        f"{run['name'][:30]:30s} | "
        f"ticks={run['ticks_completed']:3d} | "
        f"tension={final.get('tension_level', 0):.2f} | "
        f"actions={summary['total_actions']:4d} | "
        f"tokens={summary['total_tokens']:,}"
    )
```

## Jupyter notebook

A reference notebook is at `notebooks/us_china_trade.ipynb`. Open it with:

```bash
cd notebooks
jupyter notebook us_china_trade.ipynb
```

It runs the scenario and displays metrics inline using matplotlib.

## Next steps

- [06 — Skynet DB](06-skynet-db.md) — raw DB queries for deeper analysis
- [08 — Website & Demo API](08-website-demo.md) — inspect records over HTTP

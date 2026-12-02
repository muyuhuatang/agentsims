# 06 — Skynet DB

How to query the persistence layer after a run — or at any time during a run.

## What Skynet stores

Every tick is committed atomically. After a run you have:

| Table | Contents |
|---|---|
| `simulation_runs` | One row: name, domain, status, tick counts, metrics, timestamps |
| `ticks` | Full `WorldState` JSON snapshot per tick |
| `agent_actions` | Per-agent reasoning, actions JSON, stance updates, token usage |
| `world_events` | All crawler and action-derived events with tick, source, content |

## Opening the database

```python
from agentsims.db.database import SimDatabase

db = SimDatabase("agentsims.db")  # path to the SQLite file
```

The database is opened read-write by default. It uses WAL mode — safe for concurrent reads from the website or analysis scripts while a simulation is running.

## Listing runs

```python
runs = db.list_runs(limit=10, offset=0)
for run in runs:
    print(run["id"], run["name"], run["status"], run["ticks_completed"])
```

Each run dict includes: `id`, `name`, `domain`, `status` (`running`/`completed`/`interrupted`/`failed`), `ticks_total`, `ticks_completed`, `initial_metrics`, `final_metrics`, `created_at`, `completed_at`.

## Getting a specific run

```python
run = db.get_run(run_id)
# {"id": "...", "name": "US-China Trade War", "status": "completed", ...}
```

## Reading a tick's world state

```python
tick_data = db.get_tick(run_id, tick=5)
# {
#   "tick": 5,
#   "world_state": {
#     "tick": 5, "domain": "geopolitics",
#     "entities": {"<id>": {"name": "United States", "public_stance": "...", ...}},
#     "metrics": {"tension_level": 0.28, "trade_volume": 0.70},
#     "events": [...]
#   },
#   "metrics": {"tension_level": 0.28, "trade_volume": 0.70}
# }
```

## Reading agent actions at a tick

```python
actions = db.get_actions(run_id, tick=5)
for a in actions:
    print(a["agent_name"], a["agent_tier"])
    print("  Reasoning:", a["reasoning"][:100])
    print("  Actions:", a["actions"])
    print("  Tokens:", a["tokens_used"])
```

## Querying events

```python
# All events in the run
events = db.get_events(run_id, since_tick=0)

# Events since tick 5
events = db.get_events(run_id, since_tick=5)
```

## Full replay

```python
replay = db.replay(run_id)
for entry in replay:
    tick = entry["tick"]
    state = entry["world_state"]["world_state"]
    actions = entry["actions"]
    events = entry["events"]
    print(f"Tick {tick}: tension={state['metrics']['tension_level']:.2f}")
```

## Run summary

```python
summary = db.get_run_summary(run_id)
# {
#   "run": {...},
#   "total_actions": 104,
#   "total_tokens": 151002,
#   "top_actors": [{"agent_name": "China", "action_count": 28}, ...]
# }
```

## Using SimulationResults (after run())

```python
results = sim.run()

# These call into the DB using results.run_id
results.db_replay()    # same as db.replay(run_id)
results.db_summary()   # same as db.get_run_summary(run_id)
print(results.run_id)  # UUID for direct DB queries
```

## Direct SQLite queries

For custom analysis, open the DB directly with `sqlite3` or pandas:

```python
import sqlite3
import json
import pandas as pd

conn = sqlite3.connect("agentsims.db")

# Tension level over time
df = pd.read_sql("""
    SELECT tick, metrics FROM ticks
    WHERE run_id = ?
    ORDER BY tick
""", conn, params=[run_id])

df["tension"] = df["metrics"].apply(lambda m: json.loads(m).get("tension_level"))
print(df[["tick", "tension"]])
conn.close()
```

## Stale run recovery

If a simulation crashed, its run stays `running` in the DB. On the next `SimDatabase` open:

```python
db = SimDatabase("agentsims.db")
# _reap_stale_runs() runs automatically:
# all existing 'running' rows are marked 'interrupted' immediately.
# Use read_only=True when observing an active simulation.
```

You can then inspect the partial results:

```python
runs = db.list_runs()
interrupted = [r for r in runs if r["status"] == "interrupted"]
for r in interrupted:
    print(r["id"], r["ticks_completed"], "of", r["ticks_total"], "ticks completed")
    # All ticks_completed ticks are intact in the DB
```

## Local demo API

The included FastAPI service opens the database with `read_only=True`; it does
not initialize schema or mark live runs interrupted. Its default database is
`agentsims.db` in the repository root. See the next guide for launch commands.

For concurrent Python analysis, use:

```python
db = SimDatabase("agentsims.db", read_only=True)
try:
    print(db.list_runs())
finally:
    db.close()
```

## Next steps

- [07 — Replay & Analysis](07-replay-analysis.md) — replay in the terminal and export results
- [08 — Website & Demo API](08-website-demo.md) — run the local API

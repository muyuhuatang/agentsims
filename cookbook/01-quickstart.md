# 01 — Quickstart

Run your first simulation in under 5 minutes.

For a first run without a key, use `python examples/offline_simulation.py` from
the repository root after installation. The scenario below uses the live API.

## Prerequisites

- Python 3.10+
- Anthropic API key

```bash
export ANTHROPIC_API_KEY="your-api-key"
# PowerShell: $env:ANTHROPIC_API_KEY = "your-api-key"
```

## Install

```bash
# From source (current setup)
# From the repository root
python -m pip install -e ./packages/agentsims
```

## Run the reference scenario

The simplest way to start is the included US-China Trade War scenario:

```bash
python scenarios/geopolitics/us_china_trade.py
```

You'll see a live progress bar as ticks execute, then a summary:

```
────────────── AgentSims — US-China Trade War ──────────────
  Run ID: ab3de169-...
  Agents: 4  |  Ticks: 15  |  Domain: geopolitics

Simulating… ━━━━━━━━━━━━━━━━━━━━━━━━━━━ 100% 15/15

────────────── Simulation Report ──────────────
Tick 1: United States → policy: Comprehensive tariff review on manufactured goods
Tick 1: China → statement: China reaffirms its commitment to defending core interests
...
```

Options:

```bash
python scenarios/geopolitics/us_china_trade.py --replay    # step through tick by tick
python scenarios/geopolitics/us_china_trade.py --export    # write results to us_china_trade_results.json
```

## Write your own scenario in 10 lines

```python
from agentsims import Simulation, Scenario, RoleCard, Tier

scenario = Scenario(
    name="My First Simulation",
    domain="geopolitics",
    ticks=10,
    initial_metrics={"tension_level": 0.5},
    agents=[
        RoleCard(
            name="Actor A",
            type="country",
            tier=Tier.FULL,
            goals=["Expand influence in the region"],
            constraints=["Do not initiate military conflict"],
            relationships={"Actor B": "rival"},
            persona="Assertive. Uses economic pressure when threatened.",
        ),
        RoleCard(
            name="Actor B",
            type="country",
            tier=Tier.LITE,
            goals=["Maintain sovereignty", "Preserve economic stability"],
            constraints=["Respond proportionally to all provocations"],
            relationships={"Actor A": "rival"},
            persona="Defensive but firm. Prioritizes de-escalation only after interests are secured.",
        ),
    ],
)

sim = Simulation(scenario)
results = sim.run()
results.report()
```

## What happens next

- Results are automatically persisted to `agentsims.db` (SQLite)
- `results.run_id` gives you the UUID for later queries
- `results.print_token_summary()` shows token usage and cost per agent

## Next steps

- [02 — Custom Scenario](02-custom-scenario.md) — full control over agents, metrics, and constraints
- [03 — Agent Tiers](03-agent-tiers.md) — reduce costs with LITE and RULE agents
- [06 — Skynet DB](06-skynet-db.md) — query the database after a run

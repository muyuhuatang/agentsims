# 03 — Agent Tiers

How to use FULL, LITE, and RULE tiers to control cost without sacrificing realism.

## The three tiers

| Tier | Model | Input | Output | What it does |
|---|---|---|---|---|
| `Tier.FULL` | `claude-sonnet-4-6` | $3.00/1M | $15.00/1M | Full LLM reasoning, rich structured output |
| `Tier.LITE` | `claude-haiku-4-5` | $1.00/1M | $5.00/1M | Faster, cheaper — good for secondary actors |
| `Tier.RULE` | Deterministic | $0 | $0 | One neutral statement per tick, no API call |

The prices above describe the static estimates in this source version; they are
not a current provider quote. The release does not validate performance or cost
at large agent counts. Check provider billing for actual charges.

## Choosing tiers

**Use FULL for:**
- Key decision-makers (major powers, central banks, pivotal individuals)
- Agents whose reasoning quality directly affects outcome realism
- Agents you need to quote in reports or analysis

**Use LITE for:**
- Secondary actors that react to but don't drive the simulation
- Institutions with constrained, procedural roles (mediators, observers)
- Any agent where behavioral nuance matters less than presence

**Use RULE for:**
- Background actors: crowd behavior, small investors, minor nations
- Agents whose behavior is fully predictable from rules (price-following bots)
- Placeholder agents you plan to upgrade later

## Setting tiers

```python
RoleCard(name="United States", tier=Tier.FULL, ...)
RoleCard(name="WTO",           tier=Tier.LITE, ...)
RoleCard(name="Global Markets", tier=Tier.RULE, ...)
```

## What RULE agents do

RULE agents emit one deterministic action per tick:

```python
AgentResponse(
    reasoning="Rule-based agent: maintain neutrality.",
    actions=[Action(
        type="statement",
        content=f"{agent.name} maintains its standard position at tick {tick}.",
        intensity=0.1,
    )],
)
```

This is enough to keep them visible in the world state and event log without costing anything.

## Writing RULE agents well

Even though RULE agents are deterministic, their RoleCard is still injected into the world state visible to other agents. Write a meaningful `public_stance` by setting a descriptive persona:

```python
RoleCard(
    name="Retail Investors",
    type="market",
    tier=Tier.RULE,
    goals=["React to market signals"],
    persona="Panics on bad news, overbuys on good news. Follows herd behavior.",
)
```

## Dynamic tier upgrades (planned)

In a future release, any agent can be upgraded mid-simulation if it becomes pivotal:

```python
sim.upgrade_tier(agent_name="Minor Nation X", new_tier=Tier.FULL, at_tick=25)
```

This is not yet implemented — set tiers at scenario definition time.

## Token tracking

After a run, inspect actual usage per agent:

```python
results.print_token_summary()
```

Output:
```
────────── Token Usage & Cost ──────────
Agent (tier)              Input    Output    Cost (USD)
United States (full)     35,680   11,567    $0.28
China (full)             40,503   13,668    $0.33
WTO (lite)               37,188    12,396   $0.099
Global Markets (rule)         0        0    $0.000
─────────────────────────────────────────
TOTAL                   113,371   37,631   $0.71
```

## Next steps

- [04 — World Updater](04-world-updater.md) — custom metrics and conflict resolution
- [05 — Custom Crawler](05-custom-crawler.md) — replace MockCrawler with real data

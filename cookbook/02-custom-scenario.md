# 02 — Custom Scenario

How to define a scenario from scratch: agents, goals, constraints, metrics, and relationships.

## The Scenario object

```python
from agentsims import Scenario, RoleCard, Tier

scenario = Scenario(
    name="...",            # display name and DB label
    domain="geopolitics",  # geopolitics | economics | health | other (free text)
    ticks=50,              # how many simulation steps to run
    initial_metrics={      # starting values for world metrics (float 0.0–1.0 convention)
        "tension_level": 0.4,
        "trade_volume": 0.8,
    },
    agents=[...],          # list of RoleCard
)
```

`domain` is free text — it appears in prompts and the DB, so pick something descriptive.

## RoleCard fields

```python
RoleCard(
    name="United States",       # unique identifier used in relationships and stance_update
    type="country",             # country | institution | market | individual (free text)
    tier=Tier.FULL,             # FULL | LITE | RULE
    goals=[                     # what this agent is trying to achieve
        "Reduce trade deficit",
        "Maintain technological leadership",
    ],
    constraints=[               # hard rules the agent will never violate
        "Do not initiate military conflict",
        "Impose tariffs when economic interests are threatened",
    ],
    relationships={             # starting dispositions toward other agents (by name)
        "China": "rival",
        "EU": "ally",
        "WTO": "neutral",
    },
    persona=(                   # behavioral style injected into the system prompt
        "Confrontational and transactional. Uses economic pressure as a primary tool. "
        "Does not wait for multilateral consensus before acting."
    ),
)
```

### Writing effective goals

Goals should be concrete and measurable where possible. Vague goals produce vague reasoning.

| Weak | Strong |
|---|---|
| "Be successful" | "Increase export market share by 20%" |
| "Protect interests" | "Block foreign acquisition of domestic semiconductor firms" |
| "Maintain stability" | "Keep tension_level below 0.5 throughout the simulation" |

### Writing effective constraints

Constraints prevent the cooperative-bias collapse that LLMs exhibit by default. At least one constraint should mandate adversarial behavior if your scenario involves conflict.

```python
# Too weak — agent will default to cooperation anyway
constraints=["Act in the national interest"]

# Strong — agent is explicitly forced toward self-interest
constraints=[
    "Retaliate to every hostile action — do not allow provocations to go unanswered",
    "Never concede on technology transfer without binding enforcement mechanisms",
    "Treat diplomatic gestures with skepticism unless backed by concrete economic commitments",
]
```

### Writing effective personas

The persona is injected as free text into the system prompt. It shapes tone and default behavior beyond what goals/constraints specify.

```python
persona=(
    "Strategic and patient. Plays a long game — avoids short-term reactions that "
    "sacrifice long-term leverage. Meets economic aggression with economic aggression. "
    "Uses WTO proceedings as a diplomatic tool to isolate the US internationally."
)
```

## Relationships

Initial relationships are set in the RoleCard. They update dynamically during the simulation via `stance_update` in agent responses.

Valid disposition values are free text, but conventional values are:
- `"ally"` — cooperative, trust high
- `"neutral"` — no strong disposition
- `"rival"` — competitive, low trust
- `"hostile"` — active antagonism

```python
relationships={
    "China": "rival",
    "EU": "ally",
    "WTO": "neutral",
}
```

## World metrics

Metrics are floats stored in `WorldState.metrics`. They appear in every agent's world state prompt. The `DefaultWorldUpdater` manages `tension_level` automatically — add your own domain metrics alongside it.

```python
initial_metrics={
    "tension_level": 0.3,     # managed by DefaultWorldUpdater
    "trade_volume": 0.7,      # you update this in a custom updater (see guide 04)
    "alliance_cohesion": 0.6,
}
```

Agents see these metrics every tick and are instructed to react to them. Name them descriptively so agents can reason about them.

## Multi-domain example: financial contagion

```python
scenario = Scenario(
    name="2026 Sovereign Debt Crisis",
    domain="economics",
    ticks=30,
    initial_metrics={
        "contagion_index": 0.2,
        "market_confidence": 0.7,
        "imf_intervention_probability": 0.1,
    },
    agents=[
        RoleCard(
            name="Peripheral Eurozone Country",
            type="country",
            tier=Tier.FULL,
            goals=["Avoid sovereign default", "Secure IMF/ECB bailout terms"],
            constraints=[
                "Cannot unilaterally print money (Euro member)",
                "Must present credible austerity plan to access emergency lending",
            ],
            persona="Desperate but politically constrained. Needs external rescue but faces domestic unrest.",
        ),
        RoleCard(
            name="ECB",
            type="institution",
            tier=Tier.FULL,
            goals=["Prevent Eurozone fragmentation", "Maintain price stability"],
            constraints=[
                "Cannot directly monetize sovereign debt under current mandate",
                "Must maintain political cover from core Eurozone members before intervening",
            ],
            persona="Cautious and mandate-bound. Will act decisively only when systemic risk is undeniable.",
        ),
        RoleCard(
            name="Bond Markets",
            type="market",
            tier=Tier.RULE,
            goals=["Price sovereign risk accurately"],
            constraints=[],
        ),
    ],
)
```

## Next steps

- [03 — Agent Tiers](03-agent-tiers.md) — choose the right model per agent
- [04 — World Updater](04-world-updater.md) — custom logic for how metrics evolve

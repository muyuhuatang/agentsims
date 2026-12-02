# 04 — World Updater

How to customize the physics of your simulation — what happens to the world when agents act.

## What the DefaultWorldUpdater does

Each tick, after all agents have responded, the updater:

1. **Validates** actions — drops actions from collapsed agents, rejects unknown types or out-of-range intensities
2. **Resolves conflicts** — opposing high-intensity `attack` actions: only the higher-intensity one applies
3. **Applies actions** — `statement`/`policy`/`negotiation` update the entity's `public_stance`; high-intensity `attack` (>0.8) sets the target to `sanctioned` status
4. **Updates metrics** — `tension_level` changes by `+0.08 × hostile_count − 0.01 × cooperative_count`

This is a sensible default for geopolitical scenarios. For other domains you'll want to override it.

## Writing a custom updater

Subclass `BaseWorldUpdater` and implement `update()`:

```python
from agentsims import BaseWorldUpdater
from agentsims.core.world import WorldState
from agentsims.core.agent import AgentResponse

class EconomicUpdater(BaseWorldUpdater):
    def update(
        self,
        state: WorldState,
        agent_responses: dict[str, AgentResponse],
    ) -> WorldState:
        new_state = state.model_copy(deep=True)
        new_state.tick = state.tick + 1
        new_state.events = []

        # Collect all actions
        for agent_id, response in agent_responses.items():
            for action in response.actions:
                self._apply(new_state, agent_id, action)

        # Custom metric update
        self._update_economy(new_state, agent_responses)

        return new_state

    def _apply(self, state, agent_id, action):
        from agentsims.core.memory import Event
        entity = state.entities.get(agent_id)
        if not entity:
            return
        state.events.append(Event(
            tick=state.tick,
            type="action",
            domain=state.domain,
            source=entity.name,
            content=f"{entity.name} → {action.type}: {action.content}",
        ))
        if action.type in ("statement", "policy", "negotiation"):
            entity.public_stance = action.content
        entity.last_actions = [f"{action.type}: {action.content}"] + entity.last_actions[:2]

    def _update_economy(self, state, responses):
        # Count trade-expansionary vs trade-restrictive actions
        expansionary = sum(
            1 for r in responses.values()
            for a in r.actions if a.type in ("trade", "alliance")
        )
        restrictive = sum(
            1 for r in responses.values()
            for a in r.actions if a.type in ("sanction", "withdrawal") and a.intensity > 0.5
        )
        # Update your custom metrics
        vol = state.metrics.get("trade_volume", 0.7)
        state.metrics["trade_volume"] = max(0.0, min(1.0,
            vol + expansionary * 0.02 - restrictive * 0.05
        ))
        conf = state.metrics.get("market_confidence", 0.6)
        state.metrics["market_confidence"] = max(0.0, min(1.0,
            conf + expansionary * 0.01 - restrictive * 0.03
        ))
```

Plug it in:

```python
sim = Simulation(scenario, updater=EconomicUpdater())
```

## Adding new action types

The `DefaultWorldUpdater.VALID_ACTION_TYPES` is checked on every action. If you define custom action types in your scenario, add them to your updater:

```python
class MyUpdater(DefaultWorldUpdater):
    VALID_ACTION_TYPES = DefaultWorldUpdater.VALID_ACTION_TYPES | {
        "cyberattack", "disinformation", "embargo",
    }

    def _apply_action(self, state, agent_id, action):
        super()._apply_action(state, agent_id, action)
        if action.type == "cyberattack":
            self._handle_cyberattack(state, agent_id, action)
```

Also update the action schema in the system prompt by subclassing `Simulation` or passing it directly to the `Scenario` level (advanced).

## Custom conflict resolution

Override `_resolve_conflicts()` for domain-specific rules:

```python
def _resolve_conflicts(self, actions):
    # Example: simultaneous sanctions from two agents are additive, not winner-takes-all
    return actions  # return all actions unfiltered
```

## Reality anchoring

For long simulations, agent behavior can drift. Every K ticks, inject ground truth:

```python
class AnchoredUpdater(DefaultWorldUpdater):
    ANCHOR_EVERY = 10  # ticks between reality anchors

    def update(self, state, responses):
        new_state = super().update(state, responses)
        if new_state.tick % self.ANCHOR_EVERY == 0:
            self._anchor(new_state)
        return new_state

    def _anchor(self, state):
        # Pull real-world values and overwrite metrics
        # e.g., from Yahoo Finance, a database, or a static config
        state.metrics["trade_volume"] = self._fetch_real_trade_volume()
```

## Tips

- Always call `state.model_copy(deep=True)` at the start — never mutate the input state
- Set `new_state.tick = state.tick + 1` and `new_state.events = []` before applying actions
- Metric values are visible to all agents each tick — keep them semantically meaningful
- Avoid high-frequency metric noise; agents react to metrics and noisy values produce noisy behavior

## Next steps

- [05 — Custom Crawler](05-custom-crawler.md) — inject real-world data each tick
- [06 — Skynet DB](06-skynet-db.md) — query how metrics evolved across a run

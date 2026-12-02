from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from typing import Optional

from agentsims.core.agent import Action, AgentResponse
from agentsims.core.memory import Event
from agentsims.core.world import WorldState, Entity


class BaseWorldUpdater(ABC):
    @abstractmethod
    def update(
        self,
        state: WorldState,
        agent_responses: dict[str, AgentResponse],  # agent_id → response
    ) -> WorldState:
        """Validate and merge agent responses into a new world state."""
        ...


class DefaultWorldUpdater(BaseWorldUpdater):
    """
    Validates actions, resolves conflicts, and merges into a new WorldState.
    - Implausible actions (e.g., collapsed entity acting) are dropped.
    - Conflicting actions (e.g., two agents simultaneously attacking each other)
      are resolved by intensity (higher intensity wins).
    - Public stances and relationships are updated from agent responses.
    """

    VALID_ACTION_TYPES = {
        "statement", "policy", "trade", "alliance",
        "sanction", "attack", "negotiation", "withdrawal", "other",
    }

    def update(
        self,
        state: WorldState,
        agent_responses: dict[str, AgentResponse],
    ) -> WorldState:
        new_state = state.model_copy(deep=True)
        new_state.tick = state.tick + 1
        new_state.events = []

        # Collect all valid actions with their source agent
        valid: list[tuple[str, Action]] = []
        for agent_id, response in agent_responses.items():
            entity = new_state.entities.get(agent_id)
            if entity and entity.status == "collapsed":
                continue
            for action in response.actions:
                if self._is_plausible(action, entity):
                    valid.append((agent_id, action))

        # Resolve conflicts (same target + opposing high-intensity actions)
        resolved = self._resolve_conflicts(valid)

        # Apply actions to state
        for agent_id, action in resolved:
            self._apply_action(new_state, agent_id, action)

        # Apply stance updates
        for agent_id, response in agent_responses.items():
            for other_name, disposition in response.stance_update.items():
                other_id = self._find_id_by_name(new_state, other_name)
                if other_id:
                    if agent_id not in new_state.relationships:
                        new_state.relationships[agent_id] = {}
                    new_state.relationships[agent_id][other_id] = disposition

        # Update domain metrics
        self._update_metrics(new_state, resolved)

        return new_state

    def _is_plausible(self, action: Action, entity: Optional[Entity]) -> bool:
        if action.type not in self.VALID_ACTION_TYPES:
            return False
        if not action.content.strip():
            return False
        if not (0.0 <= action.intensity <= 1.0):
            return False
        return True

    def _resolve_conflicts(
        self, actions: list[tuple[str, Action]]
    ) -> list[tuple[str, Action]]:
        """
        Simple conflict resolution: if two agents have opposing attack actions
        targeting each other at the same tick, only the higher-intensity one applies.
        """
        attack_map: dict[tuple[str, str], tuple[str, Action]] = {}
        non_conflict: list[tuple[str, Action]] = []

        for agent_id, action in actions:
            if action.type == "attack" and action.target:
                key = tuple(sorted([agent_id, action.target]))
                existing = attack_map.get(key)
                if existing is None or action.intensity > existing[1].intensity:
                    attack_map[tuple(sorted([agent_id, action.target]))] = (agent_id, action)  # type: ignore
            else:
                non_conflict.append((agent_id, action))

        return non_conflict + list(attack_map.values())

    def _apply_action(self, state: WorldState, agent_id: str, action: Action) -> None:
        entity = state.entities.get(agent_id)
        if entity is None:
            return

        summary = f"{entity.name} → {action.type}: {action.content}"
        event = Event(
            tick=state.tick,
            type="action",
            domain=state.domain,
            source=entity.name,
            content=summary,
        )
        state.events.append(event)

        # Update entity's public stance on statement/policy actions
        if action.type in ("statement", "policy", "negotiation"):
            entity.public_stance = action.content
        elif action.type == "attack":
            target_id = self._find_id_by_name(state, action.target or "")
            if target_id and target_id in state.entities:
                target = state.entities[target_id]
                if action.intensity > 0.8:
                    target.status = "sanctioned"

        # Track last few actions on the entity
        entity.last_actions = [summary] + entity.last_actions

    def _update_metrics(self, state: WorldState, actions: list[tuple[str, Action]]) -> None:
        hostile_count = sum(
            1 for _, a in actions if a.type in ("attack", "sanction") and a.intensity > 0.5
        )
        cooperative_count = sum(
            1 for _, a in actions if a.type in ("alliance", "trade", "negotiation")
        )
        if "tension_level" not in state.metrics:
            state.metrics["tension_level"] = 0.3
        # Asymmetric weights: hostile actions spike tension harder (+0.08) than
        # cooperative actions reduce it (-0.01). This prevents LLM cooperative
        # bias from collapsing tension to zero within a few ticks — tension now
        # requires sustained diplomatic effort over many ticks to de-escalate.
        delta = hostile_count * 0.08 - cooperative_count * 0.01
        state.metrics["tension_level"] = max(0.0, min(1.0, state.metrics["tension_level"] + delta))

    def _find_id_by_name(self, state: WorldState, name: str) -> Optional[str]:
        for eid, entity in state.entities.items():
            if entity.name.lower() == name.lower():
                return eid
        return None

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from agentsims.core.memory import Event


class Entity(BaseModel):
    """Public-facing state of an agent in the world."""
    id: str
    name: str
    type: str
    public_stance: str = ""           # most recent public statement/position
    resources: dict[str, float] = Field(default_factory=dict)
    status: str = "active"            # active | sanctioned | collapsed | ...
    last_actions: list[str] = Field(default_factory=list)  # last 3 action summaries


class WorldState(BaseModel):
    tick: int = 0
    domain: str = "general"
    entities: dict[str, Entity] = Field(default_factory=dict)  # keyed by agent id
    # {agent_id: {other_agent_id: disposition}}
    relationships: dict[str, dict[str, str]] = Field(default_factory=dict)
    events: list[Event] = Field(default_factory=list)   # events this tick
    metrics: dict[str, float] = Field(default_factory=dict)

    def get_entity(self, agent_id: str) -> Optional[Entity]:
        return self.entities.get(agent_id)

    def summary(self, exclude_agent_id: Optional[str] = None) -> str:
        """Produce a concise text snapshot for injection into agent prompts."""
        lines = [f"Domain: {self.domain}  |  Tick: {self.tick}"]

        if self.metrics:
            metric_str = "  ".join(f"{k}={v:.2f}" for k, v in self.metrics.items())
            lines.append(f"Global metrics: {metric_str}")

        lines.append("\nActive entities:")
        for entity in self.entities.values():
            if entity.id == exclude_agent_id:
                continue
            lines.append(f"  - {entity.name} ({entity.type}, {entity.status}): \"{entity.public_stance}\"")

        if self.events:
            lines.append("\nThis tick's events:")
            for e in self.events[-5:]:
                lines.append(f"  • {e.to_text()}")

        return "\n".join(lines)

    def relationship_summary(self, agent_id: str) -> str:
        """Return this agent's current relationship map as text."""
        rels = self.relationships.get(agent_id, {})
        if not rels:
            return "No known relationships."
        lines = []
        for other_id, disposition in rels.items():
            entity = self.entities.get(other_id)
            name = entity.name if entity else other_id
            lines.append(f"  {name}: {disposition}")
        return "\n".join(lines)

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Tier(str, Enum):
    FULL = "full"   # Claude Sonnet 4.6 — key actors
    LITE = "lite"   # Claude Haiku 4.5  — secondary actors
    RULE = "rule"   # Deterministic      — background agents


class RoleCard(BaseModel):
    name: str
    type: str  # country | institution | market | individual
    goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    # {agent_name: disposition}  e.g. {"China": "rival", "EU": "ally"}
    relationships: dict[str, str] = Field(default_factory=dict)
    persona: str = ""
    tier: Tier = Tier.FULL


class Action(BaseModel):
    type: str  # statement | policy | trade | alliance | sanction | attack | negotiation | other
    target: Optional[str] = None  # agent name or None for broadcast
    content: str
    intensity: float = Field(default=0.5, ge=0.0, le=1.0)


class AgentResponse(BaseModel):
    reasoning: str = ""
    actions: list[Action] = Field(default_factory=list)
    # updates this agent's view of its relationships
    stance_update: dict[str, str] = Field(default_factory=dict)


class AgentContext(BaseModel):
    """Everything an agent sees when it's time to act."""
    tick: int
    agent_name: str
    world_summary: str
    recent_global_events: list[str] = Field(default_factory=list)
    short_term_memory: list[str] = Field(default_factory=list)
    long_term_beliefs: list[str] = Field(default_factory=list)


class Agent(BaseModel):
    id: str
    role: RoleCard

    model_config = {"arbitrary_types_allowed": True}

    @property
    def name(self) -> str:
        return self.role.name

    @property
    def tier(self) -> Tier:
        return self.role.tier

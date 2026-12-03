from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class Event(BaseModel):
    tick: int
    type: str        # news | action | world | perturbation
    domain: str      # geopolitics | economics | military | health | other
    source: str      # agent name or "system" / "crawler"
    content: str
    timestamp: datetime = Field(default_factory=utc_now)

    def to_text(self) -> str:
        return f"[tick {self.tick}] ({self.source}) {self.content}"


class Belief(BaseModel):
    """LLM-compressed summary of a past memory window."""
    period_start: int
    period_end: int
    summary: str
    stance_changes: dict[str, str] = Field(default_factory=dict)
    key_events: list[str] = Field(default_factory=list)

    def to_text(self) -> str:
        lines = [f"Ticks {self.period_start}–{self.period_end}: {self.summary}"]
        if self.key_events:
            lines.append("  Key events: " + "; ".join(self.key_events))
        return "\n".join(lines)


class MemoryStore(BaseModel):
    """Per-agent memory: short-term sliding window + LLM-compressed long-term beliefs."""
    short_term: list[Event] = Field(default_factory=list)
    long_term: list[Belief] = Field(default_factory=list)
    short_term_window: int = 20
    summarize_every: int = 50

    def add_event(self, event: Event) -> None:
        self.short_term.append(event)
        if len(self.short_term) > self.short_term_window:
            self.short_term.pop(0)

    def short_term_texts(self) -> list[str]:
        return [e.to_text() for e in self.short_term]

    def long_term_texts(self) -> list[str]:
        return [b.to_text() for b in self.long_term[-5:]]  # last 5 beliefs in prompt

    def should_summarize(self, tick: int) -> bool:
        return tick > 0 and tick % self.summarize_every == 0

    def apply_belief(self, belief: Belief) -> None:
        self.long_term.append(belief)
        # clear events that have been summarized
        self.short_term = [e for e in self.short_term if e.tick > belief.period_end]


class GlobalEventLog(BaseModel):
    """Shared timeline of world-level events, queryable by all agents."""
    events: list[Event] = Field(default_factory=list)

    def add(self, event: Event) -> None:
        self.events.append(event)

    def query(
        self,
        since_tick: int = 0,
        domain: Optional[str] = None,
        keywords: Optional[list[str]] = None,
        top_k: int = 10,
    ) -> list[Event]:
        results = [e for e in self.events if e.tick >= since_tick]
        if domain:
            results = [e for e in results if e.domain == domain]
        if keywords:
            kw_lower = [k.lower() for k in keywords]
            results = [
                e for e in results
                if any(k in e.content.lower() for k in kw_lower)
            ]
        return results[-top_k:]

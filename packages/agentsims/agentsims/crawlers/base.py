from __future__ import annotations

from abc import ABC, abstractmethod

from agentsims.core.memory import Event


class BaseCrawler(ABC):
    """Pluggable data source. Implement this to feed real-world events into the simulation."""

    @abstractmethod
    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        """Return new events relevant to `domain` since `since_tick`."""
        ...

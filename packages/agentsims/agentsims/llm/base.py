from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod


class BaseLLM(ABC):
    """Pluggable LLM backend."""

    @abstractmethod
    async def complete(self, system: str, user: str, model: str) -> str:
        """Return the raw text completion."""
        ...

    async def complete_json(self, system: str, user: str, model: str) -> str:
        """Complete and return content expected to be JSON.
        Subclasses can override to use native JSON mode if available.
        """
        return await self.complete(system, user, model)

    def complete_json_sync(self, system: str, user: str, model: str) -> tuple[str, int, int]:
        """Bridge async backends to the simulation's worker threads.

        Override this method to return actual input/output token counts. The
        default adapter reports zero because the async interface returns text only.
        It is called from worker threads without a running event loop.
        """
        return asyncio.run(self.complete_json(system, user, model)), 0, 0

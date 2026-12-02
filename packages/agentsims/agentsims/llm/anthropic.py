from __future__ import annotations

import anthropic

from agentsims.llm.base import BaseLLM

# Model aliases
MODELS = {
    "claude-sonnet-4-6": "claude-sonnet-4-6",
    "claude-haiku-4-5": "claude-haiku-4-5-20251001",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4-5-20251001",
}

DEFAULT_MAX_TOKENS = 1024

# Pricing per 1M tokens (input, output)
TOKEN_PRICING: dict[str, tuple[float, float]] = {
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
}


def compute_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    resolved = MODELS.get(model, model)
    input_price, output_price = TOKEN_PRICING.get(resolved, (3.00, 15.00))
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


class AnthropicLLM(BaseLLM):
    def __init__(self, api_key: str | None = None) -> None:
        # Async client for asyncio usage
        self._async_client = anthropic.AsyncAnthropic(api_key=api_key)
        # Sync client for ThreadPoolExecutor usage
        self._sync_client = anthropic.Anthropic(api_key=api_key)

        # Cumulative token counters
        self.total_input_tokens: int = 0
        self.total_output_tokens: int = 0

    # ------------------------------------------------------------------
    # Sync interface (used by ThreadPoolExecutor in harness)
    # ------------------------------------------------------------------

    def complete_sync(self, system: str, user: str, model: str) -> tuple[str, int, int]:
        """Returns (text, input_tokens, output_tokens)."""
        resolved = MODELS.get(model, model)
        message = self._sync_client.messages.create(
            model=resolved,
            max_tokens=DEFAULT_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = message.content[0].text  # type: ignore[index]
        inp = message.usage.input_tokens
        out = message.usage.output_tokens
        self.total_input_tokens += inp
        self.total_output_tokens += out
        return text, inp, out

    def complete_json_sync(self, system: str, user: str, model: str) -> tuple[str, int, int]:
        json_system = (
            system
            + "\n\nIMPORTANT: Respond with valid JSON only. No markdown, no prose outside the JSON object."
        )
        return self.complete_sync(json_system, user, model)

    # ------------------------------------------------------------------
    # Async interface (kept for backward compatibility)
    # ------------------------------------------------------------------

    async def complete(self, system: str, user: str, model: str) -> str:
        resolved = MODELS.get(model, model)
        message = await self._async_client.messages.create(
            model=resolved,
            max_tokens=DEFAULT_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = message.content[0].text  # type: ignore[index]
        self.total_input_tokens += message.usage.input_tokens
        self.total_output_tokens += message.usage.output_tokens
        return text

    async def complete_json(self, system: str, user: str, model: str) -> str:
        json_system = (
            system
            + "\n\nIMPORTANT: Respond with valid JSON only. No markdown, no prose outside the JSON object."
        )
        return await self.complete(json_system, user, model)

    # ------------------------------------------------------------------
    # Cost helpers
    # ------------------------------------------------------------------

    def total_cost(self) -> float:
        """Running cost across all calls made by this LLM instance."""
        # Approximation: use Sonnet pricing for total (mixed tier handled in harness)
        return (
            self.total_input_tokens * 3.00 + self.total_output_tokens * 15.00
        ) / 1_000_000

    def reset_counters(self) -> None:
        self.total_input_tokens = 0
        self.total_output_tokens = 0

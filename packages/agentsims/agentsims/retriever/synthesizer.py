"""
ResultSynthesizer — LLM-based compression of raw web results into simulation events.

Raw web search snippets are noisy, verbose, and not formatted for agent prompts.
The synthesizer compresses them into 1–2 Event objects that are concise,
factual, and directly relevant to the agent's current situation.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

from agentsims.core.memory import Event
from agentsims.llm.base import BaseLLM
from agentsims.retriever.fetcher import FetchResult


SYNTHESIS_PROMPT = """\
You are synthesizing web search results into simulation events for a multi-agent simulation.

AGENT: "{agent_name}" (a {agent_type} in a {domain} simulation at tick {tick})
WHY RETRIEVAL WAS TRIGGERED: {rationale}

SEARCH QUERIES USED:
{queries}

RAW SEARCH RESULTS:
{raw_results}

Your task: synthesize the most relevant facts from the search results into 1–2 simulation events.

Each event must be:
- Specific and factual — grounded in the search results, not invented
- Concise — under 80 words
- Directly relevant to the agent's situation and the reason retrieval was triggered
- Written as a third-person news-style statement (e.g. "US Treasury announces new export controls on advanced chips")

If the search results contain nothing relevant, return an empty events list.

Respond with JSON only:
{{
  "events": [
    {{
      "content": "<event description under 80 words>",
      "source": "<source name from results, or 'Web Search'>"
    }}
  ]
}}
"""


class ResultSynthesizer:
    """
    Calls an LLM (Haiku by default) to synthesize FetchResults into Event objects
    suitable for injection into agent memory.
    """

    MODEL = "claude-haiku-4-5"

    def __init__(self, llm: BaseLLM, model: str | None = None) -> None:
        self._llm = llm
        self._model = model or self.MODEL

    async def synthesize(
        self,
        agent_name: str,
        agent_type: str,
        domain: str,
        tick: int,
        queries: list[str],
        rationale: str,
        results: list[FetchResult],
    ) -> list[Event]:
        """
        Return a list of Event objects to inject into agent memory.
        Returns [] if synthesis fails or results are empty.
        """
        if not results:
            return []

        raw_text = "\n\n".join(
            f"Result {i + 1}: {r.to_text()}" for i, r in enumerate(results[:6])
        )

        prompt = SYNTHESIS_PROMPT.format(
            agent_name=agent_name,
            agent_type=agent_type,
            domain=domain,
            tick=tick,
            rationale=rationale or "agent needs grounding information",
            queries="\n".join(f"- {q}" for q in queries),
            raw_results=raw_text,
        )

        try:
            raw = await self._llm.complete_json(
                system="You are a simulation event synthesizer. Respond with JSON only.",
                user=prompt,
                model=self._model,
            )
            data = self._parse(raw)
            events = []
            for item in data.get("events", [])[:2]:  # cap at 2 injected events
                content = item.get("content", "").strip()
                source = item.get("source", "Web Search").strip()
                if content:
                    events.append(Event(
                        tick=tick,
                        type="retrieval",
                        domain=domain,
                        source=f"retriever:{source}",
                        content=content,
                        timestamp=datetime.utcnow(),
                    ))
            return events
        except Exception:
            return []

    @staticmethod
    def _parse(raw: str) -> dict:
        text = raw.strip()
        text = re.sub(r"^\s*```\w*\s*\n?", "", text)
        text = re.sub(r"\n?\s*```\s*$", "", text).strip()
        try:
            return json.loads(text)
        except Exception:
            pass
        start = text.find("{")
        if start != -1:
            depth, in_str, esc = 0, False, False
            for i, ch in enumerate(text[start:], start):
                if esc:
                    esc = False
                    continue
                if ch == "\\" and in_str:
                    esc = True
                    continue
                if ch == '"':
                    in_str = not in_str
                if not in_str:
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            try:
                                return json.loads(text[start:i + 1])
                            except Exception:
                                break
        return {}

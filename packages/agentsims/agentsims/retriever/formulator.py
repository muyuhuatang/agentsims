"""
QueryFormulator — LLM-based search query generation.

Given a retrieval trigger (loop or info gap) and the agent's current context,
asks an LLM (Haiku by default) to generate 1–3 targeted search queries that
would give the agent the information it needs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from agentsims.core.agent import AgentResponse
from agentsims.core.world import WorldState
from agentsims.llm.base import BaseLLM


QUERY_FORMULATION_PROMPT = """\
You are an information retrieval assistant helping a multi-agent simulation stay grounded in reality.

An agent named "{agent_name}" (a {agent_type} in a {domain} simulation) is having a problem:

TRIGGER TYPE: {trigger_type}
TRIGGER DETAIL: {trigger_detail}

AGENT'S LATEST REASONING:
{reasoning}

CURRENT WORLD STATE SUMMARY:
{world_summary}

AGENT'S GOALS:
{goals}

Your task: generate 1–3 specific, factual web search queries that would give this agent \
the information it needs to either (a) break out of its behavioral loop with new facts, \
or (b) fill the knowledge gap it just revealed.

Rules:
- Queries must be concrete and searchable (not vague like "what is happening in the world")
- Queries should be grounded in the agent's specific situation and goals
- Prefer queries about recent events, current data, or factual background

Respond with JSON only:
{{
  "queries": ["<query 1>", "<query 2>"],
  "rationale": "<one sentence: what information gap these queries address>"
}}
"""


@dataclass
class FormulatedQueries:
    queries: list[str]
    rationale: str


class QueryFormulator:
    """
    Calls an LLM (Haiku by default) to generate targeted search queries
    from a retrieval trigger and agent context.
    """

    MODEL = "claude-haiku-4-5"

    def __init__(self, llm: BaseLLM, model: str | None = None) -> None:
        self._llm = llm
        self._model = model or self.MODEL

    async def formulate(
        self,
        agent_name: str,
        agent_type: str,
        goals: list[str],
        trigger_type: str,
        trigger_detail: str,
        latest_reasoning: str,
        world_state: WorldState,
    ) -> FormulatedQueries:
        """Return FormulatedQueries. Falls back to an empty list if LLM fails."""
        prompt = QUERY_FORMULATION_PROMPT.format(
            agent_name=agent_name,
            agent_type=agent_type,
            domain=world_state.domain,
            trigger_type=trigger_type,
            trigger_detail=trigger_detail,
            reasoning=latest_reasoning[:500],
            world_summary=world_state.summary()[:600],
            goals="\n".join(f"- {g}" for g in goals) or "- Not specified",
        )

        try:
            raw = await self._llm.complete_json(
                system="You are a retrieval query formulator. Respond with JSON only.",
                user=prompt,
                model=self._model,
            )
            data = self._parse(raw)
            queries = [q.strip() for q in data.get("queries", []) if q.strip()][:3]
            rationale = data.get("rationale", "")
            return FormulatedQueries(queries=queries, rationale=rationale)
        except Exception:
            return FormulatedQueries(queries=[], rationale="")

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

"""
RetrieverEngine — the main entry point for adaptive retrieval.

Wires together LoopDetector, InfoGapDetector, QueryFormulator, WebFetcher,
and ResultSynthesizer into a single callable that the harness invokes
after each tick's agent responses are collected.

Usage (in Simulation):
    sim = Simulation(scenario, retriever=RetrieverEngine())
    # or with a specific fetcher:
    sim = Simulation(scenario, retriever=RetrieverEngine(fetcher=TavilyFetcher(api_key="...")))

The engine:
  1. Checks each agent for loop / info-gap triggers
  2. If triggered, formulates targeted search queries via LLM
  3. Fetches results from the web
  4. Synthesizes results into Event objects
  5. Injects events into the agent's MemoryStore + GlobalEventLog
  6. Returns a RetrievalRecord for Skynet DB persistence
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from agentsims.core.agent import Agent, AgentResponse, Tier
from agentsims.core.memory import Event, GlobalEventLog, MemoryStore
from agentsims.core.world import WorldState
from agentsims.llm.base import BaseLLM
from agentsims.llm.anthropic import AnthropicLLM
from agentsims.retriever.detector import InfoGapDetector, InfoGapSignal, LoopDetector, LoopSignal
from agentsims.retriever.fetcher import BaseWebFetcher, DuckDuckGoFetcher
from agentsims.retriever.formulator import QueryFormulator
from agentsims.retriever.synthesizer import ResultSynthesizer


# ---------------------------------------------------------------------------
# Result type — returned to the harness for DB persistence
# ---------------------------------------------------------------------------

@dataclass
class RetrievalRecord:
    """Everything that happened during one retrieval trigger."""
    run_id: str
    tick: int
    agent_id: str
    agent_name: str
    trigger_type: str           # "behavioral_loop" | "information_gap"
    trigger_detail: str         # human-readable summary of what triggered
    queries: list[str]
    rationale: str
    injected_events: list[Event] = field(default_factory=list)


# ---------------------------------------------------------------------------
# RetrieverEngine
# ---------------------------------------------------------------------------

class RetrieverEngine:
    """
    Adaptive retrieval engine for AgentSims.

    Detects when an agent is looping or lacks information, automatically
    retrieves relevant context, and injects it into agent memory before
    the next tick.

    Parameters
    ----------
    fetcher : BaseWebFetcher, optional
        Web search backend. Defaults to DuckDuckGoFetcher (free, no key needed).
        Use TavilyFetcher for higher-quality results in production.
    llm : BaseLLM, optional
        LLM backend for query formulation and synthesis. Defaults to AnthropicLLM.
        Uses claude-haiku-4-5 (cheapest tier) for all retrieval calls.
    loop_window : int
        Number of consecutive ticks to look back for loop detection. Default 3.
    loop_threshold : float
        Jaccard similarity threshold for content-repetition detection. Default 0.70.
    max_results_per_query : int
        Maximum web results fetched per search query. Default 3.
    cooldown_ticks : int
        Minimum ticks between retrieval triggers for the same agent. Default 2.
        Prevents retrieval from firing every tick on a persistent loop.
    enabled : bool
        Global on/off switch. Default True.
    verbose : bool
        Print retrieval events to console. Default True.
    """

    def __init__(
        self,
        fetcher: BaseWebFetcher | None = None,
        llm: BaseLLM | None = None,
        loop_window: int = 3,
        loop_threshold: float = 0.70,
        max_results_per_query: int = 3,
        cooldown_ticks: int = 2,
        enabled: bool = True,
        verbose: bool = True,
    ) -> None:
        self._fetcher = fetcher or DuckDuckGoFetcher()
        self._llm = llm or AnthropicLLM()
        self._loop_detector = LoopDetector(window=loop_window, similarity_threshold=loop_threshold)
        self._gap_detector = InfoGapDetector()
        self._formulator = QueryFormulator(llm=self._llm)
        self._synthesizer = ResultSynthesizer(llm=self._llm)
        self._max_results = max_results_per_query
        self._cooldown = cooldown_ticks
        self._enabled = enabled
        self._verbose = verbose

        # Cooldown tracking: agent_id → last tick retrieval fired
        self._last_retrieval: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Main entry point (called by harness after _run_agents())
    # ------------------------------------------------------------------

    async def process_tick(
        self,
        run_id: str,
        tick: int,
        agents: list[Agent],
        responses: dict[str, AgentResponse],        # agent_id → current response
        response_history: dict[str, list[AgentResponse]],  # agent_id → past responses
        state: WorldState,
        memories: dict[str, MemoryStore],
        event_log: GlobalEventLog,
    ) -> list[RetrievalRecord]:
        """
        Check all agents for retrieval triggers and run retrieval concurrently.
        Returns a list of RetrievalRecord (one per triggered agent) for DB persistence.
        """
        if not self._enabled:
            return []

        tasks = []
        for agent in agents:
            if agent.tier == Tier.RULE:
                continue  # rule-based agents never need retrieval
            response = responses.get(agent.id)
            if response is None:
                continue
            # Enforce cooldown
            last = self._last_retrieval.get(agent.id, -999)
            if tick - last <= self._cooldown:
                continue
            history = response_history.get(agent.id, [])
            tasks.append(self._maybe_retrieve_one(
                run_id=run_id,
                tick=tick,
                agent=agent,
                response=response,
                history=history,
                state=state,
                memory=memories[agent.id],
                event_log=event_log,
            ))

        if not tasks:
            return []

        results = await asyncio.gather(*tasks, return_exceptions=True)
        records = [r for r in results if isinstance(r, RetrievalRecord)]

        # Update cooldown for agents that fired
        for record in records:
            self._last_retrieval[record.agent_id] = tick

        return records

    # ------------------------------------------------------------------
    # Per-agent retrieval
    # ------------------------------------------------------------------

    async def _maybe_retrieve_one(
        self,
        run_id: str,
        tick: int,
        agent: Agent,
        response: AgentResponse,
        history: list[AgentResponse],
        state: WorldState,
        memory: MemoryStore,
        event_log: GlobalEventLog,
    ) -> RetrievalRecord | None:
        # 1. Detect trigger — info gap takes priority over loop
        trigger_type: str | None = None
        trigger_detail: str = ""

        gap = self._gap_detector.check(agent.id, response.reasoning)
        if gap:
            trigger_type = "information_gap"
            trigger_detail = (
                f"reasoning contains: {', '.join(gap.matched_phrases[:3])}"
            )

        if trigger_type is None:
            loop = self._loop_detector.check(agent.id, history + [response])
            if loop:
                trigger_type = "behavioral_loop"
                trigger_detail = loop.reason

        if trigger_type is None:
            return None  # no trigger — skip

        if self._verbose:
            from rich.console import Console
            Console().print(
                f"  [yellow][retriever][/yellow] {agent.name} | "
                f"{trigger_type} — {trigger_detail[:80]}"
            )

        # 2. Formulate queries
        formulated = await self._formulator.formulate(
            agent_name=agent.role.name,
            agent_type=agent.role.type,
            goals=agent.role.goals,
            trigger_type=trigger_type,
            trigger_detail=trigger_detail,
            latest_reasoning=response.reasoning,
            world_state=state,
        )

        if not formulated.queries:
            return None

        # 3. Fetch results
        fetch_results = await self._fetcher.search_many(
            formulated.queries, top_k=self._max_results
        )

        # 4. Synthesize into events
        events = await self._synthesizer.synthesize(
            agent_name=agent.role.name,
            agent_type=agent.role.type,
            domain=state.domain,
            tick=tick,
            queries=formulated.queries,
            rationale=formulated.rationale,
            results=fetch_results,
        )

        # 5. Inject into agent memory + global event log (visible at tick+1)
        for event in events:
            memory.add_event(event)
            event_log.add(event)

        if self._verbose and events:
            from rich.console import Console
            c = Console()
            for ev in events:
                c.print(f"    [dim]↳ injected:[/dim] {ev.content[:80]}")

        return RetrievalRecord(
            run_id=run_id,
            tick=tick,
            agent_id=agent.id,
            agent_name=agent.role.name,
            trigger_type=trigger_type,
            trigger_detail=trigger_detail,
            queries=formulated.queries,
            rationale=formulated.rationale,
            injected_events=events,
        )

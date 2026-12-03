from __future__ import annotations

import asyncio
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Optional

from pydantic import BaseModel, Field
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from agentsims.core.agent import Agent, AgentContext, AgentResponse, RoleCard, Tier, Action
from agentsims.core.memory import Belief, Event, GlobalEventLog, MemoryStore
from agentsims.core.updater import BaseWorldUpdater, DefaultWorldUpdater
from agentsims.core.world import Entity, WorldState
from agentsims.crawlers.base import BaseCrawler
from agentsims.crawlers.mock import MockCrawler
from agentsims.llm.base import BaseLLM
from agentsims.llm.anthropic import AnthropicLLM
from agentsims.monitor.logger import SimLogger
from agentsims.db.database import SimDatabase

# Optional retrieval engine — imported lazily to avoid hard dependency
try:
    from agentsims.retriever.engine import RetrieverEngine
except ImportError:  # pragma: no cover
    RetrieverEngine = None  # type: ignore[assignment,misc]

console = Console()

TIER_MODELS = {
    Tier.FULL: "claude-sonnet-4-6",
    Tier.LITE: "claude-haiku-4-5",
}

# --- Prompt templates ---

SYSTEM_PROMPT_TEMPLATE = """\
You are {name}, a {type} in a multi-agent simulation of {domain}.

## Your Goals
{goals}

## Your Constraints (never violate these)
{constraints}

## Your Persona
{persona}

## Current Relationships
{relationships}

## Decision Priority
Pursue your Goals above all else. Cooperate only when it directly and concretely \
advances your interests — not merely to reduce tension. Monitor the global metrics \
in the world state and react to them: if tension is rising, decide whether to \
escalate or de-escalate based on your strategic position. If tension is low and \
your goals are unmet, consider applying pressure.

---
Respond with a JSON object matching this exact schema — no prose, no markdown:
{{
  "reasoning": "<your private chain-of-thought>",
  "actions": [
    {{
      "type": "<statement|policy|trade|alliance|sanction|attack|negotiation|withdrawal|other>",
      "target": "<target agent name or null>",
      "content": "<description of the action>",
      "intensity": <0.0 to 1.0>
    }}
  ],
  "stance_update": {{
    "<agent_name>": "<new disposition e.g. ally, rival, neutral>"
  }}
}}
"""

USER_PROMPT_TEMPLATE = """\
=== WORLD STATE (Tick {tick}) ===
{world_summary}

=== RECENT GLOBAL EVENTS ===
{recent_events}

=== YOUR RECENT MEMORY ===
{short_term_memory}

=== YOUR LONG-TERM BELIEFS ===
{long_term_beliefs}

What do you do this tick? Respond with valid JSON.
"""

SUMMARIZE_PROMPT = """\
Summarize the following simulation events from ticks {start}–{end} from the perspective of agent "{agent_name}".
Return a JSON object:
{{
  "summary": "<2-3 sentence summary>",
  "stance_changes": {{"<agent_name>": "<new stance>"}},
  "key_events": ["<event1>", "<event2>"]
}}

Events:
{events}
"""


class Scenario(BaseModel):
    name: str
    domain: str = "general"
    agents: list[RoleCard] = Field(default_factory=list)
    ticks: int = 20
    initial_metrics: dict[str, float] = Field(default_factory=dict)


class SimulationResults(BaseModel):
    scenario: Scenario
    logger: SimLogger
    run_id: str = ""
    db: Optional[Any] = None          # SimDatabase
    token_log: dict = Field(default_factory=dict)  # tick → {agent_id → usage}

    model_config = {"arbitrary_types_allowed": True}

    def report(self) -> None:
        self.logger.report()
        if self.run_id:
            from rich.console import Console
            from rich.markup import escape
            location = getattr(self.db, "path", None)
            where = escape(str(location)) if location is not None else "the simulation database"
            Console().print(f"\n  [dim]Run ID: {self.run_id}  (persisted to {where})[/dim]")

    def replay(self, start: int = 0, end: Optional[int] = None) -> None:
        self.logger.replay(start=start, end=end)

    def export(self, path: str, fmt: str = "json") -> None:
        self.logger.export(path, fmt=fmt)

    def token_summary(self) -> dict[str, Any]:
        """Aggregate token usage and cost across all ticks and agents."""
        totals: dict[str, Any] = {}
        grand_input = grand_output = grand_cost = 0.0
        for tick, agents in self.token_log.items():
            for agent_id, usage in agents.items():
                name = usage["name"]
                tier = usage["tier"]
                key = f"{name} ({tier})"
                if key not in totals:
                    totals[key] = {"input": 0, "output": 0, "cost": 0.0}
                totals[key]["input"]  += usage["input"]
                totals[key]["output"] += usage["output"]
                totals[key]["cost"]   += usage["cost"]
                grand_input  += usage["input"]
                grand_output += usage["output"]
                grand_cost   += usage["cost"]
        return {
            "per_agent": totals,
            "total_input_tokens":  int(grand_input),
            "total_output_tokens": int(grand_output),
            "total_cost_usd":      round(grand_cost, 6),
        }

    def print_token_summary(self) -> None:
        from rich.console import Console
        from rich.table import Table
        from rich import box
        summary = self.token_summary()
        c = Console()
        c.rule("[bold yellow]Token Usage & Cost[/bold yellow]")
        t = Table(box=box.SIMPLE, header_style="bold magenta")
        t.add_column("Agent (tier)", style="cyan")
        t.add_column("Input tokens", justify="right")
        t.add_column("Output tokens", justify="right")
        t.add_column("Cost (USD)", justify="right")
        for agent, data in summary["per_agent"].items():
            t.add_row(agent, f"{data['input']:,}", f"{data['output']:,}", f"${data['cost']:.5f}")
        t.add_section()
        t.add_row(
            "[bold]TOTAL[/bold]",
            f"[bold]{summary['total_input_tokens']:,}[/bold]",
            f"[bold]{summary['total_output_tokens']:,}[/bold]",
            f"[bold green]${summary['total_cost_usd']:.5f}[/bold green]",
        )
        c.print(t)

    def db_replay(self) -> list:
        if self.db and self.run_id:
            return self.db.replay(self.run_id)
        return []

    def db_summary(self) -> dict:
        if self.db and self.run_id:
            return self.db.get_run_summary(self.run_id)
        return {}


class Simulation:
    def __init__(
        self,
        scenario: Scenario,
        llm: str | BaseLLM = "claude-sonnet-4-6",
        crawler: Optional[BaseCrawler] = None,
        updater: Optional[BaseWorldUpdater] = None,
        retriever: Optional["RetrieverEngine"] = None,  # type: ignore[name-defined]
        db: Optional[SimDatabase] = None,
        db_path: str = "agentsims.db",
        verbose: bool = True,
    ) -> None:
        self.scenario = scenario
        self.verbose = verbose

        # LLM backend
        if isinstance(llm, str):
            self._llm_name = llm
            self._llm = AnthropicLLM()
        else:
            self._llm_name = "custom"
            self._llm = llm

        self._crawler = crawler or MockCrawler(domain=scenario.domain)
        self._updater = updater or DefaultWorldUpdater()
        self._retriever = retriever  # None → retrieval disabled
        self._db = db or SimDatabase(path=db_path)

        # Build agents and memories
        self._agents: list[Agent] = []
        self._memories: dict[str, MemoryStore] = {}
        for role in scenario.agents:
            agent_id = str(uuid.uuid4())
            self._agents.append(Agent(id=agent_id, role=role))
            self._memories[agent_id] = MemoryStore()

        self._run_id = str(uuid.uuid4())
        self._n_workers = len(self._agents)  # ThreadPool size = number of agents
        self._event_log = GlobalEventLog()
        self._logger = SimLogger()
        self._token_log: dict[int, dict[str, Any]] = {}  # tick → {agent_id → usage}
        # Response history for loop detection (agent_id → last 3 responses, oldest first)
        self._response_history: dict[str, list[AgentResponse]] = {
            a.id: [] for a in self._agents
        }

    def run(self) -> SimulationResults:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # No running loop — standard Python script path
            return asyncio.run(self.run_async())
        # A synchronous call from a notebook needs its own loop. Avoid globally
        # patching asyncio, which can break later API/asyncio calls on Python 3.14.
        # Async callers can use `await sim.run_async()` directly.
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(self.run_async())).result()

    async def run_async(self) -> SimulationResults:
        """Run on the caller's event loop without patching asyncio."""
        return await self._run_async()

    async def _run_async(self) -> SimulationResults:
        state = self._build_initial_state()

        # Register run in DB
        self._db.start_run(
            run_id=self._run_id,
            name=self.scenario.name,
            domain=self.scenario.domain,
            ticks_total=self.scenario.ticks,
            agent_configs=[a.role.model_dump() for a in self._agents],
            initial_metrics=self.scenario.initial_metrics,
        )

        if self.verbose:
            console.rule(f"[bold cyan]AgentSims — {self.scenario.name}[/bold cyan]")
            console.print(
                f"  Run ID: [dim]{self._run_id}[/dim]\n"
                f"  Agents: {len(self._agents)}  |  Ticks: {self.scenario.ticks}  |  Domain: {self.scenario.domain}\n"
            )

        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                console=console,
                disable=not self.verbose,
            ) as progress:
                task = progress.add_task("Simulating…", total=self.scenario.ticks)

                for tick in range(1, self.scenario.ticks + 1):
                    state = await self._step(state, tick)
                    progress.update(task, advance=1, description=f"Tick {tick}/{self.scenario.ticks}")

            self._db.complete_run(self._run_id, state.metrics)
        except Exception as exc:
            self._db.fail_run(self._run_id, str(exc))
            raise

        if self.verbose:
            console.print()

        return SimulationResults(
            scenario=self.scenario,
            logger=self._logger,
            run_id=self._run_id,
            db=self._db,
            token_log=self._token_log,
        )

    async def _step(self, state: WorldState, tick: int) -> WorldState:
        # 1. Crawler injects new events
        new_events = await self._crawler.fetch(state.domain, tick)
        for event in new_events:
            self._event_log.add(event)
            # also add to each agent's memory
            for agent in self._agents:
                self._memories[agent.id].add_event(event)

        # 2. Run all agents in parallel via ThreadPoolExecutor(max_workers=n_agents)
        responses, token_usage = await self._run_agents(state, tick)

        # 2b. Adaptive retrieval — detects loops / info gaps, fetches + injects
        #     context into agent memory for the NEXT tick. Runs after agents so
        #     we can inspect their responses; writes to memory BEFORE world update
        #     so injected events appear in short_term at tick+1.
        if self._retriever is not None:
            retrieval_records = await self._retriever.process_tick(
                run_id=self._run_id,
                tick=tick,
                agents=self._agents,
                responses=responses,
                response_history=self._response_history,
                state=state,
                memories=self._memories,
                event_log=self._event_log,
            )
            for record in retrieval_records:
                self._db.write_retrieval_record(record)

        # Update response history (keep last 3 per agent, oldest first)
        for agent in self._agents:
            if agent.id in responses:
                hist = self._response_history[agent.id]
                hist.append(responses[agent.id])
                if len(hist) > 3:
                    hist.pop(0)

        # 3. Update world state
        new_state = self._updater.update(state, responses)

        # Add crawler events to the new state's event list for visibility
        for event in new_events:
            new_state.events.insert(0, event)

        # 4. Update agent memories with what happened this tick
        for agent_id, response in responses.items():
            mem = self._memories[agent_id]
            for action in response.actions:
                entity = state.entities.get(agent_id)
                name = entity.name if entity else agent_id
                mem.add_event(Event(
                    tick=tick,
                    type="action",
                    domain=state.domain,
                    source=name,
                    content=f"{action.type}: {action.content}",
                ))

        # 5. Summarize old memories if needed
        for agent in self._agents:
            if agent.tier != Tier.RULE and self._memories[agent.id].should_summarize(tick):
                await self._summarize_memory(agent, tick)

        # 6. In-memory log
        self._logger.record(tick, new_state, responses)

        # 7. Persist to DB (real-time, per tick)
        self._db.write_tick(
            run_id=self._run_id,
            tick=tick,
            world_state=new_state,
            agent_responses=responses,
            agent_names={a.id: a.name for a in self._agents},
            agent_tiers={a.id: a.tier.value for a in self._agents},
            token_usage=token_usage,
        )

        return new_state

    async def _run_agents(
        self, state: WorldState, tick: int
    ) -> tuple[dict[str, AgentResponse], dict[str, int]]:
        """Run all agents in parallel via ThreadPoolExecutor(max_workers=n_agents).
        Returns (responses, token_usage) where token_usage maps agent_id → tokens used."""
        loop = asyncio.get_event_loop()

        def _run_one(agent: Agent) -> tuple[str, AgentResponse, int, int]:
            return self._run_single_agent_sync(agent, state, tick)

        with ThreadPoolExecutor(max_workers=self._n_workers) as executor:
            futures = [loop.run_in_executor(executor, _run_one, agent) for agent in self._agents]
            results = await asyncio.gather(*futures, return_exceptions=True)

        responses: dict[str, AgentResponse] = {}
        token_usage: dict[str, int] = {}

        for agent, result in zip(self._agents, results):
            if isinstance(result, Exception):
                if self.verbose:
                    console.print(f"[red]Agent {agent.name} error at tick {tick}: {result}[/red]")
                responses[agent.id] = AgentResponse()
                token_usage[agent.id] = 0
            else:
                _agent_id, response, inp, out = result
                responses[agent.id] = response
                token_usage[agent.id] = inp + out
                # accumulate per-tick totals
                self._token_log.setdefault(tick, {})
                self._token_log[tick][agent.id] = {
                    "name": agent.name,
                    "tier": agent.tier.value,
                    "input": inp,
                    "output": out,
                    "cost": self._agent_cost(agent.tier, inp, out),
                }

        return responses, token_usage

    def _run_single_agent_sync(
        self, agent: Agent, state: WorldState, tick: int
    ) -> tuple[str, AgentResponse, int, int]:
        """Sync version — runs inside a thread. Returns (agent_id, response, input_tokens, output_tokens)."""
        if agent.tier == Tier.RULE:
            return agent.id, self._run_rule_agent(agent, state, tick), 0, 0

        context = self._build_context(agent, state, tick)
        system = self._build_system_prompt(agent, state)
        user = self._build_user_prompt(context)
        model = TIER_MODELS.get(agent.tier, self._llm_name)

        raw, inp, out = self._llm.complete_json_sync(system=system, user=user, model=model)
        return agent.id, self._parse_response(raw), inp, out

    @staticmethod
    def _agent_cost(tier: Tier, input_tokens: int, output_tokens: int) -> float:
        from agentsims.llm.anthropic import TOKEN_PRICING, MODELS
        model = TIER_MODELS.get(tier, "claude-sonnet-4-6")
        resolved = MODELS.get(model, model)
        in_price, out_price = TOKEN_PRICING.get(resolved, (3.00, 15.00))
        return (input_tokens * in_price + output_tokens * out_price) / 1_000_000

    def _run_rule_agent(self, agent: Agent, state: WorldState, tick: int) -> AgentResponse:
        """Deterministic behavior for RULE-tier agents: one neutral statement per tick."""
        return AgentResponse(
            reasoning="Rule-based agent: maintain neutrality.",
            actions=[
                Action(
                    type="statement",
                    target=None,
                    content=f"{agent.name} maintains its standard position at tick {tick}.",
                    intensity=0.1,
                )
            ],
        )

    def _build_system_prompt(self, agent: Agent, state: WorldState) -> str:
        role = agent.role
        goals = "\n".join(f"- {g}" for g in role.goals) or "- No specific goals defined."
        constraints = "\n".join(f"- {c}" for c in role.constraints) or "- No constraints defined."

        rel_lines = []
        for other_name, disposition in role.relationships.items():
            rel_lines.append(f"  {other_name}: {disposition}")
        # Also include current dynamic relationships from state
        for other_id, disp in state.relationships.get(agent.id, {}).items():
            entity = state.entities.get(other_id)
            if entity:
                rel_lines.append(f"  {entity.name}: {disp} (updated)")
        relationships = "\n".join(rel_lines) or "  No known relationships."

        return SYSTEM_PROMPT_TEMPLATE.format(
            name=role.name,
            type=role.type,
            domain=state.domain,
            goals=goals,
            constraints=constraints,
            persona=role.persona or "Act according to your role and goals.",
            relationships=relationships,
        )

    def _build_context(self, agent: Agent, state: WorldState, tick: int) -> AgentContext:
        mem = self._memories[agent.id]
        recent_events = self._event_log.query(
            since_tick=max(0, tick - 5),
            keywords=agent.role.goals,
            top_k=5,
        )
        return AgentContext(
            tick=tick,
            agent_name=agent.name,
            world_summary=state.summary(exclude_agent_id=agent.id),
            recent_global_events=[e.to_text() for e in recent_events],
            short_term_memory=mem.short_term_texts(),
            long_term_beliefs=mem.long_term_texts(),
        )

    def _build_user_prompt(self, ctx: AgentContext) -> str:
        return USER_PROMPT_TEMPLATE.format(
            tick=ctx.tick,
            world_summary=ctx.world_summary,
            recent_events="\n".join(f"• {e}" for e in ctx.recent_global_events) or "None.",
            short_term_memory="\n".join(f"• {m}" for m in ctx.short_term_memory) or "None.",
            long_term_beliefs="\n".join(ctx.long_term_beliefs) or "None.",
        )

    @staticmethod
    def _extract_json(raw: str) -> Optional[str]:
        """Strip markdown fences and extract the outermost JSON object from raw text.

        Handles:
        - Markdown code fences (```json ... ```) with leading whitespace or language tags
        - Prose before or after the JSON block
        - Nested JSON objects (via balanced-brace walk)

        Returns the extracted JSON string, or None if no valid object found.
        """
        text = raw.strip()
        # Strip markdown code fences permissively: optional leading whitespace,
        # optional language tag (json, python, …), optional trailing whitespace.
        text = re.sub(r"^\s*```\w*\s*\n?", "", text)
        text = re.sub(r"\n?\s*```\s*$", "", text).strip()

        # Fast path: the entire stripped text is valid JSON
        try:
            json.loads(text)
            return text
        except Exception:
            pass

        # Fallback: find the outermost balanced {} block via character-by-character walk.
        # This correctly handles prose before/after the object and arbitrary nesting depth.
        start = text.find("{")
        if start == -1:
            return None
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
                        candidate = text[start : i + 1]
                        try:
                            json.loads(candidate)
                            return candidate
                        except Exception:
                            return None  # found a balanced block but it's not valid JSON
        return None

    def _parse_response(self, raw: str) -> AgentResponse:
        json_str = self._extract_json(raw)
        if json_str:
            try:
                data = json.loads(json_str)
                return AgentResponse(**data)
            except Exception:
                pass
        return AgentResponse(reasoning=f"Parse error. Raw: {raw}")

    async def _summarize_memory(self, agent: Agent, tick: int) -> None:
        mem = self._memories[agent.id]
        events = mem.short_term
        if not events:
            return
        start_tick = events[0].tick
        end_tick = events[-1].tick
        events_text = "\n".join(e.to_text() for e in events)

        prompt = SUMMARIZE_PROMPT.format(
            start=start_tick,
            end=end_tick,
            agent_name=agent.name,
            events=events_text,
        )
        model = TIER_MODELS.get(agent.tier, self._llm_name)
        raw = await self._llm.complete_json(
            system="You are a memory summarizer. Respond with JSON only.",
            user=prompt,
            model=model,
        )
        json_str = self._extract_json(raw)
        try:
            data = json.loads(json_str) if json_str else {}
            if not data:
                return
            belief = Belief(
                period_start=start_tick,
                period_end=end_tick,
                summary=data.get("summary", ""),
                stance_changes=data.get("stance_changes", {}),
                key_events=data.get("key_events", []),
            )
            mem.apply_belief(belief)
        except Exception:
            pass  # summarization failure is non-fatal

    def _build_initial_state(self) -> WorldState:
        entities: dict[str, Entity] = {}
        relationships: dict[str, dict[str, str]] = {}

        # Build a name→id map for resolving relationship targets
        name_to_id: dict[str, str] = {a.name: a.id for a in self._agents}

        for agent in self._agents:
            entities[agent.id] = Entity(
                id=agent.id,
                name=agent.role.name,
                type=agent.role.type,
                public_stance=f"{agent.role.name} is observing the situation.",
            )
            rel_map: dict[str, str] = {}
            for other_name, disposition in agent.role.relationships.items():
                other_id = name_to_id.get(other_name)
                if other_id:
                    rel_map[other_id] = disposition
            if rel_map:
                relationships[agent.id] = rel_map

        return WorldState(
            tick=0,
            domain=self.scenario.domain,
            entities=entities,
            relationships=relationships,
            metrics=dict(self.scenario.initial_metrics),
        )

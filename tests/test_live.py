"""Opt-in checks against the live Anthropic API. These calls are billed.

The tests are skipped unless AGENTSIMS_LIVE=1 is set. ANTHROPIC_API_KEY comes from
the environment or, like the scenario scripts, from this repository's .env file.
From the repository root:

    AGENTSIMS_LIVE=1 python -m pytest -m live -v -s          # macOS / Linux
    $env:AGENTSIMS_LIVE = "1"; python -m pytest -m live -v -s  # Windows PowerShell

One run makes one Sonnet request and three Haiku requests, each capped at 1,024
output tokens, so it costs at most about US$0.05 at the package's price table.
Each test fails if its measured cost exceeds MAX_COST_USD.

The library replaces failed agent calls with empty responses and failed retrieval
calls with empty results, so these tests check token counts and parsed content
rather than only whether a run completes.
"""

import asyncio
import os
from datetime import timedelta
from pathlib import Path

import pytest
from agentsims import RoleCard, Scenario, Simulation, Tier
from agentsims.core.harness import TIER_MODELS
from agentsims.core.world import WorldState
from agentsims.llm.anthropic import AnthropicLLM, compute_cost
from agentsims.retriever.fetcher import FetchResult
from agentsims.retriever.formulator import QueryFormulator
from agentsims.retriever.synthesizer import ResultSynthesizer

ROOT = Path(__file__).resolve().parents[1]
LIVE = os.environ.get("AGENTSIMS_LIVE") == "1"
MAX_COST_USD = 0.10

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not LIVE, reason="Live API checks are opt-in: set AGENTSIMS_LIVE=1."),
]


def load_dotenv() -> None:
    """Read KEY=value lines from the repository .env without overriding the environment."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


@pytest.fixture(autouse=True)
def api_key():
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.fail("AGENTSIMS_LIVE=1 is set but ANTHROPIC_API_KEY is not (environment or .env).")


def test_full_and_lite_agents_answer_through_the_api(tmp_path):
    scenario = Scenario(
        name="Live API check",
        domain="geopolitics",
        ticks=1,
        initial_metrics={"tension_level": 0.3},
        agents=[
            RoleCard(name="Northland", type="country", tier=Tier.FULL,
                     goals=["Reach a trade agreement that protects domestic industry"]),
            RoleCard(name="Trade Council", type="institution", tier=Tier.LITE,
                     goals=["Keep both sides negotiating"]),
            RoleCard(name="Observers", type="public", tier=Tier.RULE),
        ],
    )
    results = Simulation(scenario, db_path=str(tmp_path / "live.db"), verbose=False).run()
    try:
        assert results.db.get_run(results.run_id)["status"] == "completed"
        rows = {row["agent_name"]: row for row in results.db.get_actions(results.run_id, 1)}
        for name, tier in (("Northland", Tier.FULL), ("Trade Council", Tier.LITE)):
            row = rows[name]
            model = TIER_MODELS[tier]
            assert row["tokens_used"] > 0, f"{name} ({model}): the API call failed or returned no usage"
            assert not row["reasoning"].startswith("Parse error"), f"{name} ({model}): reply was not valid JSON"
            assert row["reasoning"].strip(), f"{name} ({model}): empty reasoning"
            assert row["actions"], f"{name} ({model}): no actions"
            print(f"\n{name} ({model}): {row['tokens_used']} tokens, {len(row['actions'])} action(s): "
                  f"{row['actions'][0]['type']}: {row['actions'][0]['content'][:100]}")
        assert rows["Observers"]["tokens_used"] == 0
        summary = results.token_summary()
        print(f"Simulation cost: ${summary['total_cost_usd']:.5f} "
              f"({summary['total_input_tokens']} input, {summary['total_output_tokens']} output tokens)")
        assert 0 < summary["total_cost_usd"] < MAX_COST_USD
    finally:
        results.db.close()


class RecordingLLM(AnthropicLLM):
    """Keeps raw replies so a failed assertion shows what the model returned."""

    def __init__(self) -> None:
        super().__init__()
        self.replies: list[str] = []

    async def complete_json(self, system: str, user: str, model: str) -> str:
        reply = await super().complete_json(system, user, model)
        self.replies.append(reply)
        return reply


def test_retrieval_formulation_and_synthesis_through_the_api():
    llm = RecordingLLM()
    state = WorldState(tick=1, domain="geopolitics", metrics={"tension_level": 0.4})
    # Northland and Southland are fictional. The fixture names the agent so the
    # synthesizer, which may return no events for irrelevant results, has a match.
    fixture = FetchResult(
        title="Fixture: Northland steel tariff talks",
        url="https://example.org/fixture",
        snippet="Northland and Southland trade negotiators agreed to meet next week "
                "to discuss lowering steel tariffs.",
    )

    async def retrieve():
        formulated = await QueryFormulator(llm).formulate(
            agent_name="Northland",
            agent_type="country",
            goals=["Reach a trade agreement that protects domestic industry"],
            trigger_type="information_gap",
            trigger_detail="reasoning contains: unclear, need more information",
            latest_reasoning="It is unclear whether the other side will lower steel tariffs; "
                             "I need more information before committing.",
            world_state=state,
        )
        # Fixed queries keep synthesis independent of the formulator's output.
        events = await ResultSynthesizer(llm).synthesize(
            agent_name="Northland",
            agent_type="country",
            domain="geopolitics",
            tick=1,
            queries=["Northland Southland steel tariff negotiations"],
            rationale="Northland needs to know whether Southland will lower steel tariffs.",
            results=[fixture],
        )
        return formulated, events

    formulated, events = asyncio.run(retrieve())
    assert len(llm.replies) == 2, f"an API call failed; replies received: {llm.replies}"
    assert formulated.queries, f"query formulation returned nothing; reply: {llm.replies[0]!r}"
    assert events, f"synthesis returned no events; reply: {llm.replies[1]!r}"
    assert events[0].content.strip()
    assert events[0].timestamp.utcoffset() == timedelta(0)
    cost = compute_cost(QueryFormulator.MODEL, llm.total_input_tokens, llm.total_output_tokens)
    print(f"\nQueries: {formulated.queries}")
    print(f"Event: {events[0].content[:120]}")
    print(f"Retrieval cost: ${cost:.5f} ({llm.total_input_tokens} input, {llm.total_output_tokens} output tokens)")
    assert 0 < cost < MAX_COST_USD

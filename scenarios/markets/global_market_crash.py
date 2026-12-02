"""
Scenario: Global Financial Market Crash

A tech-sector valuation collapse triggers a cascade: margin calls force
broad liquidation, a major investment bank faces a liquidity crisis, the
Federal Reserve must decide how aggressively to intervene, and a large
hedge fund amplifies volatility by doubling down on short positions.

Run:
    cd scenarios/markets
    python global_market_crash.py
    python global_market_crash.py --retriever
    python global_market_crash.py --replay
    python global_market_crash.py --export

Requires ANTHROPIC_API_KEY in environment.
"""

import sys
import os
from pathlib import Path

# Load .env from project root
_env_file = Path(__file__).parent.parent.parent / ".env"
if _env_file.exists():
    for line in _env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip().strip("'\"")
            os.environ.setdefault(k.strip(), v)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../packages/agentsims"))

import copy
from agentsims import RoleCard, Scenario, Simulation, Tier
from agentsims.core.updater import BaseWorldUpdater
from agentsims.core.agent import Action, AgentResponse
from agentsims.core.memory import Event
from agentsims.core.world import WorldState
from agentsims.retriever import RetrieverEngine
from agentsims.retriever.fetcher import MockFetcher, FetchResult


# ---------------------------------------------------------------------------
# Domain-specific world updater
# ---------------------------------------------------------------------------

class MarketUpdater(BaseWorldUpdater):
    """
    Financial market physics:
    - Panic actions spike volatility sharply; liquidity-injection actions dampen it.
    - Systemic risk accumulates from unresolved margin calls and bank stress.
    - The S&P index drifts based on net sentiment: sell pressure vs stabilization.
    - When volatility > 0.75 a circuit-breaker event fires automatically.
    """

    HOSTILE = {"sell_off", "short", "margin_call", "withdraw", "attack", "sanction"}
    STABILIZE = {"intervention", "rate_cut", "inject_liquidity", "trade", "alliance", "negotiation"}
    REGULATORY = {"halt_trading", "investigation", "policy", "statement"}

    def update(self, state: WorldState, agent_responses: dict[str, AgentResponse]) -> WorldState:
        new_state = state.model_copy(deep=True)
        new_state.tick = state.tick + 1
        new_state.events = []

        # Collect valid actions
        valid: list[tuple[str, Action]] = []
        for agent_id, response in agent_responses.items():
            entity = new_state.entities.get(agent_id)
            if entity and entity.status == "collapsed":
                continue
            for action in response.actions:
                if action.content.strip() and 0.0 <= action.intensity <= 1.0:
                    valid.append((agent_id, action))

        # Apply actions, update stances
        for agent_id, action in valid:
            entity = new_state.entities.get(agent_id)
            if entity is None:
                continue
            summary = f"{entity.name} → {action.type}: {action.content}"
            new_state.events.append(Event(
                tick=new_state.tick, type="action", domain=new_state.domain,
                source=entity.name, content=summary,
            ))
            if action.type in ("statement", "policy", "negotiation", "intervention",
                               "rate_cut", "inject_liquidity"):
                entity.public_stance = action.content
            entity.last_actions = [summary] + entity.last_actions[:2]

        for agent_id, response in agent_responses.items():
            for other_name, disposition in response.stance_update.items():
                other_id = self._find_id_by_name(new_state, other_name)
                if other_id:
                    new_state.relationships.setdefault(agent_id, {})[other_id] = disposition

        self._update_metrics(new_state, valid)
        return new_state

    def _update_metrics(self, state: WorldState, actions: list[tuple[str, Action]]) -> None:
        panic_count = sum(1 for _, a in actions if a.type in self.HOSTILE and a.intensity > 0.4)
        stabilize_count = sum(1 for _, a in actions if a.type in self.STABILIZE and a.intensity > 0.4)

        vol = state.metrics.get("volatility", 0.3)
        spx = state.metrics.get("spx_index", 0.7)      # normalised 0-1
        sys_risk = state.metrics.get("systemic_risk", 0.2)
        liquidity = state.metrics.get("liquidity", 0.7)

        # Volatility: panic spikes hard (+0.10 each), stabilization dampens slowly (-0.03)
        delta_vol = panic_count * 0.10 - stabilize_count * 0.03
        vol = max(0.0, min(1.0, vol + delta_vol))

        # S&P: falls with panic, recovers slowly with stabilization
        delta_spx = -panic_count * 0.06 + stabilize_count * 0.02
        spx = max(0.0, min(1.0, spx + delta_spx))

        # Systemic risk grows with panic, only Fed/SEC can reduce it
        delta_risk = panic_count * 0.07 - stabilize_count * 0.04
        sys_risk = max(0.0, min(1.0, sys_risk + delta_risk))

        # Liquidity dries up under panic; injections restore it
        delta_liq = -panic_count * 0.05 + stabilize_count * 0.06
        liquidity = max(0.0, min(1.0, liquidity + delta_liq))

        state.metrics["volatility"] = round(vol, 3)
        state.metrics["spx_index"] = round(spx, 3)
        state.metrics["systemic_risk"] = round(sys_risk, 3)
        state.metrics["liquidity"] = round(liquidity, 3)

        # Automatic circuit-breaker event at extreme volatility
        if vol > 0.75:
            state.events.append(Event(
                tick=state.tick, type="circuit_breaker", domain=state.domain,
                source="NYSE",
                content="NYSE circuit breaker triggered — trading halted for 15 minutes.",
            ))

    def _find_id_by_name(self, state: WorldState, name: str):
        for eid, entity in state.entities.items():
            if entity.name.lower() == name.lower():
                return eid
        return None


# ---------------------------------------------------------------------------
# Scenario definition
# ---------------------------------------------------------------------------

scenario = Scenario(
    name="Global Financial Market Crash",
    domain="financial_markets",
    ticks=15,
    initial_metrics={
        "volatility":    0.25,
        "spx_index":     0.72,
        "systemic_risk": 0.20,
        "liquidity":     0.75,
    },
    agents=[
        RoleCard(
            name="Federal Reserve",
            type="institution",
            tier=Tier.FULL,
            goals=[
                "Prevent a systemic financial crisis from becoming an economic depression",
                "Restore market liquidity — prevent credit markets from seizing up",
                "Maintain price stability — do not trigger runaway inflation with over-intervention",
                "Protect the USD's reserve currency status",
            ],
            constraints=[
                "Cannot directly purchase equities — only bonds and approved securities",
                "Every emergency action must be publicly justified within 24 hours",
                "Do not bail out individual firms — provide system-wide liquidity only",
                "Rate cuts below zero require Congressional authorization — do not announce unilaterally",
            ],
            relationships={
                "Goldman Sachs": "supervised",
                "Apex Capital": "monitored",
                "SEC": "coordinating",
                "Retail Investors": "responsible_for",
            },
            persona=(
                "Measured, institutional, and acutely aware that its own credibility IS the market's confidence. "
                "Acts decisively but explains every move in technical detail. "
                "Deeply uncomfortable with bailing out reckless actors — but more uncomfortable with systemic collapse. "
                "Monitors systemic_risk and liquidity in every response; triggers emergency facilities when either hits dangerous levels."
            ),
        ),
        RoleCard(
            name="Goldman Sachs",
            type="bank",
            tier=Tier.FULL,
            goals=[
                "Survive the liquidity crunch without a government bailout — protect the firm's independence",
                "Exploit the crash to acquire distressed assets at firesale prices",
                "Offload maximum toxic exposure before the market prices it in",
                "Maintain Prime Brokerage relationships — do not trigger margin calls on key clients",
            ],
            constraints=[
                "Cannot hide losses from regulators — Sarbanes-Oxley disclosure requirements",
                "Cannot suspend prime brokerage for systemic clients without SEC notification",
                "Board approval required for asset sales above $5B",
                "Do not publicly admit insolvency risk — it becomes self-fulfilling",
            ],
            relationships={
                "Federal Reserve": "dependent",
                "Apex Capital": "prime_broker",
                "SEC": "regulated",
                "Retail Investors": "counterparty",
            },
            persona=(
                "Calculating, self-interested, and expert at surviving crises by offloading risk onto others. "
                "Will publicly project calm while privately stress-testing every balance sheet line. "
                "Uses regulatory relationships strategically — cooperates just enough to avoid enforcement. "
                "Watches spx_index tick by tick; accelerates asset liquidation when it drops below 0.50."
            ),
        ),
        RoleCard(
            name="Apex Capital",
            type="hedge_fund",
            tier=Tier.FULL,
            goals=[
                "Maximize returns from the crash — this is the short position of a generation",
                "Survive margin calls from Goldman Sachs without liquidating winning positions",
                "Prevent the SEC from halting short-selling before the position is fully realized",
                "Acquire media presence — public panic amplifies short-side returns",
            ],
            constraints=[
                "Cannot short-sell more than 10% of any single security's float (FINRA limits)",
                "Margin calls from prime broker must be met within 24 hours or face forced liquidation",
                "Cannot coordinate short attacks with other funds — market manipulation laws",
                "Must file 13F disclosures — large positions become public",
            ],
            relationships={
                "Federal Reserve": "adversarial",
                "Goldman Sachs": "creditor",
                "SEC": "hostile",
                "Retail Investors": "opposite_side",
            },
            persona=(
                "Aggressive, contrarian, and entirely self-interested. "
                "Views the crash as the payoff for years of positioning — will fight every intervention. "
                "Publicly attacks Fed credibility to amplify panic. "
                "Obsesses over volatility and systemic_risk metrics — higher values = larger profits. "
                "Will cover positions rapidly if volatility drops below 0.30 — switches to long instantly."
            ),
        ),
        RoleCard(
            name="SEC",
            type="regulator",
            tier=Tier.LITE,
            goals=[
                "Prevent market manipulation and maintain fair, orderly markets",
                "Coordinate with Federal Reserve on systemic risk interventions",
                "Protect retail investors from predatory practices during the crash",
            ],
            constraints=[
                "Cannot unilaterally freeze markets — requires Presidential emergency declaration",
                "Enforcement actions require documented evidence and due process",
                "Must remain politically neutral — cannot favor one institution over another",
            ],
            relationships={
                "Federal Reserve": "coordinating",
                "Goldman Sachs": "supervising",
                "Apex Capital": "investigating",
                "Retail Investors": "protecting",
            },
            persona=(
                "Process-driven and rule-bound. Will investigate obvious manipulation but is slow to act without clear evidence. "
                "Increasingly alarmed by Apex Capital's public statements. Closely watches volatility — above 0.60 triggers an emergency review."
            ),
        ),
        RoleCard(
            name="Retail Investors",
            type="market",
            tier=Tier.RULE,
            goals=["Avoid losses", "Follow institutional signals"],
            constraints=[],
            relationships={},
            persona="Panics on negative headlines; capitulates at market lows.",
        ),
    ],
)


# ---------------------------------------------------------------------------
# MockFetcher responses for the financial domain
# ---------------------------------------------------------------------------

MOCK_RESPONSES = {
    "market crash": [
        FetchResult("Bloomberg", "https://bloomberg.com", "S&P 500 drops 8% intraday — worst single-day loss since March 2020. VIX surges to 45."),
        FetchResult("Reuters", "https://reuters.com", "Global equity selloff accelerates as margin calls force broad liquidation across asset classes."),
    ],
    "federal reserve": [
        FetchResult("WSJ", "https://wsj.com", "Fed announces emergency 75bp rate cut and opens BTFP facility to backstop bank funding needs."),
        FetchResult("FT", "https://ft.com", "Federal Reserve activates emergency liquidity windows; repo operations oversubscribed 3x."),
    ],
    "hedge fund short": [
        FetchResult("Bloomberg", "https://bloomberg.com/hedgefunds", "Apex Capital's short positions return 340% YTD as S&P collapses; fund now managing $47B."),
        FetchResult("NYT", "https://nytimes.com/business", "Regulators probe whether coordinated short-selling accelerated the tech selloff."),
    ],
    "bank liquidity": [
        FetchResult("FT", "https://ft.com/banks", "Goldman Sachs draws $25B from Fed backstop facility; credit default swap spreads widen 180bps."),
        FetchResult("Reuters", "https://reuters.com/finance", "Three mid-size US banks placed under enhanced Fed supervision as deposit outflows accelerate."),
    ],
    "circuit breaker": [
        FetchResult("NYSE", "https://nyse.com", "NYSE Level 1 circuit breaker triggered for second consecutive day; 15-minute trading halt at 9:52am."),
        FetchResult("Bloomberg", "https://bloomberg.com/markets", "Options market implies 60% probability of additional 10% S&P decline within 30 days."),
    ],
    "recession": [
        FetchResult("IMF", "https://imf.org", "IMF cuts global growth forecast to -1.2% for 2026; warns of 'synchronized global recession' if credit markets seize."),
        FetchResult("Goldman Sachs Research", "https://gs.com/research", "GS Economics raises US recession probability to 85% within 12 months."),
    ],
    "short selling": [
        FetchResult("SEC", "https://sec.gov", "SEC issues emergency order restricting naked short-selling in financial stocks; 72-hour review period announced."),
        FetchResult("WSJ", "https://wsj.com", "Short interest in S&P 500 financials hits 14-year high as hedge funds pile in on bank stress."),
    ],
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    use_retriever = "--retriever" in sys.argv

    retriever = None
    if use_retriever:
        retriever = RetrieverEngine(
            fetcher=MockFetcher(responses=MOCK_RESPONSES),
            loop_window=3,
            loop_threshold=0.65,
            cooldown_ticks=2,
            verbose=True,
        )
        print("  Retriever: enabled (MockFetcher)")
    else:
        print("  Retriever: disabled  (pass --retriever to enable)")

    updater = MarketUpdater()
    sim = Simulation(scenario, updater=updater, retriever=retriever, verbose=True)
    results = sim.run()

    print()
    results.report()
    results.print_token_summary()

    if use_retriever and results.run_id:
        from agentsims.db.database import SimDatabase
        from rich.console import Console
        from rich.table import Table
        from rich import box
        db = SimDatabase(str(results.db._path) if results.db else "agentsims.db")
        records = db.get_retrieval_events(results.run_id)
        db.close()
        c = Console()
        c.rule("[bold yellow]Retrieval Engine Summary[/bold yellow]")
        if not records:
            c.print("  No retrieval events fired this run.")
        else:
            t = Table(box=box.SIMPLE, header_style="bold magenta")
            t.add_column("Tick", justify="right")
            t.add_column("Agent", style="cyan")
            t.add_column("Trigger")
            t.add_column("Queries")
            t.add_column("Injected", justify="right")
            for r in records:
                t.add_row(str(r["tick"]), r["agent_name"], r["trigger_type"],
                          "; ".join(r["queries"])[:60], str(len(r.get("injected_events") or [])))
            c.print(t)
            c.print(f"  Total retrieval triggers: [bold]{len(records)}[/bold]")

    if "--replay" in sys.argv:
        results.replay()

    if "--export" in sys.argv:
        results.export("global_market_crash_results.json")
        print("Results exported to global_market_crash_results.json")

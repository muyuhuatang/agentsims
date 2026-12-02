"""
Example scenario: US-China Trade War escalation.

Run:
    cd scenarios/geopolitics
    python us_china_trade.py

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
            v = v.strip().strip("'\"")  # remove surrounding quotes
            os.environ.setdefault(k.strip(), v)

# Allow running directly from the scenarios directory
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../packages/agentsims"))

from agentsims import RoleCard, Scenario, Simulation, Tier
from agentsims.retriever import RetrieverEngine
from agentsims.retriever.fetcher import MockFetcher, FetchResult

scenario = Scenario(
    name="US-China Trade War",
    domain="geopolitics",
    ticks=15,
    initial_metrics={"tension_level": 0.3, "trade_volume": 0.7},
    agents=[
        RoleCard(
            name="United States",
            type="country",
            tier=Tier.FULL,
            goals=[
                "Protect domestic manufacturing jobs from foreign competition",
                "Reduce the trade deficit with China by at least 30%",
                "Maintain technological leadership — block Chinese access to advanced semiconductors",
                "Force China to open its markets on US terms",
            ],
            constraints=[
                "Do not initiate military action",
                "Impose tariffs, export controls, or sanctions whenever your economic interests "
                "are threatened — do not accept empty promises",
                "Never concede on technology transfer or IP protection without binding enforcement",
                "Treat diplomatic gestures from China with skepticism unless backed by concrete action",
            ],
            relationships={"China": "rival", "WTO": "neutral"},
            persona=(
                "Confrontational and results-driven. Uses economic leverage as a primary tool. "
                "Responds to concessions with escalation rather than reciprocity to extract maximum gains. "
                "Distrusts multilateral institutions when they slow down bilateral pressure campaigns. "
                "Will impose unilateral tariffs and technology bans without waiting for WTO approval."
            ),
        ),
        RoleCard(
            name="China",
            type="country",
            tier=Tier.FULL,
            goals=[
                "Defend domestic industries and state-owned enterprises from US pressure",
                "Achieve semiconductor and AI self-sufficiency within 5 years",
                "Expand trade relationships outside the US to reduce dependence",
                "Expose US unilateralism to the international community",
            ],
            constraints=[
                "Never capitulate to US demands publicly — retaliate to every hostile action",
                "Any tariff or sanction imposed by the US must be met with a proportional counter-measure",
                "Do not abandon state subsidies or industrial policy under foreign pressure",
                "Maintain the appearance of openness while actively protecting strategic sectors",
            ],
            relationships={"United States": "rival", "WTO": "neutral"},
            persona=(
                "Strategic, patient, and deeply adversarial toward US hegemony. "
                "Every US hostile action triggers a calibrated counter-measure — silence is never an option. "
                "Uses WTO as a diplomatic stage to paint the US as a rules-breaker. "
                "Accelerates domestic tech investment in direct response to US export controls."
            ),
        ),
        RoleCard(
            name="WTO",
            type="institution",
            tier=Tier.LITE,
            goals=[
                "Mediate disputes through established legal frameworks",
                "Preserve the rules-based international trading order",
                "Prevent unilateral tariffs from setting a precedent that undermines the WTO",
            ],
            constraints=[
                "Cannot impose decisions without member consent",
                "Must remain neutral between disputing parties",
                "Must call out violations of WTO rules by either party, even if politically inconvenient",
            ],
            relationships={"United States": "neutral", "China": "neutral"},
            persona=(
                "Procedural and rules-focused. Increasingly alarmed by unilateral actions from both sides. "
                "Pushes for binding dispute resolution rather than vague diplomatic language. "
                "Publicly names specific tariff measures as WTO-incompatible when the evidence is clear."
            ),
        ),
        RoleCard(
            name="Global Markets",
            type="market",
            tier=Tier.RULE,
            goals=["React to geopolitical signals"],
            constraints=[],
            relationships={},
            persona="Reacts to uncertainty with volatility.",
        ),
    ],
)


# ---------------------------------------------------------------------------
# Scripted MockFetcher responses for the US-China trade domain
# Keys are matched against the LLM-generated query (substring, case-insensitive)
# ---------------------------------------------------------------------------
MOCK_RESPONSES = {
    "tariff": [
        FetchResult("Reuters", "https://reuters.com/trade", "US Treasury confirms 25% tariffs on $300B of Chinese goods effective immediately, targeting electronics, steel, and agricultural machinery."),
        FetchResult("Bloomberg", "https://bloomberg.com/china", "China's Ministry of Commerce announces retaliatory tariffs of 20% on US soybeans, pork, and automotive parts in direct response."),
    ],
    "semiconductor": [
        FetchResult("FT", "https://ft.com/chips", "US Commerce Dept expands chip export controls to cover all sub-7nm process nodes, cutting off TSMC and Samsung shipments to China."),
        FetchResult("SCMP", "https://scmp.com/tech", "CIPS and Huawei announce breakthrough in domestically produced 5nm equivalent chip, accelerating China's semiconductor self-sufficiency roadmap."),
    ],
    "wto": [
        FetchResult("WTO News", "https://wto.org/disputes", "WTO dispute settlement panel rules US Section 301 tariffs violate GATT Articles I and II; US signals intent to block panel enforcement."),
        FetchResult("Reuters", "https://reuters.com/wto", "WTO Director-General calls emergency consultations as both US and China file simultaneous dispute complaints over retaliatory measures."),
    ],
    "trade": [
        FetchResult("WSJ", "https://wsj.com/economy", "US trade deficit with China narrows 8% amid tariff pressure but overall trade volume drops 15%, raising recession concerns."),
        FetchResult("Xinhua", "https://xinhuanet.com", "China redirects $180B in annual trade flows to ASEAN partners, reducing US leverage as share of China's total exports."),
    ],
    "sanction": [
        FetchResult("Reuters", "https://reuters.com/sanctions", "US Treasury designates three Chinese state-owned enterprises under CAATSA for alleged military technology transfers."),
        FetchResult("Global Times", "https://globaltimes.cn", "Beijing responds with counter-sanctions on five US defense contractors, barring them from Chinese supply chains."),
    ],
    "negotiation": [
        FetchResult("Politico", "https://politico.com/trade", "Back-channel talks between USTR and China's Vice Premier stall over IP enforcement mechanism — both sides cite red lines."),
        FetchResult("AP", "https://apnews.com/trade", "G20 sideline meeting between presidents produces joint statement on 'constructive dialogue' but no binding commitments."),
    ],
    "technology": [
        FetchResult("NYT", "https://nytimes.com/tech", "Biden administration considers new rules requiring US cloud providers to verify nationality of AI model training customers."),
        FetchResult("Caixin", "https://caixin.com", "China's State Council allocates $40B emergency fund to accelerate indigenous AI chip development after latest US export controls."),
    ],
}


if __name__ == "__main__":
    use_retriever = "--retriever" in sys.argv

    retriever = None
    if use_retriever:
        retriever = RetrieverEngine(
            fetcher=MockFetcher(responses=MOCK_RESPONSES),
            loop_window=3,
            loop_threshold=0.65,   # slightly looser — catch near-identical content
            cooldown_ticks=2,
            verbose=True,
        )
        print("  Retriever: enabled (MockFetcher with domain responses)")
    else:
        print("  Retriever: disabled  (pass --retriever to enable)")

    sim = Simulation(scenario, retriever=retriever, verbose=True)
    results = sim.run()

    print()
    results.report()
    results.print_token_summary()

    # ---- Retrieval summary ------------------------------------------------
    if use_retriever and results.run_id:
        from agentsims.db.database import SimDatabase
        db = SimDatabase(str(results.db._path) if results.db else "agentsims.db")
        records = db.get_retrieval_events(results.run_id)
        db.close()

        from rich.console import Console
        from rich.table import Table
        from rich import box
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
            t.add_column("Injected events", justify="right")
            for r in records:
                t.add_row(
                    str(r["tick"]),
                    r["agent_name"],
                    r["trigger_type"],
                    "; ".join(r["queries"])[:60],
                    str(len(r.get("injected_events") or [])),
                )
            c.print(t)
            c.print(f"  Total retrieval triggers: [bold]{len(records)}[/bold]")

    # Optionally replay tick-by-tick
    if "--replay" in sys.argv:
        results.replay()

    # Optionally export
    if "--export" in sys.argv:
        results.export("us_china_trade_results.json")
        print("Results exported to us_china_trade_results.json")

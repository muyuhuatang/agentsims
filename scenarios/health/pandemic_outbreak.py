"""
Scenario: Pandemic Outbreak — Novel Respiratory Pathogen

A highly transmissible novel pathogen (R0 ≈ 4.5) emerges simultaneously in
three major cities. The WHO must decide whether to declare a Public Health
Emergency of International Concern. The originating country resists
restrictions. A pharmaceutical company races for a vaccine while airlines
fight travel bans.

Run:
    cd scenarios/health
    python pandemic_outbreak.py
    python pandemic_outbreak.py --retriever
    python pandemic_outbreak.py --replay
    python pandemic_outbreak.py --export

Requires ANTHROPIC_API_KEY in environment.
"""

import sys
import os
from pathlib import Path

_env_file = Path(__file__).parent.parent.parent / ".env"
if _env_file.exists():
    for line in _env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip().strip("'\"")
            os.environ.setdefault(k.strip(), v)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../packages/agentsims"))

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

class PandemicUpdater(BaseWorldUpdater):
    """
    Epidemiological physics:
    - Containment actions (lockdowns, travel bans, testing) reduce spread_rate.
    - Non-compliance, information suppression, and delayed response increase it.
    - Vaccine progress accumulates from research/collaboration actions.
    - Public trust erodes when authorities suppress information; recovers with transparency.
    - Case fatality rate decreases as healthcare capacity is invested in.
    """

    CONTAINMENT = {"lockdown", "travel_ban", "quarantine", "policy", "intervention",
                   "testing_surge", "contact_tracing", "sanction"}
    ACCELERATE = {"cover_up", "withdraw", "deny", "attack", "statement"}  # denial accelerates spread
    RESEARCH = {"research", "collaboration", "alliance", "trade", "negotiate_trial"}
    COMMUNICATION = {"statement", "press_conference", "warning", "alert"}

    def update(self, state: WorldState, agent_responses: dict[str, AgentResponse]) -> WorldState:
        new_state = state.model_copy(deep=True)
        new_state.tick = state.tick + 1
        new_state.events = []

        valid: list[tuple[str, Action]] = []
        for agent_id, response in agent_responses.items():
            entity = new_state.entities.get(agent_id)
            if entity and entity.status == "collapsed":
                continue
            for action in response.actions:
                if action.content.strip() and 0.0 <= action.intensity <= 1.0:
                    valid.append((agent_id, action))

        for agent_id, action in valid:
            entity = new_state.entities.get(agent_id)
            if entity is None:
                continue
            summary = f"{entity.name} → {action.type}: {action.content}"
            new_state.events.append(Event(
                tick=new_state.tick, type="action", domain=new_state.domain,
                source=entity.name, content=summary,
            ))
            if action.type in ("statement", "policy", "intervention", "warning",
                               "press_conference", "alert"):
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
        containment = sum(1 for _, a in actions if a.type in self.CONTAINMENT and a.intensity > 0.4)
        denial = sum(1 for _, a in actions
                     if a.type in ("attack", "withdraw") and a.intensity > 0.5)
        research_acts = sum(1 for _, a in actions
                            if a.type in ("alliance", "trade", "negotiation") and a.intensity > 0.3)

        spread = state.metrics.get("spread_rate", 0.60)
        cases = state.metrics.get("case_count_normalized", 0.10)
        vax_progress = state.metrics.get("vaccine_progress", 0.05)
        public_trust = state.metrics.get("public_trust", 0.65)
        containment_eff = state.metrics.get("containment_effectiveness", 0.30)

        # Spread rate: containment reduces it, denial/inaction increases it
        delta_spread = -containment * 0.06 + denial * 0.08
        spread = max(0.0, min(1.0, spread + delta_spread))

        # Cases grow proportional to spread; containment slows growth
        delta_cases = spread * 0.08 - containment * 0.03
        cases = max(0.0, min(1.0, cases + delta_cases))

        # Vaccine progress accrues from research/collaboration
        delta_vax = research_acts * 0.05 + containment * 0.01
        vax_progress = max(0.0, min(1.0, vax_progress + delta_vax))

        # Trust: erodes when spread_rate is high and authorities are perceived as slow
        delta_trust = -denial * 0.07 + containment * 0.03
        public_trust = max(0.0, min(1.0, public_trust + delta_trust))

        # Containment effectiveness improves with sustained action
        containment_eff = max(0.0, min(1.0, containment_eff + containment * 0.04 - denial * 0.05))

        state.metrics["spread_rate"] = round(spread, 3)
        state.metrics["case_count_normalized"] = round(cases, 3)
        state.metrics["vaccine_progress"] = round(vax_progress, 3)
        state.metrics["public_trust"] = round(public_trust, 3)
        state.metrics["containment_effectiveness"] = round(containment_eff, 3)

        # WHO PHEIC threshold
        if cases > 0.40 and spread > 0.55 and not any(
            e.content.startswith("WHO declares") for e in state.events
        ):
            state.events.append(Event(
                tick=state.tick, type="declaration", domain=state.domain,
                source="WHO",
                content="WHO declares Public Health Emergency of International Concern (PHEIC).",
            ))

        # Vaccine milestone
        if vax_progress >= 0.80 and not any(
            e.content.startswith("Vaccine candidate") for e in state.events
        ):
            state.events.append(Event(
                tick=state.tick, type="milestone", domain=state.domain,
                source="VaxGen Pharma",
                content="Vaccine candidate VG-7 enters Phase III trials — 30,000 participants enrolled.",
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
    name="Pandemic Outbreak: Novel Respiratory Pathogen",
    domain="public_health",
    ticks=15,
    initial_metrics={
        "spread_rate":               0.60,
        "case_count_normalized":     0.10,
        "vaccine_progress":          0.05,
        "public_trust":              0.65,
        "containment_effectiveness": 0.30,
    },
    agents=[
        RoleCard(
            name="WHO",
            type="institution",
            tier=Tier.FULL,
            goals=[
                "Contain the outbreak before it becomes a global pandemic",
                "Coordinate international response — get all member states sharing genomic data",
                "Declare PHEIC when evidence crosses threshold — do not delay for political reasons",
                "Maintain credibility after past criticism of delayed COVID response",
            ],
            constraints=[
                "Cannot compel member states — only issue recommendations and declarations",
                "Must base declarations on epidemiological evidence, not political pressure",
                "Cannot publicly name a member state as 'origin country' until genomic evidence confirms",
                "Every travel recommendation must be backed by WHO technical committee consensus",
            ],
            relationships={
                "China":         "member_state",
                "US CDC":        "coordinating",
                "VaxGen Pharma": "monitoring",
                "Airlines":      "advising",
            },
            persona=(
                "Deeply aware of the criticism it received for slow COVID response — will not repeat the same mistake. "
                "Transparent with data, aggressive in coordination requests. "
                "Watches spread_rate and case_count_normalized closely — declares PHEIC once both cross red lines. "
                "Pushes all parties toward data sharing and coordinated containment over national self-interest."
            ),
        ),
        RoleCard(
            name="China",
            type="country",
            tier=Tier.FULL,
            goals=[
                "Contain the outbreak within its borders before international scrutiny intensifies",
                "Control the narrative — prevent 'Made in China' blame framing internationally",
                "Share enough data to appear cooperative while protecting sensitive genomic sequences",
                "Prevent WHO travel advisories that would devastate Chinese tourism and trade",
            ],
            constraints=[
                "Cannot expel WHO investigative teams — IHR treaty obligation",
                "State media must not contradict official outbreak statistics",
                "Cannot impose travel bans on other WHO member states without WHO backing",
                "Must share case data under IHR Articles 6–7, but interpretations of 'timely' vary",
            ],
            relationships={
                "WHO":           "member_under_scrutiny",
                "US CDC":        "adversarial",
                "VaxGen Pharma": "competitor",
                "Airlines":      "ally_on_travel",
            },
            persona=(
                "Acutely sensitive to international blame. Will share real data slowly while managing perception. "
                "Cooperates with WHO publicly but delays access to ground-zero samples. "
                "Exploits ambiguity in IHR obligations. Watches public_trust — if it collapses, shifts to transparency mode. "
                "Aggressively contests any framing that links the outbreak to Chinese government negligence."
            ),
        ),
        RoleCard(
            name="US CDC",
            type="institution",
            tier=Tier.FULL,
            goals=[
                "Get ahead of community spread — deploy rapid testing before hospitals are overwhelmed",
                "Issue clear, science-based public guidance without political interference",
                "Pressure WHO and China to share complete genomic sequence data immediately",
                "Coordinate with VaxGen Pharma on accelerated regulatory review pathway",
            ],
            constraints=[
                "Cannot impose federal mandates — public health authority is state-level in the US",
                "All public communications must clear HHS review first",
                "Cannot unilaterally impose international travel restrictions — requires Presidential order",
                "Budget for emergency response capped at $3.5B without supplemental Congressional appropriation",
            ],
            relationships={
                "WHO":           "coordinating",
                "China":         "demanding_transparency",
                "VaxGen Pharma": "partnering",
                "Airlines":      "issuing_advisories",
            },
            persona=(
                "Science-first, urgency-driven. Frustrated by political constraints. "
                "Will publicly pressure China and WHO when data sharing stalls. "
                "Works aggressively with VaxGen on regulatory fast-track. "
                "Monitors spread_rate and containment_effectiveness — escalates response when spread > 0.65."
            ),
        ),
        RoleCard(
            name="VaxGen Pharma",
            type="company",
            tier=Tier.LITE,
            goals=[
                "Develop and manufacture a safe, effective vaccine within 9 months",
                "Secure emergency use authorization from FDA and EMA simultaneously",
                "Negotiate advance purchase agreements with 40+ governments before Phase III completes",
            ],
            constraints=[
                "Cannot skip Phase I/II trials — FDA 21 CFR Part 312 requirements",
                "Cannot claim efficacy above what Phase III data supports",
                "Must disclose trial adverse events to regulators within 15 days",
            ],
            relationships={
                "WHO": "supplying",
                "US CDC": "partnering",
                "China": "competing",
            },
            persona=(
                "Commercially motivated but aware that a safety scandal would be catastrophic. "
                "Moves as fast as regulations allow. Watches vaccine_progress metric — accelerates investment when WHO declares PHEIC."
            ),
        ),
        RoleCard(
            name="Airlines",
            type="industry",
            tier=Tier.LITE,
            goals=[
                "Prevent WHO and CDC from issuing travel advisories that ground international routes",
                "Lobby governments for financial support if routes are suspended",
                "Maintain operational capacity — avoid the revenue collapse of 2020",
            ],
            constraints=[
                "Cannot openly contradict WHO public health declarations",
                "Must implement any ICAO-mandated health screening within 48 hours",
                "Cannot collude with competing carriers on price or route decisions",
            ],
            relationships={
                "WHO": "lobbying",
                "US CDC": "lobbying",
                "China": "aligned_on_travel",
            },
            persona=(
                "Financially fragile after the COVID era. Will push back hard on any travel restriction. "
                "Proposes enhanced screening as alternative to route suspension. "
                "Watches case_count_normalized — above 0.35 triggers emergency government lobbying."
            ),
        ),
        RoleCard(
            name="Global Public",
            type="population",
            tier=Tier.RULE,
            goals=["Survive", "Minimize disruption"],
            constraints=[],
            relationships={},
            persona="Follows government guidance when trust is high; panics and hoards when trust falls.",
        ),
    ],
)


# ---------------------------------------------------------------------------
# MockFetcher responses for the pandemic domain
# ---------------------------------------------------------------------------

MOCK_RESPONSES = {
    "outbreak": [
        FetchResult("WHO", "https://who.int/news", "WHO confirms novel coronavirus variant with R0 estimated at 4.2–5.1 detected in Beijing, Jakarta, and São Paulo."),
        FetchResult("Lancet", "https://thelancet.com", "Preprint: preliminary CFR of 1.8% with severe outcomes disproportionate in over-60 cohort; 14-day incubation period documented."),
    ],
    "lockdown": [
        FetchResult("Reuters", "https://reuters.com/health", "Beijing announces 14-day lockdown of three districts; 22 million residents under movement restrictions."),
        FetchResult("AP", "https://apnews.com", "EU member states debate coordinated border closures; Germany and France diverge on implementation timeline."),
    ],
    "vaccine": [
        FetchResult("Nature", "https://nature.com/medicine", "VaxGen mRNA platform shows 87% efficacy in primate challenge study; FDA fast-track designation granted."),
        FetchResult("STAT News", "https://statnews.com", "China's SinoVaxx announces Phase III enrollment complete — results in 60 days competing with Western candidates."),
    ],
    "travel ban": [
        FetchResult("IATA", "https://iata.org", "Air travel to affected regions down 74% as 67 countries impose restrictions; airlines face $180B revenue shortfall."),
        FetchResult("WHO", "https://who.int/ith", "WHO recommends against blanket travel bans — urges enhanced screening and testing at borders instead."),
    ],
    "genomic": [
        FetchResult("GISAID", "https://gisaid.org", "Full genome sequence released by Shanghai lab; three distinct clades identified suggesting multiple introduction events."),
        FetchResult("Science", "https://science.org", "Genomic analysis confirms human-to-human transmission established 3–4 weeks before first official report."),
    ],
    "hospital": [
        FetchResult("BMJ", "https://bmj.com", "ICU capacity breached in Wuhan, Jakarta, and São Paulo; field hospitals being constructed at 72-hour pace."),
        FetchResult("NYT", "https://nytimes.com/health", "US strategic national stockpile of ventilators depleted; FEMA activates industrial production orders."),
    ],
    "containment": [
        FetchResult("CDC", "https://cdc.gov", "Contact tracing at scale reduces R-effective below 1.0 in Taiwan and South Korea — masking and rapid testing credited."),
        FetchResult("Imperial College", "https://imperial.ac.uk/mrc", "Modelling: combined NPI package reduces peak hospitalization demand by 63% if implemented within 2 weeks of detection."),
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

    updater = PandemicUpdater()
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
        results.export("pandemic_outbreak_results.json")
        print("Results exported to pandemic_outbreak_results.json")

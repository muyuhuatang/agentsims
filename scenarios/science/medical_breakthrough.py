"""
Scenario: Medical Breakthrough — CRISPR Cancer Therapy Race

A biotech startup (CuraStem) announces a landmark CRISPR-based therapy with
92% remission rates in a Phase II trial for aggressive pancreatic cancer.
Big Pharma wants to acquire or crush it. The FDA must balance speed against
safety. The NIH validates the science. Patient advocates push for emergency
access. The insurance industry delays coverage decisions.

Run:
    cd scenarios/science
    python medical_breakthrough.py
    python medical_breakthrough.py --retriever
    python medical_breakthrough.py --replay
    python medical_breakthrough.py --export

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

class MedicalBreakthroughUpdater(BaseWorldUpdater):
    """
    Medical research / regulatory physics:
    - Research and collaboration actions advance clinical_progress.
    - Regulatory scrutiny slows approval_likelihood in the short term but builds long-term trust.
    - Acquisition attempts by big pharma slow CuraStem's independent research (distraction cost).
    - Patient advocacy accelerates FDA emergency-access consideration.
    - Obstruction (insurance denial, legal challenges) reduces patient_access.
    - Public trust in biotech rises with positive trial data; falls with safety signals.
    """

    RESEARCH = {"collaboration", "alliance", "trade", "research", "negotiation",
                "publish", "clinical_trial"}
    REGULATORY = {"policy", "investigation", "approval", "review", "statement"}
    OBSTRUCTION = {"attack", "sanction", "withdraw", "litigation", "deny_coverage"}
    ADVOCACY = {"campaign", "petition", "negotiation", "statement", "alliance"}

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
            if action.type in ("statement", "policy", "negotiation", "publish",
                               "approval", "campaign"):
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
        research_acts = sum(1 for _, a in actions
                            if a.type in self.RESEARCH and a.intensity > 0.3)
        obstruction_acts = sum(1 for _, a in actions
                               if a.type in self.OBSTRUCTION and a.intensity > 0.4)
        regulatory_acts = sum(1 for _, a in actions
                              if a.type in self.REGULATORY and a.intensity > 0.3)
        advocacy_acts = sum(1 for _, a in actions
                            if a.type in self.ADVOCACY and a.intensity > 0.3)

        progress = state.metrics.get("clinical_progress", 0.35)
        approval = state.metrics.get("approval_likelihood", 0.20)
        access = state.metrics.get("patient_access", 0.10)
        trust = state.metrics.get("public_trust_biotech", 0.55)
        valuation = state.metrics.get("curastem_valuation", 0.40)  # normalised 0-1

        # Clinical progress: research advances it, obstruction & distraction slow it
        delta_prog = research_acts * 0.06 - obstruction_acts * 0.04
        progress = max(0.0, min(1.0, progress + delta_prog))

        # Approval likelihood: grows with strong trial data (high progress) and advocacy;
        # scrutiny temporarily slows it but builds long-term credibility
        delta_approval = (progress * 0.04 + advocacy_acts * 0.03
                         - obstruction_acts * 0.03
                         + regulatory_acts * 0.01)  # thorough review actually helps long-term
        approval = max(0.0, min(1.0, approval + delta_approval))

        # Patient access: requires both high approval likelihood AND no insurance obstruction
        delta_access = approval * 0.05 + advocacy_acts * 0.02 - obstruction_acts * 0.05
        access = max(0.0, min(1.0, access + delta_access))

        # Public trust: rises with published positive data; falls with safety signals or delays
        delta_trust = research_acts * 0.02 + advocacy_acts * 0.01 - obstruction_acts * 0.03
        trust = max(0.0, min(1.0, trust + delta_trust))

        # Valuation: tracks approval likelihood and public trust
        valuation = max(0.0, min(1.0, (approval * 0.6 + trust * 0.4)))

        state.metrics["clinical_progress"] = round(progress, 3)
        state.metrics["approval_likelihood"] = round(approval, 3)
        state.metrics["patient_access"] = round(access, 3)
        state.metrics["public_trust_biotech"] = round(trust, 3)
        state.metrics["curastem_valuation"] = round(valuation, 3)

        # FDA Breakthrough designation milestone
        if progress >= 0.65 and approval >= 0.50 and not any(
            e.content.startswith("FDA grants Breakthrough") for e in state.events
        ):
            state.events.append(Event(
                tick=state.tick, type="milestone", domain=state.domain,
                source="FDA",
                content="FDA grants Breakthrough Therapy Designation for CuraStem CS-101 — accelerated review pathway activated.",
            ))

        # Acquisition offer trigger
        if valuation >= 0.70 and not any(
            e.content.startswith("Novagen submits") for e in state.events
        ):
            state.events.append(Event(
                tick=state.tick, type="market_event", domain=state.domain,
                source="Novagen",
                content="Novagen submits $18B acquisition offer for CuraStem — premium to last-round valuation.",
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
    name="Medical Breakthrough: CRISPR Cancer Therapy Race",
    domain="medical_research",
    ticks=15,
    initial_metrics={
        "clinical_progress":    0.35,
        "approval_likelihood":  0.20,
        "patient_access":       0.10,
        "public_trust_biotech": 0.55,
        "curastem_valuation":   0.40,
    },
    agents=[
        RoleCard(
            name="CuraStem",
            type="biotech",
            tier=Tier.FULL,
            goals=[
                "Complete Phase III trial enrollment and achieve statistical significance in overall survival",
                "Secure FDA Breakthrough Therapy Designation and accelerated approval",
                "Remain independent — resist acquisition until therapy is approved and commercialized",
                "Establish manufacturing partnerships to produce 50,000 doses by approval date",
            ],
            constraints=[
                "Cannot accelerate trials in ways that compromise patient safety — IRB oversight",
                "Cannot make efficacy claims beyond what published peer-reviewed data supports",
                "Any serious adverse events must be reported to FDA within 7 days (21 CFR 312.32)",
                "Cannot accept Novagen's acquisition offer without board supermajority vote",
            ],
            relationships={
                "FDA":              "seeking_approval",
                "NIH":              "research_partner",
                "Novagen":          "hostile_acquirer",
                "Patient Advocacy": "ally",
                "Insurance Bloc":   "adversary",
            },
            persona=(
                "Driven by the science and by the patients dying who could benefit. "
                "Will do anything within ethical bounds to accelerate the path to approval. "
                "Distrusts Novagen's motives — suspects the acquisition offer is designed to shelve the therapy. "
                "Watches clinical_progress and approval_likelihood obsessively. "
                "Will publish interim data proactively to build FDA trust and bypass delays."
            ),
        ),
        RoleCard(
            name="Novagen",
            type="pharma",
            tier=Tier.FULL,
            goals=[
                "Acquire CuraStem before approval — post-approval valuation is 5x higher",
                "Alternatively, delay CuraStem's approval timeline to allow Novagen's competing therapy NV-303 to reach market first",
                "Fund lobbying to raise FDA bar for CRISPR therapies — establish safety precedents that slow all competitors",
                "Protect the $12B oncology revenue stream that CuraStem threatens to obsolete",
            ],
            constraints=[
                "Cannot interfere with FDA's independent review process — Anti-Kickback Statute",
                "Cannot spread false safety information about CuraStem — FTC deceptive practices law",
                "Acquisition offer must be publicly disclosed once it exceeds 5% ownership threshold",
                "Cannot collude with insurance companies on coverage denials — antitrust law",
            ],
            relationships={
                "CuraStem":         "hostile_acquirer",
                "FDA":              "lobbying",
                "NIH":              "funding_competitor",
                "Patient Advocacy": "manipulating",
                "Insurance Bloc":   "aligning",
            },
            persona=(
                "Calculating and ruthless about market position. Will use every legal lever available. "
                "Frames acquisition as 'protecting patients' from an underfunded startup. "
                "Lobbies FDA on CRISPR safety concerns using technically valid but strategically timed publications. "
                "Watches curastem_valuation — above 0.65, pivots from delay strategy to hostile acquisition."
            ),
        ),
        RoleCard(
            name="FDA",
            type="regulator",
            tier=Tier.FULL,
            goals=[
                "Evaluate CS-101 on safety and efficacy evidence — approve if data supports it, reject if it doesn't",
                "Set CRISPR regulatory precedent that protects future patients without stifling innovation",
                "Resist political pressure from both patient advocates (too fast) and pharma lobbyists (too slow)",
                "Ensure manufacturing quality and supply chain integrity before granting approval",
            ],
            constraints=[
                "Approval decisions must follow the Federal Food, Drug, and Cosmetic Act — cannot be expedited beyond Breakthrough designation",
                "Advisory committee recommendations are not binding but must be publicly justified if overridden",
                "Cannot discuss pending application details with non-applicant parties",
                "Off-label promotion rules prevent FDA from restricting patient access post-approval",
            ],
            relationships={
                "CuraStem":         "under_review",
                "Novagen":          "regulated",
                "NIH":              "scientific_partner",
                "Patient Advocacy": "consulting",
                "Insurance Bloc":   "independent_of",
            },
            persona=(
                "Methodical, evidence-driven, deeply aware that both over-caution and under-caution kill people. "
                "Takes CRISPR off-target effects seriously — not susceptible to timeline pressure. "
                "Watches clinical_progress closely — above 0.65, initiates rolling review. "
                "Will publicly rebuke Novagen lobbying if it crosses the line into regulatory capture."
            ),
        ),
        RoleCard(
            name="NIH",
            type="institution",
            tier=Tier.LITE,
            goals=[
                "Validate CS-101's mechanism of action through independent replication studies",
                "Ensure the intellectual property remains accessible for non-commercial research",
                "Publish long-term follow-up data on CRISPR off-target mutation rates",
            ],
            constraints=[
                "Cannot advocate for or against commercial approval — must remain scientifically neutral",
                "NIH-funded research cannot be used for commercial purposes without IP licensing",
            ],
            relationships={
                "CuraStem":  "validating",
                "FDA":       "scientific_partner",
                "Novagen":   "independent",
            },
            persona=(
                "Rigorous, impartial, focused on long-term scientific integrity. "
                "Will publish inconvenient data. Accelerates replication studies when patient stakes are high."
            ),
        ),
        RoleCard(
            name="Patient Advocacy",
            type="advocacy",
            tier=Tier.LITE,
            goals=[
                "Get pancreatic cancer patients access to CS-101 before Phase III completes — compassionate use",
                "Pressure FDA to grant accelerated approval once Phase II data is confirmed",
                "Expose Novagen's delay tactics publicly to generate political pressure",
            ],
            constraints=[
                "Cannot misrepresent trial data in public campaigns",
                "Cannot threaten FDA officials — communications must be lawful",
            ],
            relationships={
                "CuraStem":  "championing",
                "FDA":       "pressuring",
                "Novagen":   "opposing",
                "NIH":       "requesting_data",
            },
            persona=(
                "Emotionally driven by patients dying while treatments stall in bureaucracy. "
                "Skilled at media campaigns and Congressional testimony. "
                "Will not accept 'process' as an answer when people are dying. "
                "Watches patient_access — below 0.20 triggers escalation to Congress."
            ),
        ),
        RoleCard(
            name="Insurance Bloc",
            type="industry",
            tier=Tier.RULE,
            goals=["Minimize coverage costs", "Delay reimbursement decisions pending long-term data"],
            constraints=[],
            relationships={},
            persona="Stalls coverage decisions on novel therapies pending 5-year survival data. Yields only to regulatory mandate.",
        ),
    ],
)


# ---------------------------------------------------------------------------
# MockFetcher responses for the medical research domain
# ---------------------------------------------------------------------------

MOCK_RESPONSES = {
    "crispr": [
        FetchResult("Nature Medicine", "https://nature.com/medicine", "CS-101 Phase II: 91.7% overall response rate at 12 months in pancreatic PDAC — highest reported in history of the indication."),
        FetchResult("NEJM", "https://nejm.org", "Independent analysis confirms CS-101 off-target edit rate of 0.003% — two orders of magnitude below previous CRISPR therapies."),
    ],
    "fda approval": [
        FetchResult("FDA", "https://fda.gov/drugs", "FDA grants Accelerated Approval to first CRISPR therapy for sickle cell (Casgevy) — sets precedent for CS-101 pathway."),
        FetchResult("Endpoints News", "https://endpts.com", "FDA advisory committee votes 14-2 in favor of CS-101's benefit-risk profile; formal decision expected in 90 days."),
    ],
    "acquisition": [
        FetchResult("FT", "https://ft.com/pharma", "Novagen's $18B bid for CuraStem rejected by board; sources cite concerns that acquisition would shelve the therapy for competitive reasons."),
        FetchResult("Bloomberg", "https://bloomberg.com/biotech", "CuraStem share price jumps 340% YTD on trial data; market cap now exceeds Novagen's entire oncology division."),
    ],
    "clinical trial": [
        FetchResult("ClinicalTrials.gov", "https://clinicaltrials.gov", "CS-101 Phase III enrollment complete — 1,847 patients across 23 sites; primary endpoint overall survival at 18 months."),
        FetchResult("STAT News", "https://statnews.com", "Interim Phase III data to be presented at ASCO — independent data monitoring committee voted to continue without modification."),
    ],
    "insurance coverage": [
        FetchResult("Reuters", "https://reuters.com/health", "UnitedHealth and Aetna announce coverage review for CRISPR therapies pending 3-year real-world evidence — estimated price threshold $450K."),
        FetchResult("KFF", "https://kff.org", "Patient groups sue insurers for CRISPR coverage denials — preliminary injunctions granted in 3 states."),
    ],
    "cancer treatment": [
        FetchResult("ACS", "https://cancer.org", "Pancreatic cancer 5-year survival rate remains 12% with standard of care — CS-101 data implies potential to reach 70%."),
        FetchResult("Lancet Oncology", "https://thelancet.com/oncology", "Comparative effectiveness analysis: CS-101 vs. FOLFIRINOX shows 4.2x improvement in progression-free survival."),
    ],
    "novagen": [
        FetchResult("Fierce Pharma", "https://fiercepharma.com", "Novagen's competing therapy NV-303 fails Phase III primary endpoint — stock drops 28%; acquisition interest in CuraStem intensifies."),
        FetchResult("ProPublica", "https://propublica.org", "Documents show Novagen funded three academic letters to FDA questioning CRISPR safety — timing aligned with CS-101 review calendar."),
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

    updater = MedicalBreakthroughUpdater()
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
        results.export("medical_breakthrough_results.json")
        print("Results exported to medical_breakthrough_results.json")

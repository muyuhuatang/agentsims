"""Run without credentials or network access, persisting two ticks in SQLite."""

from __future__ import annotations

import argparse
import json

from agentsims import BaseLLM, RoleCard, Scenario, Simulation, Tier


class OfflineLLM(BaseLLM):
    """A small deterministic backend for learning and smoke checks."""

    async def complete(self, system: str, user: str, model: str) -> str:
        return json.dumps({
            "reasoning": "Offline example: propose a cooperative policy.",
            "actions": [{
                "type": "policy",
                "target": None,
                "content": "Publish a shared resource plan.",
                "intensity": 0.2,
            }],
            "stance_update": {},
        })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="agentsims.db", help="Output SQLite database")
    args = parser.parse_args()
    scenario = Scenario(
        name="Offline cooperation demo",
        ticks=2,
        initial_metrics={"tension_level": 0.3},
        agents=[
            RoleCard(name="Planner", type="institution", tier=Tier.FULL),
            RoleCard(name="Observer", type="institution", tier=Tier.RULE),
        ],
    )
    results = Simulation(scenario, llm=OfflineLLM(), db_path=args.db).run()
    try:
        results.report()
        print(f"Saved {len(results.db_replay())} ticks to {args.db}")
        print(f"Run ID: {results.run_id}")
    finally:
        results.db.close()


if __name__ == "__main__":
    main()

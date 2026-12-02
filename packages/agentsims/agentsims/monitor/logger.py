from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field
from rich.console import Console
from rich.table import Table
from rich import box

from agentsims.core.agent import AgentResponse
from agentsims.core.world import WorldState

console = Console()


class TickRecord(BaseModel):
    tick: int
    world_state: WorldState
    agent_responses: dict[str, AgentResponse]
    token_usage: dict[str, int] = Field(default_factory=dict)  # agent_id → tokens used


class SimLogger(BaseModel):
    records: list[TickRecord] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}

    def record(
        self,
        tick: int,
        state: WorldState,
        responses: dict[str, AgentResponse],
        token_usage: Optional[dict[str, int]] = None,
    ) -> None:
        self.records.append(TickRecord(
            tick=tick,
            world_state=state.model_copy(deep=True),
            agent_responses=responses,
            token_usage=token_usage or {},
        ))

    def print_tick(self, tick: int) -> None:
        record = next((r for r in self.records if r.tick == tick), None)
        if record is None:
            console.print(f"[red]No record for tick {tick}[/red]")
            return

        console.rule(f"[bold cyan]Tick {tick}[/bold cyan]")
        state = record.world_state

        if state.metrics:
            metric_str = "  ".join(f"{k}=[yellow]{v:.2f}[/yellow]" for k, v in state.metrics.items())
            console.print(f"Metrics: {metric_str}")

        table = Table(box=box.SIMPLE, show_header=True, header_style="bold magenta")
        table.add_column("Agent", style="cyan", min_width=18)
        table.add_column("Actions", min_width=60)

        for agent_id, response in record.agent_responses.items():
            entity = state.entities.get(agent_id)
            name = entity.name if entity else agent_id
            action_lines = []
            for a in response.actions:
                target = f" → {a.target}" if a.target else ""
                action_lines.append(f"[{a.type}]{target}: {a.content} (i={a.intensity:.1f})")
            table.add_row(name, "\n".join(action_lines) if action_lines else "[dim]no actions[/dim]")

        console.print(table)

        if state.events:
            console.print("[dim]Events this tick:[/dim]")
            for e in state.events:
                console.print(f"  • {e.content}")

    def report(self) -> None:
        """Print a summary of the full simulation run."""
        if not self.records:
            console.print("[yellow]No simulation data recorded.[/yellow]")
            return

        first = self.records[0]
        last = self.records[-1]
        total_ticks = last.tick - first.tick + 1
        total_actions = sum(
            len(r.actions)
            for rec in self.records
            for r in rec.agent_responses.values()
        )
        total_tokens = sum(
            t for rec in self.records for t in rec.token_usage.values()
        )

        console.rule("[bold green]Simulation Report[/bold green]")
        console.print(f"  Ticks simulated: [cyan]{total_ticks}[/cyan]")
        console.print(f"  Total actions:   [cyan]{total_actions}[/cyan]")
        console.print(f"  Tokens used:     [cyan]{total_tokens:,}[/cyan]")

        final_metrics = last.world_state.metrics
        if final_metrics:
            console.print("\n  Final world metrics:")
            for k, v in final_metrics.items():
                console.print(f"    {k}: [yellow]{v:.3f}[/yellow]")

        console.print("\n  Final entity stances:")
        for entity in last.world_state.entities.values():
            console.print(f"    [cyan]{entity.name}[/cyan] ({entity.status}): {entity.public_stance}")

    def replay(self, start: int = 0, end: Optional[int] = None) -> None:
        """Print tick-by-tick replay."""
        records = [r for r in self.records if r.tick >= start]
        if end is not None:
            records = [r for r in records if r.tick <= end]
        for rec in records:
            self.print_tick(rec.tick)

    def export(self, path: str, fmt: str = "json") -> None:
        p = Path(path)
        if fmt == "json":
            data = [r.model_dump(mode="json") for r in self.records]
            p.write_text(json.dumps(data, indent=2, default=str))
            console.print(f"Exported to [cyan]{path}[/cyan]")
        else:
            raise ValueError(f"Unsupported export format: {fmt}")

"""
SimDatabase — real-time SQLite persistence for AgentSims simulation runs.

Write path (called from harness after each tick):
  db.start_run(run_id, scenario)
  db.write_tick(run_id, tick, world_state, agent_responses, token_usage)
  db.complete_run(run_id, final_metrics)  /  db.fail_run(run_id, error)

Read path (used by website demo API):
  db.list_runs()
  db.get_run(run_id)
  db.get_tick(run_id, tick)
  db.get_actions(run_id, tick)
  db.get_events(run_id, since_tick)
  db.replay(run_id)
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from agentsims.core.agent import AgentResponse
from agentsims.core.world import WorldState
from agentsims.db.schema import SCHEMA_SQL


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SimDatabase:
    """
    Thread-safe SQLite wrapper.

    Each public method acquires self._lock before touching self._conn,
    so concurrent calls from the harness's ThreadPoolExecutor workers
    and reads from the notebook main thread never block each other on
    an open implicit transaction.
    """

    def __init__(self, path: str | Path = "agentsims.db", *, read_only: bool = False) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        # Readers must never initialize schema or mark active simulations stale.
        target = self._path.resolve().as_uri() + "?mode=ro" if read_only else str(self._path)
        # isolation_level=None → autocommit mode; we manage transactions manually
        self._conn = sqlite3.connect(
            target,
            uri=read_only,
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        if not read_only:
            self._apply_schema()
            self._reap_stale_runs()

    @property
    def path(self) -> Path:
        """Location of the SQLite file, as given to the constructor."""
        return self._path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Write path
    # ------------------------------------------------------------------

    def start_run(
        self,
        run_id: str,
        name: str,
        domain: str,
        ticks_total: int,
        agent_configs: list[dict],
        initial_metrics: dict[str, float],
    ) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.execute(
                """
                INSERT INTO simulation_runs
                    (id, name, domain, status, ticks_total, agent_configs, initial_metrics, created_at)
                VALUES (?, ?, ?, 'running', ?, ?, ?, ?)
                """,
                (
                    run_id,
                    name,
                    domain,
                    ticks_total,
                    json.dumps(agent_configs),
                    json.dumps(initial_metrics),
                    _now(),
                ),
            )
            self._conn.execute("COMMIT")

    def write_tick(
        self,
        run_id: str,
        tick: int,
        world_state: WorldState,
        agent_responses: dict[str, AgentResponse],
        agent_names: dict[str, str],
        agent_tiers: dict[str, str],
        token_usage: Optional[dict[str, int]] = None,
    ) -> None:
        token_usage = token_usage or {}
        with self._lock:
            self._conn.execute("BEGIN")

            # 1. Tick world state
            self._conn.execute(
                "INSERT OR REPLACE INTO ticks (run_id, tick, world_state, metrics) VALUES (?, ?, ?, ?)",
                (run_id, tick, world_state.model_dump_json(), json.dumps(world_state.metrics)),
            )

            # 2. Agent actions
            for agent_id, response in agent_responses.items():
                self._conn.execute(
                    """
                    INSERT INTO agent_actions
                        (run_id, tick, agent_id, agent_name, agent_tier,
                         reasoning, actions, stance_update, tokens_used)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        tick,
                        agent_id,
                        agent_names.get(agent_id, agent_id),
                        agent_tiers.get(agent_id, "unknown"),
                        response.reasoning,
                        json.dumps([a.model_dump() for a in response.actions]),
                        json.dumps(response.stance_update),
                        token_usage.get(agent_id, 0),
                    ),
                )

            # 3. World events
            for event in world_state.events:
                self._conn.execute(
                    "INSERT INTO world_events (run_id, tick, event_type, domain, source, content) VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, tick, event.type, event.domain, event.source, event.content),
                )

            # 4. Update run progress
            self._conn.execute(
                "UPDATE simulation_runs SET ticks_completed = ? WHERE id = ?",
                (tick, run_id),
            )

            self._conn.execute("COMMIT")

    def complete_run(self, run_id: str, final_metrics: dict[str, float]) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.execute(
                "UPDATE simulation_runs SET status = 'completed', final_metrics = ?, completed_at = ? WHERE id = ?",
                (json.dumps(final_metrics), _now(), run_id),
            )
            self._conn.execute("COMMIT")

    def write_retrieval_record(self, record: "RetrievalRecord") -> None:  # type: ignore[name-defined]
        """Persist a RetrievalRecord to the retrieval_events table."""
        from agentsims.retriever.engine import RetrievalRecord  # local import avoids circular dep
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.execute(
                """
                INSERT INTO retrieval_events
                    (run_id, tick, agent_id, agent_name, trigger_type, trigger_detail,
                     queries, rationale, injected_events)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.run_id,
                    record.tick,
                    record.agent_id,
                    record.agent_name,
                    record.trigger_type,
                    record.trigger_detail,
                    json.dumps(record.queries),
                    record.rationale,
                    json.dumps([e.model_dump(mode="json") for e in record.injected_events]),
                ),
            )
            self._conn.execute("COMMIT")

    def get_retrieval_events(self, run_id: str, tick: Optional[int] = None) -> list[dict[str, Any]]:
        """Return all retrieval events for a run, optionally filtered by tick."""
        with self._lock:
            if tick is not None:
                rows = self._conn.execute(
                    "SELECT * FROM retrieval_events WHERE run_id = ? AND tick = ? ORDER BY id",
                    (run_id, tick),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM retrieval_events WHERE run_id = ? ORDER BY tick, id",
                    (run_id,),
                ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            for key in ("queries", "injected_events"):
                if d.get(key) and isinstance(d[key], str):
                    try:
                        d[key] = json.loads(d[key])
                    except (json.JSONDecodeError, TypeError):
                        pass
            result.append(d)
        return result

    def fail_run(self, run_id: str, error: str) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.execute(
                "UPDATE simulation_runs SET status = 'failed', final_metrics = ?, completed_at = ? WHERE id = ?",
                (json.dumps({"error": error}), _now(), run_id),
            )
            self._conn.execute("COMMIT")

    # ------------------------------------------------------------------
    # Read path (for website demo API)
    # ------------------------------------------------------------------

    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, name, domain, status, ticks_total, ticks_completed,
                       initial_metrics, final_metrics, created_at, completed_at
                FROM simulation_runs
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM simulation_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_tick(self, run_id: str, tick: int) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ticks WHERE run_id = ? AND tick = ?",
                (run_id, tick),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_ticks(self, run_id: str) -> list[int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT tick FROM ticks WHERE run_id = ? ORDER BY tick", (run_id,)
            ).fetchall()
        return [row["tick"] for row in rows]

    def get_actions(self, run_id: str, tick: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agent_actions WHERE run_id = ? AND tick = ? ORDER BY agent_name",
                (run_id, tick),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_events(self, run_id: str, since_tick: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM world_events WHERE run_id = ? AND tick >= ? ORDER BY tick, id",
                (run_id, since_tick),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def replay(self, run_id: str) -> list[dict[str, Any]]:
        """Return full tick-by-tick sequence with world state + actions + events."""
        run = self.get_run(run_id)
        if not run:
            return []

        with self._lock:
            ticks = self._conn.execute(
                "SELECT tick FROM ticks WHERE run_id = ? ORDER BY tick",
                (run_id,),
            ).fetchall()

        result = []
        for row in ticks:
            t = row["tick"]
            result.append({
                "tick": t,
                "world_state": self.get_tick(run_id, t),
                "actions": self.get_actions(run_id, t),
                "events": [
                    e for e in self.get_events(run_id, t)
                    if e["tick"] == t
                ],
            })
        return result

    def get_run_summary(self, run_id: str) -> dict[str, Any]:
        """Aggregate stats for a completed run."""
        run = self.get_run(run_id)
        if not run:
            return {}

        with self._lock:
            total_actions = self._conn.execute(
                "SELECT COUNT(*) as c FROM agent_actions WHERE run_id = ?", (run_id,)
            ).fetchone()["c"]

            total_tokens = self._conn.execute(
                "SELECT SUM(tokens_used) as s FROM agent_actions WHERE run_id = ?", (run_id,)
            ).fetchone()["s"] or 0

            top_actors = self._conn.execute(
                """
                SELECT agent_name, COUNT(*) as action_count
                FROM agent_actions
                WHERE run_id = ?
                GROUP BY agent_name
                ORDER BY action_count DESC
                LIMIT 5
                """,
                (run_id,),
            ).fetchall()

        return {
            "run": run,
            "total_actions": total_actions,
            "total_tokens": total_tokens,
            "top_actors": [dict(r) for r in top_actors],
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _apply_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)

    def _reap_stale_runs(self) -> None:
        """Mark any run left in 'running' state as 'failed' (process crashed mid-run)."""
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.execute(
                """
                UPDATE simulation_runs
                SET status = 'interrupted',
                    final_metrics = '{"error": "interrupted — process exited before completion"}',
                    completed_at = ?
                WHERE status = 'running'
                """,
                (_now(),),
            )
            self._conn.execute("COMMIT")

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for key in ("world_state", "actions", "stance_update",
                    "agent_configs", "initial_metrics", "final_metrics", "metrics"):
            if key in d and d[key] and isinstance(d[key], str):
                try:
                    d[key] = json.loads(d[key])
                except (json.JSONDecodeError, TypeError):
                    pass
        return d

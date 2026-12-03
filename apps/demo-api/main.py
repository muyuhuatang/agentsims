"""
AgentSims Demo API — FastAPI service that reads from the Skynet SQLite database.

Endpoints:
  GET  /api/runs                       list all runs (paginated)
  GET  /api/runs/{run_id}              run metadata + agent configs
  GET  /api/runs/{run_id}/summary      aggregated stats (actions, tokens, top actors)
  GET  /api/runs/{run_id}/ticks        list of tick numbers stored
  GET  /api/runs/{run_id}/ticks/{tick} world state snapshot at tick
  GET  /api/runs/{run_id}/actions/{tick} all agent actions at tick
  GET  /api/runs/{run_id}/events       all world events (optionally since_tick)
  GET  /api/runs/{run_id}/replay       full tick-by-tick replay

CORS allows local development clients on ports 3000 and 3001.
"""

from __future__ import annotations

import os
import sys
import sqlite3
from pathlib import Path
from typing import Any, Iterator

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

# Resolve agentsims package path relative to project root
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "packages" / "agentsims"))

from agentsims import __version__  # noqa: E402
from agentsims.db.database import SimDatabase  # noqa: E402

DB_PATH = os.environ.get("AGENTSIMS_DB", str(_ROOT / "agentsims.db"))

app = FastAPI(
    title="AgentSims Demo API",
    description="Read-only API over the Skynet simulation database.",
    version=__version__,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


def get_db() -> Iterator[SimDatabase]:
    try:
        db = SimDatabase(path=DB_PATH, read_only=True)
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Simulation database unavailable") from exc
    try:
        yield db
    finally:
        db.close()

# ------------------------------------------------------------------
# Runs
# ------------------------------------------------------------------

@app.get("/api/runs")
def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: SimDatabase = Depends(get_db),
) -> list[dict[str, Any]]:
    runs = db.list_runs(limit=limit, offset=offset)
    return runs


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, db: SimDatabase = Depends(get_db)) -> dict[str, Any]:
    run = db.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.get("/api/runs/{run_id}/summary")
def get_run_summary(run_id: str, db: SimDatabase = Depends(get_db)) -> dict[str, Any]:
    summary = db.get_run_summary(run_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Run not found")
    return summary


# ------------------------------------------------------------------
# Ticks
# ------------------------------------------------------------------

@app.get("/api/runs/{run_id}/ticks")
def list_ticks(run_id: str, db: SimDatabase = Depends(get_db)) -> list[int]:
    ticks = db.list_ticks(run_id)
    if not ticks:
        raise HTTPException(status_code=404, detail="Run not found or no ticks")
    return ticks


@app.get("/api/runs/{run_id}/ticks/{tick}")
def get_tick(run_id: str, tick: int, db: SimDatabase = Depends(get_db)) -> dict[str, Any]:
    data = db.get_tick(run_id, tick)
    if not data:
        raise HTTPException(status_code=404, detail="Tick not found")
    return data


# ------------------------------------------------------------------
# Actions & Events
# ------------------------------------------------------------------

@app.get("/api/runs/{run_id}/actions/{tick}")
def get_actions(run_id: str, tick: int, db: SimDatabase = Depends(get_db)) -> list[dict[str, Any]]:
    actions = db.get_actions(run_id, tick)
    return actions


@app.get("/api/runs/{run_id}/events")
def get_events(
    run_id: str,
    since_tick: int = Query(default=0, ge=0),
    db: SimDatabase = Depends(get_db),
) -> list[dict[str, Any]]:
    events = db.get_events(run_id, since_tick=since_tick)
    return events


# ------------------------------------------------------------------
# Replay
# ------------------------------------------------------------------

@app.get("/api/runs/{run_id}/replay")
def replay(run_id: str, db: SimDatabase = Depends(get_db)) -> list[dict[str, Any]]:
    data = db.replay(run_id)
    if not data:
        raise HTTPException(status_code=404, detail="Run not found or empty")
    return data


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)

"""
SQLite schema for AgentSims persistent storage.

Tables:
  simulation_runs   — one row per simulation run (metadata + status)
  ticks             — one row per tick per run (world state snapshot)
  agent_actions     — one row per agent per tick (response + reasoning)
  world_events      — one row per event per tick (crawler + action events)
"""

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS simulation_runs (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    domain          TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'running',
    ticks_total     INTEGER NOT NULL,
    ticks_completed INTEGER NOT NULL DEFAULT 0,
    agent_configs   TEXT NOT NULL DEFAULT '[]',   -- JSON array of RoleCard dicts
    initial_metrics TEXT NOT NULL DEFAULT '{}',   -- JSON dict
    final_metrics   TEXT,                         -- JSON dict, set on completion
    created_at      TEXT NOT NULL,
    completed_at    TEXT
);

CREATE TABLE IF NOT EXISTS ticks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES simulation_runs(id),
    tick            INTEGER NOT NULL,
    world_state     TEXT NOT NULL,    -- full WorldState as JSON
    metrics         TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(run_id, tick)
);

CREATE TABLE IF NOT EXISTS agent_actions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES simulation_runs(id),
    tick            INTEGER NOT NULL,
    agent_id        TEXT NOT NULL,
    agent_name      TEXT NOT NULL,
    agent_tier      TEXT NOT NULL,
    reasoning       TEXT NOT NULL DEFAULT '',
    actions         TEXT NOT NULL DEFAULT '[]',   -- JSON array of Action dicts
    stance_update   TEXT NOT NULL DEFAULT '{}',   -- JSON dict
    tokens_used     INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS world_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES simulation_runs(id),
    tick            INTEGER NOT NULL,
    event_type      TEXT NOT NULL,
    domain          TEXT NOT NULL,
    source          TEXT NOT NULL,
    content         TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS retrieval_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES simulation_runs(id),
    tick            INTEGER NOT NULL,
    agent_id        TEXT NOT NULL,
    agent_name      TEXT NOT NULL,
    trigger_type    TEXT NOT NULL,    -- 'behavioral_loop' | 'information_gap'
    trigger_detail  TEXT NOT NULL DEFAULT '',
    queries         TEXT NOT NULL DEFAULT '[]',   -- JSON array of query strings
    rationale       TEXT NOT NULL DEFAULT '',
    injected_events TEXT NOT NULL DEFAULT '[]',   -- JSON array of Event dicts
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_ticks_run      ON ticks(run_id, tick);
CREATE INDEX IF NOT EXISTS idx_actions_run    ON agent_actions(run_id, tick);
CREATE INDEX IF NOT EXISTS idx_events_run     ON world_events(run_id, tick);
CREATE INDEX IF NOT EXISTS idx_retrieval_run  ON retrieval_events(run_id, tick);
"""

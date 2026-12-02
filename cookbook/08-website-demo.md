# 08 — Local Demo API

This release includes a FastAPI reader for simulation records. The separately
deployed Next.js website is not part of this source package.

Run these commands from the repository root:

```sh
python -m pip install -e "./packages/agentsims[demo]"
python examples/offline_simulation.py
python -m uvicorn main:app --app-dir apps/demo-api --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/docs> to browse and call the endpoints. The offline
example creates `agentsims.db` in the current directory. Scenario scripts do the
same when launched from the root. Set `AGENTSIMS_DB` in the server process's
environment to use an existing database elsewhere; the API does not load `.env`.

| Endpoint | Result |
|---|---|
| `GET /api/health` | Service health, without a local filesystem path |
| `GET /api/runs` | Runs, with `limit` and `offset` pagination |
| `GET /api/runs/{id}` | Run metadata and role cards |
| `GET /api/runs/{id}/summary` | Recorded actions, tokens, top actors |
| `GET /api/runs/{id}/ticks` | Available tick numbers |
| `GET /api/runs/{id}/ticks/{tick}` | Tick row containing `world_state` |
| `GET /api/runs/{id}/actions/{tick}` | Agent actions and reasoning |
| `GET /api/runs/{id}/events` | Events, optionally filtered by `since_tick` |
| `GET /api/runs/{id}/replay` | Replay records for all ticks |

The API opens SQLite with `mode=ro`, never creates a database or marks an active
run interrupted, and closes its connection after each request. A missing
database returns HTTP 503 on data endpoints. Missing runs or ticks return 404
where applicable; action/event queries can return empty lists.

CORS allows local clients at `http://localhost:3000` and
`http://localhost:3001`. There is no authentication layer; this setup binds to
loopback for local inspection. A public service needs a separately configured
access policy.

## Next steps

- [06 — Skynet DB](06-skynet-db.md) — inspect records directly in Python
- [07 — Replay & Analysis](07-replay-analysis.md) — terminal replay and export

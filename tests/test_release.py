"""Exercise public workflows without credentials or provider calls."""

import asyncio
import importlib.util
import json
import runpy
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentsims import BaseLLM, RoleCard, Scenario, SimDatabase, Simulation, Tier
from agentsims.core.memory import Event
from agentsims.core.updater import BaseWorldUpdater
from agentsims.llm.anthropic import AnthropicLLM
from agentsims.retriever import RetrieverEngine
from agentsims.retriever.fetcher import MockFetcher

ROOT = Path(__file__).resolve().parents[1]


class FakeLLM(BaseLLM):
    async def complete(self, system, user, model):
        if "query formulator" in system:
            return json.dumps({"queries": ["trade policy"], "rationale": "Test context"})
        if "event synthesizer" in system:
            return json.dumps({"events": [{"content": "Fixture policy context", "source": "fixture"}]})
        return json.dumps({
            "reasoning": "Without knowing the trade policy, request context.",
            "actions": [{"type": "policy", "content": "Publish a resource plan", "intensity": 0.2}],
            "stance_update": {},
        })


@pytest.fixture(autouse=True)
def no_provider_clients(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline tests must not create provider clients")

    monkeypatch.setattr(AnthropicLLM, "__init__", forbidden)


def simple_scenario():
    return Scenario(name="Offline test", ticks=2, agents=[
        RoleCard(name="Planner", type="institution", tier=Tier.FULL),
        RoleCard(name="Observer", type="institution", tier=Tier.RULE),
    ])


def test_custom_async_llm_persists_and_replays(tmp_path):
    results = Simulation(simple_scenario(), llm=FakeLLM(),
                         db_path=str(tmp_path / "run.db"), verbose=False).run()
    try:
        assert results.db.get_run(results.run_id)["status"] == "completed"
        assert results.db.list_ticks(results.run_id) == [1, 2]
        assert len(results.db_replay()) == 2
        actions = results.db.get_actions(results.run_id, 1)
        assert len(actions) == 2
        planner = next(a for a in actions if a["agent_name"] == "Planner")
        assert planner["actions"][0]["content"] == "Publish a resource plan"
        output = tmp_path / "export.json"
        results.export(str(output))
        assert json.loads(output.read_text(encoding="utf-8"))
    finally:
        results.db.close()


@pytest.mark.filterwarnings("error:datetime.datetime.utcnow:DeprecationWarning")
def test_retrieval_is_persisted_without_network(tmp_path):
    scenario = simple_scenario()
    scenario.ticks = 4
    retriever = RetrieverEngine(llm=FakeLLM(), fetcher=MockFetcher(), verbose=False)
    results = Simulation(scenario, llm=FakeLLM(), retriever=retriever,
                         db_path=str(tmp_path / "retrieval.db"), verbose=False).run()
    try:
        records = results.db.get_retrieval_events(results.run_id)
        assert records
        assert records[0]["queries"] == ["trade policy"]
        assert records[0]["injected_events"][0]["content"] == "Fixture policy context"
        assert records[0]["injected_events"][0]["timestamp"].endswith("Z")
    finally:
        results.db.close()


def test_event_timestamps_are_utc_aware():
    event = Event(tick=1, type="news", domain="other", source="system", content="Fixture")
    assert event.timestamp.utcoffset() == timedelta(0)


def test_report_names_the_database_it_wrote(tmp_path, capsys):
    path = tmp_path / "custom-name.db"
    results = Simulation(simple_scenario(), llm=FakeLLM(), db_path=str(path), verbose=False).run()
    try:
        capsys.readouterr()
        results.report()
        # Rich wraps long paths at the console width; compare without whitespace.
        output = "".join(capsys.readouterr().out.split())
    finally:
        results.db.close()
    assert "persistedto" + str(path) in output
    assert "persistedtoagentsims.db" not in output


def test_async_entry_point_preserves_asyncio(tmp_path):
    original_run = asyncio.run
    sim = Simulation(simple_scenario(), llm=FakeLLM(),
                     db_path=str(tmp_path / "async.db"), verbose=False)
    try:
        results = asyncio.run(sim.run_async())
        assert results.db.list_ticks(results.run_id) == [1, 2]
        assert asyncio.run is original_run
    finally:
        sim._db.close()


@pytest.mark.parametrize("relative,updater_name", [
    ("geopolitics/us_china_trade.py", None),
    ("markets/global_market_crash.py", "MarketUpdater"),
    ("health/pandemic_outbreak.py", "PandemicUpdater"),
    ("science/medical_breakthrough.py", "MedicalBreakthroughUpdater"),
])
def test_bundled_scenarios(tmp_path, relative, updater_name):
    module = runpy.run_path(str(ROOT / "scenarios" / relative))
    scenario = module["scenario"].model_copy(update={"ticks": 2}, deep=True)
    updater = module[updater_name]() if updater_name else None
    results = Simulation(scenario, llm=FakeLLM(), updater=updater,
                         db_path=str(tmp_path / "scenario.db"), verbose=False).run()
    try:
        assert results.db.get_run(results.run_id)["status"] == "completed"
        assert len(results.db.get_actions(results.run_id, 2)) == len(scenario.agents)
        assert all(a["actions"] for a in results.db.get_actions(results.run_id, 2))
    finally:
        results.db.close()


def test_runtime_error_in_notebook_is_not_retried(tmp_path):
    class FailingUpdater(BaseWorldUpdater):
        calls = 0

        def update(self, state, responses):
            self.calls += 1
            raise RuntimeError("world update failed")

    updater = FailingUpdater()
    sim = Simulation(simple_scenario(), llm=FakeLLM(), updater=updater,
                     db_path=str(tmp_path / "failed.db"), verbose=False)

    async def inside_notebook():
        with pytest.raises(RuntimeError, match="world update failed"):
            sim.run()

    try:
        asyncio.run(inside_notebook())
        assert updater.calls == 1
        assert len(sim._db.list_runs()) == 1
        assert sim._db.list_runs()[0]["status"] == "failed"
    finally:
        sim._db.close()


def test_read_only_database_preserves_active_run(tmp_path):
    path = tmp_path / "space # reader.db"
    writer = SimDatabase(path)
    writer.start_run("active", "Active", "test", 2, [], {})
    try:
        reader = SimDatabase(path, read_only=True)
        try:
            assert reader.get_run("active")["status"] == "running"
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reader.start_run("forbidden", "No", "test", 1, [], {})
        finally:
            reader.close()
        assert writer.get_run("active")["status"] == "running"
    finally:
        writer.close()


def test_read_only_database_does_not_create_missing_file(tmp_path):
    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        SimDatabase(path, read_only=True)
    assert not path.exists()


def load_api(path):
    spec = importlib.util.spec_from_file_location("demo_api", ROOT / "apps/demo-api/main.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    api.DB_PATH = str(path)
    return api


def test_api_reads_completed_and_active_runs(tmp_path):
    path = tmp_path / "api.db"
    results = Simulation(simple_scenario(), llm=FakeLLM(), db_path=str(path), verbose=False).run()
    results.db.start_run("active", "Active", "test", 2, [], {})
    api = load_api(path)
    try:
        with TestClient(api.app) as client:
            assert client.get("/api/health").json() == {"status": "ok"}
            assert len(client.get("/api/runs").json()) == 2
            assert client.get("/api/runs?limit=0").status_code == 422
            assert client.get("/api/runs/active").json()["status"] == "running"
            prefix = f"/api/runs/{results.run_id}"
            assert client.get(prefix + "/ticks").json() == [1, 2]
            assert client.get(prefix + "/summary").json()["total_actions"] == 4
            assert client.get(prefix + "/ticks/1").json()["world_state"]["tick"] == 1
            assert len(client.get(prefix + "/actions/1").json()) == 2
            assert len(client.get(prefix + "/replay").json()) == 2
            assert client.get(prefix + "/events").status_code == 200
            assert client.get(prefix + "/ticks/99").status_code == 404
            assert client.get("/api/runs/missing").status_code == 404
            response = client.get("/api/runs", headers={"Origin": "https://example.invalid"})
            assert "access-control-allow-origin" not in response.headers
        assert results.db.get_run("active")["status"] == "running"
    finally:
        results.db.close()


def test_api_missing_database_returns_503_without_creating_it(tmp_path):
    path = tmp_path / "absent.db"
    api = load_api(path)
    with TestClient(api.app) as client:
        response = client.get("/api/runs")
        assert response.status_code == 503
        assert str(path) not in response.text
    assert not path.exists()


def test_api_closes_reader_on_query_failure(tmp_path, monkeypatch):
    path = tmp_path / "broken.db"
    SimDatabase(path).close()
    api = load_api(path)
    reader = SimDatabase(path, read_only=True)
    monkeypatch.setattr(api, "SimDatabase", lambda **kwargs: reader)

    def fail(*args, **kwargs):
        raise RuntimeError("query failed")

    monkeypatch.setattr(reader, "get_run", fail)
    with TestClient(api.app) as client:
        with pytest.raises(RuntimeError, match="query failed"):
            client.get("/api/runs/any")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        reader.list_runs()


@pytest.mark.parametrize("notebook", sorted((ROOT / "notebooks").glob("*.ipynb")),
                         ids=lambda p: p.stem)
def test_notebook_cells_offline(tmp_path, monkeypatch, notebook):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import agentsims
    import agentsims.retriever

    # Execute all cells against fake providers in a disposable project root.
    (tmp_path / "packages/agentsims").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    opened = []

    def offline_simulation(scenario, **kwargs):
        kwargs.update(llm=FakeLLM(), db_path=str(tmp_path / "notebook.db"), verbose=False)
        sim = Simulation(scenario, **kwargs)
        opened.append(sim._db)
        return sim

    def offline_retriever(**kwargs):
        kwargs.update(llm=FakeLLM(), verbose=False)
        return RetrieverEngine(**kwargs)

    monkeypatch.setattr(agentsims, "Simulation", offline_simulation)
    monkeypatch.setattr(agentsims.retriever, "RetrieverEngine", offline_retriever)
    namespace = {"__name__": "__main__"}
    data = json.loads(notebook.read_text(encoding="utf-8"))
    try:
        for index, cell in enumerate(data["cells"]):
            if cell["cell_type"] != "code":
                continue
            assert cell["outputs"] == []
            assert cell["execution_count"] is None
            exec(compile("".join(cell["source"]), f"{notebook.name}:cell-{index}", "exec"), namespace)
        results = namespace["results"]
        assert results.db.get_run(results.run_id)["status"] == "completed"
        assert len(results.db_replay()) == namespace["scenario"].ticks
    finally:
        for db in opened:
            db.close()
        plt.close("all")

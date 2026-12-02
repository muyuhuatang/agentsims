"""
AgentSims — time-stepped multi-agent simulation engine powered by LLMs.

Quickstart:
    from agentsims import Simulation, RoleCard, Scenario

    scenario = Scenario(
        name="US-China Trade War",
        domain="geopolitics",
        agents=[
            RoleCard(name="United States", type="country", goals=["protect domestic industry"]),
            RoleCard(name="China", type="country", goals=["expand export markets"]),
            RoleCard(name="WTO", type="institution", goals=["mediate disputes"]),
        ],
        ticks=10,
    )
    sim = Simulation(scenario)
    results = sim.run()
    results.report()
"""

from agentsims.core.agent import Action, Agent, AgentContext, AgentResponse, RoleCard, Tier
from agentsims.core.harness import Scenario, Simulation, SimulationResults
from agentsims.core.memory import Belief, Event, GlobalEventLog, MemoryStore
from agentsims.core.updater import BaseWorldUpdater, DefaultWorldUpdater
from agentsims.core.world import Entity, WorldState
from agentsims.crawlers.base import BaseCrawler
from agentsims.crawlers.mock import MockCrawler
from agentsims.llm.base import BaseLLM
from agentsims.llm.anthropic import AnthropicLLM
from agentsims.monitor.logger import SimLogger, TickRecord
from agentsims.db.database import SimDatabase
from agentsims.retriever.engine import RetrieverEngine
from agentsims.retriever.fetcher import BaseWebFetcher, MockFetcher, DuckDuckGoFetcher, TavilyFetcher
from agentsims.retriever.detector import LoopDetector, InfoGapDetector

__version__ = "0.1.0"
__all__ = [
    # Core
    "Simulation",
    "Scenario",
    "SimulationResults",
    "RoleCard",
    "Tier",
    "Agent",
    "AgentContext",
    "AgentResponse",
    "Action",
    # World
    "WorldState",
    "Entity",
    # Memory
    "MemoryStore",
    "Belief",
    "Event",
    "GlobalEventLog",
    # Updater
    "BaseWorldUpdater",
    "DefaultWorldUpdater",
    # LLM
    "BaseLLM",
    "AnthropicLLM",
    # Crawlers
    "BaseCrawler",
    "MockCrawler",
    # Monitor
    "SimLogger",
    "TickRecord",
    # Database
    "SimDatabase",
    # Retriever
    "RetrieverEngine",
    "BaseWebFetcher",
    "MockFetcher",
    "DuckDuckGoFetcher",
    "TavilyFetcher",
    "LoopDetector",
    "InfoGapDetector",
]

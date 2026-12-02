"""
AgentSims Adaptive Retrieval Engine.

Detects when agents are stuck in behavioral loops or lacking real-time information,
then automatically retrieves and injects relevant context before the next tick.

Usage:
    from agentsims.retriever import RetrieverEngine
    from agentsims.retriever.fetcher import DuckDuckGoFetcher, TavilyFetcher, MockFetcher

    sim = Simulation(scenario, retriever=RetrieverEngine())
"""

from agentsims.retriever.engine import RetrieverEngine
from agentsims.retriever.detector import LoopDetector, InfoGapDetector, LoopSignal, InfoGapSignal
from agentsims.retriever.fetcher import BaseWebFetcher, MockFetcher, DuckDuckGoFetcher, TavilyFetcher

__all__ = [
    "RetrieverEngine",
    "LoopDetector",
    "InfoGapDetector",
    "LoopSignal",
    "InfoGapSignal",
    "BaseWebFetcher",
    "MockFetcher",
    "DuckDuckGoFetcher",
    "TavilyFetcher",
]

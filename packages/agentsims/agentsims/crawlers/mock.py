from __future__ import annotations

import random

from agentsims.core.memory import Event
from agentsims.crawlers.base import BaseCrawler


# Canned events injected at specific ticks for the default mock scenario.
# Keys are tick numbers; values are lists of event dicts.
GEOPOLITICS_EVENTS: dict[int, list[dict]] = {
    1: [{"content": "International trade talks stall as both sides cite red lines.", "domain": "geopolitics"}],
    3: [{"content": "New tariff proposal tabled by the larger economy triggers market jitters.", "domain": "economics"}],
    5: [{"content": "Diplomatic envoys exchange letters; tone described as 'constructive but firm'.", "domain": "geopolitics"}],
    8: [{"content": "WTO convenes emergency session to review escalating trade measures.", "domain": "geopolitics"}],
    10: [{"content": "Equity markets drop 2% on fears of prolonged trade conflict.", "domain": "economics"}],
    15: [{"content": "Bilateral meeting announced for next month; both sides signal openness to compromise.", "domain": "geopolitics"}],
}

MARKETS_EVENTS: dict[int, list[dict]] = {
    1: [{"content": "Fed holds rates steady; inflation expectations remain elevated.", "domain": "economics"}],
    4: [{"content": "Tech sector rally lifts indices 1.5%.", "domain": "economics"}],
    7: [{"content": "Oil prices spike on supply disruption news.", "domain": "economics"}],
    12: [{"content": "Retail sales data disappoints, recession concerns resurface.", "domain": "economics"}],
}

DOMAIN_EVENTS = {
    "geopolitics": GEOPOLITICS_EVENTS,
    "markets": MARKETS_EVENTS,
}


class MockCrawler(BaseCrawler):
    """
    Returns scripted events at predefined ticks plus occasional random noise.
    Useful for testing and demos without needing external API keys.
    """

    def __init__(self, domain: str = "geopolitics", noise_probability: float = 0.1) -> None:
        self._domain = domain
        self._noise_prob = noise_probability
        self._delivered: set[int] = set()

    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        events: list[Event] = []
        event_map = DOMAIN_EVENTS.get(domain, DOMAIN_EVENTS["geopolitics"])

        # Deliver scripted events for the current tick
        if since_tick not in self._delivered and since_tick in event_map:
            for e in event_map[since_tick]:
                events.append(Event(
                    tick=since_tick,
                    type="news",
                    domain=e["domain"],
                    source="crawler",
                    content=e["content"],
                ))
            self._delivered.add(since_tick)

        # Optional noise event
        if random.random() < self._noise_prob:
            events.append(Event(
                tick=since_tick,
                type="news",
                domain=domain,
                source="crawler",
                content=f"Minor {domain} development noted by analysts at tick {since_tick}.",
            ))

        return events

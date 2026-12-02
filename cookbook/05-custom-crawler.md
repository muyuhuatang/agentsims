# 05 — Custom Crawler

How to replace the MockCrawler with real data sources: GDELT, NewsAPI, Yahoo Finance, or anything else.

## How crawlers work

At the start of each tick, the harness calls `crawler.fetch(domain, tick)`. It returns a list of `Event` objects that get injected into the `GlobalEventLog` and each agent's short-term memory before any agent runs.

Agents see crawler events in their prompt under `=== RECENT GLOBAL EVENTS ===`.

## The BaseCrawler interface

```python
from agentsims.crawlers.base import BaseCrawler
from agentsims.core.memory import Event

class BaseCrawler:
    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        """Return events relevant to `domain` since `since_tick`."""
        raise NotImplementedError
```

You must implement `fetch()`. It is called with `await`, so it can be async (network I/O) or sync (wrapped automatically).

## The MockCrawler (reference)

The built-in `MockCrawler` fires scripted events at predefined ticks. Useful for reproducible testing:

```python
from agentsims.crawlers.mock import MockCrawler

# Default mock events for the geopolitics domain fire at ticks 1, 3, 5, 8, 10, 15
crawler = MockCrawler(domain="geopolitics")
sim = Simulation(scenario, crawler=crawler)
```

## NewsAPI crawler

```python
import httpx
from agentsims.crawlers.base import BaseCrawler
from agentsims.core.memory import Event

class NewsAPICrawler(BaseCrawler):
    BASE = "https://newsapi.org/v2/everything"

    def __init__(self, api_key: str, query: str, max_per_tick: int = 3):
        self.api_key = api_key
        self.query = query
        self.max_per_tick = max_per_tick

    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        async with httpx.AsyncClient() as client:
            resp = await client.get(self.BASE, params={
                "q": self.query,
                "sortBy": "publishedAt",
                "pageSize": self.max_per_tick,
                "apiKey": self.api_key,
            })
        articles = resp.json().get("articles", [])
        events = []
        for art in articles:
            events.append(Event(
                tick=since_tick,
                type="news",
                domain=domain,
                source=art.get("source", {}).get("name", "NewsAPI"),
                content=art.get("title", "") + " — " + (art.get("description") or ""),
            ))
        return events

# Usage
crawler = NewsAPICrawler(
    api_key=os.environ["NEWSAPI_KEY"],
    query="US China trade tariffs",
)
sim = Simulation(scenario, crawler=crawler)
```

## GDELT crawler

GDELT exposes a free API at `https://api.gdeltproject.org/api/v2/doc/doc`:

```python
class GDELTCrawler(BaseCrawler):
    ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(self, query: str, max_per_tick: int = 5):
        self.query = query
        self.max_per_tick = max_per_tick

    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(self.ENDPOINT, params={
                "query": self.query,
                "mode": "ArtList",
                "maxrecords": self.max_per_tick,
                "format": "json",
            })
        data = resp.json()
        articles = data.get("articles", [])
        return [
            Event(
                tick=since_tick,
                type="news",
                domain=domain,
                source="GDELT",
                content=art.get("title", art.get("url", "No title")),
            )
            for art in articles
        ]
```

## Yahoo Finance crawler (market data)

```python
import yfinance as yf

class YahooFinanceCrawler(BaseCrawler):
    def __init__(self, tickers: list[str]):
        self.tickers = tickers

    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        events = []
        for ticker in self.tickers:
            info = yf.Ticker(ticker).fast_info
            pct = (info.last_price - info.previous_close) / info.previous_close * 100
            direction = "up" if pct >= 0 else "down"
            events.append(Event(
                tick=since_tick,
                type="market",
                domain=domain,
                source="Yahoo Finance",
                content=f"{ticker} is {direction} {abs(pct):.1f}% at ${info.last_price:.2f}",
            ))
        return events

crawler = YahooFinanceCrawler(tickers=["SPY", "FXI", "EEM"])
```

## Combining crawlers

Chain multiple sources with a composite crawler:

```python
class CompositeCrawler(BaseCrawler):
    def __init__(self, crawlers: list[BaseCrawler]):
        self._crawlers = crawlers

    async def fetch(self, domain: str, since_tick: int) -> list[Event]:
        import asyncio
        results = await asyncio.gather(
            *[c.fetch(domain, since_tick) for c in self._crawlers],
            return_exceptions=True,
        )
        events = []
        for r in results:
            if isinstance(r, list):
                events.extend(r)
        return events

crawler = CompositeCrawler([
    NewsAPICrawler(api_key=..., query="trade war"),
    GDELTCrawler(query="US China tariffs"),
    YahooFinanceCrawler(tickers=["SPY"]),
])
```

## Relevance filtering

Crawlers can return many events per tick. The `GlobalEventLog.query()` filters by keyword and `top_k` before injecting into agent prompts — but filtering at the crawler level keeps the event log clean:

```python
async def fetch(self, domain: str, since_tick: int) -> list[Event]:
    raw = await self._fetch_raw()
    # Keep only articles containing domain-relevant keywords
    keywords = {"trade", "tariff", "sanction", "export", "import", "WTO"}
    return [
        e for e in raw
        if any(kw in e.content.lower() for kw in keywords)
    ][:5]  # max 5 per tick
```

## Rate limiting and error handling

Network calls can fail. Crawlers should fail silently so they don't crash ticks:

```python
async def fetch(self, domain: str, since_tick: int) -> list[Event]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(self.ENDPOINT, ...)
            resp.raise_for_status()
            return self._parse(resp.json(), since_tick, domain)
    except Exception:
        return []  # fail silently; the simulation continues without crawler events
```

## Next steps

- [04 — World Updater](04-world-updater.md) — how crawler events affect world metrics
- [06 — Skynet DB](06-skynet-db.md) — query all crawler events after a run

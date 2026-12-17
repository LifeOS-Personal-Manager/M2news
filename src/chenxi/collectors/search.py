"""Search adapters and a shared per-run request budget."""

import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urlsplit

from ..models import CollectedItem, Source, item, parse_date, valid_url
from ..normalize import domain_level
from .web import Client

log = logging.getLogger(__name__)


@dataclass
class Budget:
    maximum: int = 60
    used: int = 0

    def reserve(self) -> bool:
        """Charge before dispatch so failed requests count too."""
        if self.used >= self.maximum:
            log.warning("Search call limit reached (%d)", self.maximum)
            return False
        self.used += 1
        return True


class SearchProvider(ABC):
    path: tuple[str, ...]
    fields: tuple[str, str, str, str]
    key_name: str

    def __init__(
        self, source: Source, client: Client, levels: dict[str, str], budget: Budget
    ) -> None:
        self.source = source
        self.client = client
        self.levels = levels
        self.budget = budget

    @abstractmethod
    def _request(self, query: str, since: datetime, limit: int, key: str) -> dict:
        pass

    def search(self, query: str, since: datetime, limit: int) -> list[CollectedItem]:
        """Fetch one page, ignoring malformed hits and known stale dates."""
        key = os.getenv(self.key_name)
        if not key:
            log.warning("Skipping %s: missing credentials", self.source.id)
            return []
        if limit <= 0 or not self.budget.reserve():
            return []
        rows = self._request(query, since, limit, key)
        for part in self.path:
            if not isinstance(rows, dict):
                return []
            rows = rows.get(part)
        if not isinstance(rows, list):
            return []
        items = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            title, link, summary, stamp = (row.get(k) for k in self.fields)
            if not isinstance(title, str) or not title.strip() or not valid_url(link):
                continue
            dt = parse_date(stamp)
            if dt and dt < since:
                continue
            host = urlsplit(link).hostname
            source = replace(
                self.source, name=host, level=domain_level(link, self.levels)
            )
            if self.source.id == "bocha" and not summary:
                summary = row.get("snippet")
            summary = summary if isinstance(summary, str) else ""
            items.append(item(source, title, link, stamp, summary))
            if len(items) >= limit:
                break
        return items


class Tavily(SearchProvider):
    # https://docs.tavily.com/documentation/api-reference/endpoint/search
    key_name = "TAVILY_API_KEY"
    path = ("results",)
    fields = ("title", "url", "content", "published_date")

    def _request(self, query: str, since: datetime, limit: int, key: str) -> dict:
        return self.client.request(
            self.source.url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "query": query,
                "max_results": limit,
                "start_date": since.date().isoformat(),
                "include_published_date": True,
            },
        ).json()


class Brave(SearchProvider):
    # https://api-dashboard.search.brave.com/documentation/services/web-search
    key_name = "BRAVE_API_KEY"
    path = ("web", "results")
    fields = ("title", "url", "description", "page_age")

    def _request(self, query: str, since: datetime, limit: int, key: str) -> dict:
        today = datetime.now(since.tzinfo).date()
        return self.client.request(
            self.source.url,
            headers={"X-Subscription-Token": key},
            params={
                "q": query,
                "count": limit,
                "freshness": f"{since.date()}to{today}",
            },
        ).json()


class Serper(SearchProvider):
    # https://serper.dev/playground
    key_name = "SERPER_API_KEY"
    path = ("organic",)
    fields = ("title", "link", "snippet", "date")

    def _request(self, query: str, since: datetime, limit: int, key: str) -> dict:
        return self.client.request(
            self.source.url,
            headers={"X-API-KEY": key},
            json={"q": f"{query} after:{since.date()}", "num": limit},
        ).json()


class Bocha(SearchProvider):
    # https://open.bochaai.com/ (Web Search API)
    key_name = "BOCHA_API_KEY"
    path = ("data", "webPages", "value")
    fields = ("name", "url", "summary", "datePublished")

    def _request(self, query: str, since: datetime, limit: int, key: str) -> dict:
        today = datetime.now(since.tzinfo).date()
        return self.client.request(
            self.source.url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "query": query,
                "count": limit,
                "summary": True,
                "freshness": f"{since.date()}..{today}",
            },
        ).json()


PROVIDERS = {"tavily": Tavily, "brave": Brave, "serper": Serper, "bocha": Bocha}

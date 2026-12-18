"""Shared, rate-limited HTTP access and feed/list parsing."""

import re
import time
from urllib.parse import urljoin, urlsplit

import feedparser
import requests
from bs4 import BeautifulSoup

from src.collector.html_collector import _nearby_summary
from src.collector.robots_checker import RobotsChecker
from src.collector.rss_collector import _entry_published_at, _strip_html

from ..models import CollectedItem, Source, item, valid_url


class RobotsDenied(Exception):
    """Disallowed or unavailable robots policy."""


class Client:
    def __init__(self) -> None:
        self.agent = (
            "ChenxiCollector/1.0 (+https://github.com/LifeOS-Personal-Manager/M2news)"
        )
        self.robots = RobotsChecker(self.agent, timeout=10)
        self.last: dict[str, float] = {}
        self.status: int | None = None

    def request(
        self,
        url: str,
        *,
        headers: dict | None = None,
        check_robots: bool = True,
        timeout: float = 10,
        **kwargs: object,
    ) -> requests.Response:
        """Check every target and never redirect authenticated requests.

        ``check_robots=False`` is only for documented official APIs, which are
        published for programmatic access; rate limits still apply.
        """
        self.status = None
        for _ in range(5):
            if check_robots and not self.robots.can_fetch(url):
                raise RobotsDenied
            host = urlsplit(url).hostname
            policy = self.robots.crawl_delay(url) if check_robots else None
            delay = max(1.0, policy or 0)
            for attempt in range(1 if headers else 3):
                wait = self.last.get(host, time.monotonic()) + delay - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                try:
                    response = requests.request(
                        "POST" if "json" in kwargs else "GET",
                        url,
                        timeout=timeout,
                        allow_redirects=False,
                        headers={"User-Agent": self.agent, **(headers or {})},
                        **kwargs,
                    )
                except (requests.ConnectTimeout, requests.ConnectionError):
                    # Unreachable hosts (e.g. regional blocking) will not recover
                    # within one run; retrying only burns the time budget.
                    raise
                except requests.Timeout:
                    if headers or attempt >= 1:
                        raise
                    delay *= 2
                    continue
                finally:
                    self.last[host] = time.monotonic()
                self.status = response.status_code
                if response.is_redirect and not headers:
                    url = urljoin(url, response.headers["Location"])
                    if not valid_url(url):
                        raise ValueError("Invalid redirect")
                    kwargs.pop("params", None)
                    break
                if 300 <= response.status_code < 400:
                    raise requests.HTTPError("Unexpected redirect")
                transient = response.status_code in (502, 503, 504)
                if transient and not headers and attempt < 2:
                    if "Retry-After" not in response.headers:
                        delay *= 2
                        continue
                response.raise_for_status()
                return response
        raise requests.TooManyRedirects


def collect_web(source: Source, client: Client) -> list[CollectedItem]:
    """Parse RSS, Atom, RSSHub or static article lists without fetching articles."""
    response = client.request(source.url)
    result = []
    if source.type != "html":
        feed = feedparser.parse(response.content)
        if not feed.entries and not feed.version:
            raise ValueError("Invalid feed")
        for entry in feed.entries:
            title = _strip_html(entry.get("title", ""))
            link = entry.get("link")
            if title and valid_url(link):
                result.append(
                    item(
                        source,
                        title,
                        link,
                        _entry_published_at(entry),
                        _strip_html(entry.get("summary", "")),
                    )
                )
        return result

    soup = BeautifulSoup(response.content, "html.parser")
    if soup.select_one("input[type=password], #captcha, #challenge-form"):
        raise ValueError("Gated page")
    seen = set()
    for anchor in soup.select("a[href]"):
        href = anchor["href"].strip()
        title = anchor.get_text(" ", strip=True)
        if not href or href.startswith("#") or anchor.find_parent(["nav", "footer"]):
            continue
        link = urljoin(response.url, href)
        if not valid_url(link) or link in seen or len(title) < 6:
            continue
        seen.add(link)
        summary = _nearby_summary(anchor)
        stamp = anchor.find_parent(["li", "article", "tr"]) or anchor.parent
        tag = stamp.find("time")
        match = re.search(r"\b\d{4}[-/]\d{2}[-/]\d{2}\b", summary)
        date = match[0].replace("/", "-") if match else None
        if tag:
            date = tag.get("datetime") or tag.get_text(strip=True)
        result.append(item(source, title, link, date, summary))
    return result

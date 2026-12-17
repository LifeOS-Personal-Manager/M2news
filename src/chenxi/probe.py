"""Probe enabled sources using their normal parsers and access policies."""

import os
from datetime import datetime, timedelta

from .collect import load_config
from .collectors.api import APIS
from .collectors.search import PROVIDERS, Budget
from .collectors.web import Client, RobotsDenied, collect_web
from .models import BEIJING, Source, parse_date


def probe(
    source: Source,
    client: Client,
    terms: list[str],
    now: datetime,
    budget: Budget,
) -> tuple:
    """Report the final HTTP status, parsed count, newest timestamp and policy."""
    client.status = None
    since = now - timedelta(hours=48)
    try:
        if source.type == "api":
            rows = APIS[source.id](source, client, terms, since, now)
        elif source.type == "search":
            enabled = os.getenv("CHENXI_SEARCH_PROVIDERS", "").lower().split(",")
            if source.id not in {p.strip() for p in enabled}:
                return source.id, "disabled", 0, "-", False
            provider = PROVIDERS[source.id](source, client, {}, budget)
            rows = provider.search(terms[0], since, 5)
        else:
            rows = collect_web(source, client)
        dates = [parse_date(row.published_at) for row in rows if row.published_at]
        latest = max(dates).isoformat() if dates else "-"
        return source.id, client.status or "skipped", len(rows), latest, False
    except RobotsDenied:
        return source.id, "-", 0, "-", True
    except Exception as exc:
        return source.id, client.status or "-", 0, type(exc).__name__, False


def main() -> None:
    """Print a tab-separated diagnostic table without persisting responses."""
    now = datetime.now(BEIJING)
    sources, queries, _ = load_config(now.date())
    client = Client()
    limit = os.getenv("CHENXI_SEARCH_MAX_CALLS", "60")
    budget = Budget(int(limit) if limit.isdecimal() else 0)
    print("id", "HTTP", "count", "latest", "robots_denied", sep="\t")
    for source in sources:
        if source.enabled:
            print(
                *probe(source, client, queries["7"] + queries["8"], now, budget),
                sep="\t",
                flush=True,
            )


if __name__ == "__main__":
    main()

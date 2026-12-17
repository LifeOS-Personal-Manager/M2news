"""Provenance, time filtering and duplicate handling."""

from datetime import datetime
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from .models import LEVELS, CollectedItem, parse_date


def domain_level(url: str, levels: dict[str, str]) -> str:
    """Match the most specific domain, respecting label boundaries."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    while host:
        if host in levels:
            return levels[host]
        host = host.partition(".")[2]
    return "二手"


def normalize(
    items: list[CollectedItem], since: datetime, until: datetime
) -> list[CollectedItem]:
    """Filter first so an expired higher-ranked duplicate cannot hide fresh news."""
    kept: list[CollectedItem] = []
    urls: dict[str, CollectedItem] = {}
    titles: list[tuple[str, CollectedItem]] = []
    for row in sorted(items, key=lambda i: LEVELS.index(i.level)):
        dt = parse_date(row.published_at)
        if dt and not since <= dt <= until:
            continue
        title = "".join(row.title.casefold().split())
        match = urls.get(row.url)
        if match is None:
            matcher = SequenceMatcher(None, "", title, autojunk=False)
            for previous, candidate in titles:
                matcher.set_seq1(previous)
                if (
                    matcher.real_quick_ratio() >= 0.85
                    and matcher.quick_ratio() >= 0.85
                    and matcher.ratio() >= 0.85
                ):
                    match = candidate
                    break
        if match is None:
            match = row
            kept.append(row)
        else:
            match.boards = list(dict.fromkeys(match.boards + row.boards))
            for name in [row.source_name, *row.also_reported_by]:
                if name != match.source_name and name not in match.also_reported_by:
                    match.also_reported_by.append(name)
        urls[row.url] = match
        titles.append((title, match))
    return kept

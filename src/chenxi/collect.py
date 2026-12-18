"""Run the three collection layers or print an offline plan."""

import argparse
import json
import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from .collectors.api import APIS
from .collectors.search import PROVIDERS, Budget
from .collectors.web import Client, collect_web
from .models import BEIJING, LEVELS, Source
from .normalize import normalize

CONFIG = Path(__file__).resolve().parents[2] / "config"
log = logging.getLogger(__name__)


def load_config(day: date) -> tuple[list[Source], dict[str, list[str]], dict[str, str]]:
    """Validate local configuration and expand the requested calendar date."""

    def read(name: str) -> dict:
        return json.loads((CONFIG / f"{name}.json").read_text(encoding="utf-8"))

    sources = [Source(**row) for row in read("chenxi_sources")["sources"]]
    queries = read("chenxi_queries")
    levels = read("source_levels")
    if len({s.id for s in sources}) != len(sources):
        raise ValueError("Duplicate source id")
    if any(b not in queries for s in sources for b in s.boards):
        raise ValueError("Unrecognized board")
    if any(level not in LEVELS for level in levels.values()):
        raise ValueError("Unrecognized domain level")
    for board, terms in queries.items():
        if not isinstance(terms, list) or not all(
            isinstance(term, str) and term.strip() for term in terms
        ):
            raise ValueError(f"Invalid terms for {board}")
        queries[board] = [t.replace("{date}", day.isoformat()) for t in terms]
    return sources, queries, levels


def window(
    day: date, mode: str, hours: int, now: datetime
) -> tuple[datetime, datetime]:
    """End historical runs at the end of the requested Beijing day."""
    end = now if day == now.date() else datetime.combine(day, time.max, BEIJING)
    start = end - timedelta(hours=hours)
    if mode == "evening":
        start = datetime.combine(day, time(6), BEIJING)
    return start, end


def search_plan(queries: dict[str, list[str]]) -> list[tuple[str, str]]:
    """Cycle across boards before issuing a second query for any one board."""
    return [
        (board, terms[i])
        for i in range(max(map(len, queries.values()), default=0))
        for board, terms in queries.items()
        if i < len(terms)
    ]


def run(
    sources: list[Source],
    queries: dict[str, list[str]],
    levels: dict[str, str],
    since: datetime,
    until: datetime,
    mode: str,
    client: Client,
) -> dict:
    """Collect independent sources and retain sanitized failure diagnostics."""
    rows = []
    failures = []
    providers = []
    selected = {
        name.strip()
        for name in os.getenv("CHENXI_SEARCH_PROVIDERS", "").lower().split(",")
    }
    try:
        budget = Budget(int(os.getenv("CHENXI_SEARCH_MAX_CALLS", "60")))
    except ValueError:
        log.warning("Invalid search budget, skipping searches")
        budget = Budget(0)
    terms = list(dict.fromkeys(queries["7"] + queries["8"]))
    fetchable: dict[str, list[Source]] = {}
    for source in sources:
        if not source.enabled:
            continue
        if source.type == "search":
            if source.id not in selected:
                continue
            adapter = PROVIDERS[source.id]
            if not os.getenv(adapter.key_name):
                log.warning("Skipping %s: missing credentials", source.id)
                continue
            providers.append(adapter(source, client, levels, budget))
        else:
            host = urlsplit(source.url).hostname or source.id
            fetchable.setdefault(host, []).append(source)

    deadline = monotonic() + float(os.getenv("CHENXI_COLLECT_DEADLINE") or "900")

    def fetch_group(group: list[Source]) -> tuple[list, list]:
        # One client per host group keeps per-domain delays while hosts run in parallel.
        own = Client() if isinstance(client, Client) else client
        got, bad = [], []
        for source in group:
            if monotonic() > deadline:
                bad.append({"source_id": source.id, "error": "Deadline"})
                continue
            started = monotonic()
            try:
                if source.type == "api":
                    rows_ = APIS[source.id](source, own, terms, since, until)
                else:
                    rows_ = collect_web(source, own)
                got.extend(rows_)
                log.info(
                    "source %s: %d rows in %.0fs",
                    source.id,
                    len(rows_),
                    monotonic() - started,
                )
            except Exception as exc:
                bad.append({"source_id": source.id, "error": type(exc).__name__})
                log.warning(
                    "source %s failed in %.0fs: %s",
                    source.id,
                    monotonic() - started,
                    type(exc).__name__,
                )
        return got, bad

    workers = max(1, int(os.getenv("CHENXI_WORKERS", "8") or 1))
    groups = list(fetchable.values())
    if workers == 1 or not isinstance(client, Client):
        results = [fetch_group(g) for g in groups]
    else:
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(fetch_group, groups))
    for got, bad in results:
        rows.extend(got)
        failures.extend(bad)

    for board, query in search_plan(queries):
        if not providers:
            break
        if budget.used >= budget.maximum:
            log.warning("Search call limit reached (%d)", budget.maximum)
            break
        for provider in providers:
            if board not in provider.source.boards:
                continue
            if budget.used >= budget.maximum:
                log.warning("Search call limit reached (%d)", budget.maximum)
                break
            try:
                for result in provider.search(query, since, 10):
                    rows.append(replace(result, boards=[board]))
            except Exception as exc:
                failures.append(
                    {
                        "source_id": provider.source.id,
                        "board": board,
                        "error": type(exc).__name__,
                    }
                )
    items = normalize(rows, since, until)
    return {
        "date": until.date().isoformat(),
        "mode": mode,
        "generated_at": datetime.now(BEIJING).isoformat(),
        "stats": {
            "by_layer": Counter(i.layer for i in items),
            "by_level": Counter(i.level for i in items),
            "by_board": Counter(b for i in items for b in i.boards),
            "total": len(items),
            "failures": len(failures),
        },
        "items": [asdict(i) for i in items],
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> None:
    """Print a dry run or write collected.json for the specified day."""
    now = datetime.now(BEIJING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=now.date())
    parser.add_argument("--mode", choices=["full", "evening"], default="full")
    parser.add_argument("--window-hours", type=int, default=48)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--only-layers", default="L1,L2,L3")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    layers = {s.strip() for s in args.only_layers.split(",")}
    if layers - {"L1", "L2", "L3"} or args.window_hours <= 0:
        parser.error("Expected L1,L2,L3 subset and positive window hours")
    since, until = window(args.date, args.mode, args.window_hours, now)
    sources, queries, levels = load_config(args.date)
    sources = [s for s in sources if s.enabled and s.layer in layers]
    if args.dry_run:
        print(f"{args.date} {args.mode} {since} -> {until}")
        for source in sources:
            print(source.layer, source.id, source.name, source.url)
        if "L1" in layers or "L2" in layers:
            for board, terms in queries.items():
                if terms and ("L2" in layers or board in ("7", "8")):
                    print(board, " | ".join(terms))
        return
    data = run(sources, queries, levels, since, until, args.mode, Client())
    out = args.out or Path("data/chenxi") / args.date.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    (out / "collected.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()

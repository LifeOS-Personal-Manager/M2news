"""Offline checks for the Chenxi pipeline."""

import json
from pathlib import Path
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from src.chenxi import collect
from src.chenxi.collectors.api import preprints, pubmed, trials
from src.chenxi.collectors.search import PROVIDERS, Budget
from src.chenxi.collectors.web import Client
from src.chenxi.models import BEIJING, item
from src.chenxi.normalize import domain_level, normalize
from src.chenxi.probe import probe

NOW = datetime(2026, 12, 17, 19, tzinfo=BEIJING)
START = NOW - timedelta(hours=48)
SOURCES, QUERIES, LEVELS = collect.load_config(NOW.date())
BY_ID = {s.id: s for s in SOURCES}
URL = "https://www.fda.gov/news/1"


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail on any unmocked connection, including robots requests."""

    def block(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network call")

    monkeypatch.setattr("requests.sessions.Session.request", block)


def test_sources() -> None:
    """Check inherited feed metadata, board assignments and validation."""
    feeds = json.loads((collect.CONFIG.parent / "feeds.json").read_text("utf-8"))
    inherited = [s for s in SOURCES if s.id.startswith("feed-")]
    assert len(inherited) == 38 and all(s.verified for s in inherited)
    assert {s.url for s in inherited} == {s["url"] for s in feeds["sources"]}
    assert not QUERIES["16"]
    for bad in ({"level": "?"}, {"enabled": 1}, {"boards": []}, {"url": "/x"}):
        with pytest.raises(ValueError):
            replace(SOURCES[0], **bad)


@pytest.fixture
def biomedical() -> list[dict]:
    """Small E-utilities and ClinicalTrials v2 response fixtures."""
    return [
        {"esearchresult": {"idlist": ["42"]}},
        {"result": {"42": {"title": "MRD", "pubdate": "2026 Dec 17"}}},
        {
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": "NCT1", "briefTitle": "NGS"},
                        "statusModule": {
                            "lastUpdatePostDateStruct": {"date": "2026-12-16"}
                        },
                    }
                },
                {},
            ]
        },
    ]


def test_biomedical(biomedical: list[dict]) -> None:
    """Verify request filters and structured parsing."""
    client = Mock()
    client.request.return_value.json.side_effect = biomedical
    (paper,) = pubmed(BY_ID["pubmed"], client, ["MRD"], START, NOW)
    assert paper.url.endswith("/42") and paper.published_at.startswith("2026-12-17")
    assert client.request.call_args_list[0].kwargs["params"]["mindate"] == "2026/12/15"
    (study,) = trials(BY_ID["trials"], client, ["NGS"], START, NOW)
    assert study.url.endswith("/NCT1") and study.published_at.startswith("2026-12-16")
    params = client.request.call_args.kwargs["params"]
    assert "LastUpdatePostDate" in params["filter.advanced"]


@pytest.mark.parametrize("source", ["medrxiv", "biorxiv"])
def test_preprints(source: str) -> None:
    """Check cursor handling, abstract filtering and case folding."""
    client = Mock()
    client.request.return_value.json.side_effect = [
        {"messages": [{"total": 2}], "collection": [{"title": "Other", "doi": "x"}]},
        {"collection": [{"title": "Study", "doi": "y", "abstract": "mrd"}]},
    ]
    (row,) = preprints(BY_ID[source], client, ["MRD"], START, NOW)
    assert row.url == "https://doi.org/y"
    assert client.request.call_args.args[0].endswith("/1")


@pytest.mark.parametrize(
    "name,payload",
    [
        ("tavily", {"results": [None, {}, {"title": "T", "url": URL}]}),
        ("brave", {"web": {"results": [{"title": "T", "url": URL}, {"url": URL}]}}),
        ("serper", {"organic": [{"link": None}, {"title": "T", "link": URL}]}),
        ("bocha", {"data": {"webPages": {"value": [{}, {"name": "T", "url": URL}]}}}),
    ],
)
def test_search(
    name: str,
    payload: dict,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Check required fields, absent envelopes, omitted keys and quota."""
    adapter = PROVIDERS[name]
    client = Mock()
    budget = Budget(2)
    provider = adapter(BY_ID[name], client, LEVELS, budget)
    monkeypatch.delenv(adapter.key_name, raising=False)
    assert not provider.search("test", START, 2)
    assert budget.used == 0 and "missing" in caplog.text
    monkeypatch.setenv(adapter.key_name, "fixture")
    client.request.return_value.json.side_effect = [payload, {}]
    (row,) = provider.search("test", START, 2)
    assert row.level == "一手" and row.source_name == "www.fda.gov"
    assert not provider.search("test", START, 2)
    assert not provider.search("test", START, 2)
    assert client.request.call_count == 2 and "limit" in caplog.text


def test_normalization() -> None:
    """Keep strongest valid records, extra sources, boards and unknown dates."""
    assert domain_level("https://notfda.gov/", LEVELS) == "二手"
    assert domain_level("https://sub.reuters.com/", LEVELS) == "权威"
    strong = item(BY_ID["fda"], "Clinical trial results", URL, None, "A" * 600)
    weak = item(SOURCES[0], "Other", URL + "?utm_source=x#top", None)
    near = item(SOURCES[1], "Clinical trial results!", URL + "2", None)
    old = item(SOURCES[2], "Expired", URL + "3", "2026-12-10")
    future = item(SOURCES[2], "Future", URL + "4", "2026-12-18")
    assert strong.item_id == weak.item_id and len(strong.item_id) == 12
    result = normalize([weak, near, old, future, strong], START, NOW)
    assert result == [strong] and strong.date_unknown and len(strong.summary) == 500
    assert strong.also_reported_by == [weak.source_name, near.source_name]
    assert "14" in strong.boards
    assert collect.window(NOW.date(), "evening", 48, NOW) == (NOW.replace(hour=6), NOW)


def test_cli_failure(tmp_path: Path) -> None:
    """Continue after a failure without serializing exception details."""
    pair = [replace(s, enabled=True) for s in SOURCES[:2]]
    record = item(pair[1], "test", URL, None)
    with (
        patch.object(collect, "load_config", return_value=(pair, QUERIES, LEVELS)),
        patch.object(
            collect, "collect_web", side_effect=[ValueError("private"), [record]]
        ),
    ):
        collect.main(["--out", str(tmp_path), "--only-layers", "L3"])
    data = json.loads((tmp_path / "collected.json").read_text("utf-8"))
    assert data["stats"]["total"] == data["stats"]["failures"] == 1
    assert data["failures"] == [{"source_id": pair[0].id, "error": "ValueError"}]


def test_dry_run(capsys: pytest.CaptureFixture, tmp_path: Path) -> None:
    """Plan without creating a client or writing output."""
    with patch.object(collect, "Client") as client:
        collect.main(["--dry-run", "--date", "2026-12-17", "--out", str(tmp_path)])
        client.assert_not_called()
    output = capsys.readouterr().out
    assert "MRD" in output and "pubmed" in output and not list(tmp_path.iterdir())


def test_probe() -> None:
    """Enforce robots, timeout and delay before parsing a feed."""
    client = Client()
    client.robots = Mock()
    client.robots.can_fetch.return_value = False
    args = (SOURCES[0], client, ["MRD"], NOW, Budget())
    assert probe(*args)[-1] is True
    client.robots.can_fetch.return_value = True
    client.robots.crawl_delay.return_value = 3
    with patch("requests.request") as request, patch("time.sleep") as sleep:
        response = request.return_value
        response.status_code = 200
        response.is_redirect = False
        response.content = (
            b'<rss version="2.0"><channel><item><title>Story</title>'
            b"<link>https://example.org/story</link>"
            b"<pubDate>Thu, 17 Dec 2026 01:00:00 GMT</pubDate>"
            b"</item></channel></rss>"
        )
        result = probe(*args)
        assert result[1:3] == (200, 1) and result[3].startswith("2026-12-17")
        assert request.call_args.kwargs["timeout"] == 10
        assert sleep.call_args.args[0] > 2.9

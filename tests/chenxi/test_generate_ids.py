"""Evening runs must work from the committed morning_ids.json alone."""

import json
from datetime import date

from src.chenxi import generate as g


def test_evening_uses_committed_ids(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CHENXI_LLM_FAKE", "1")
    day = date(2026, 12, 17)
    data = tmp_path / "data/chenxi" / str(day)
    (data / "evening").mkdir(parents=True)
    old = {
        "item_id": "a" * 12,
        "title": "旧",
        "url": "https://a.example/1",
        "source_name": "A",
        "level": "一手",
        "boards": ["7"],
        "summary": "",
        "published_at": "2026-12-17T08:00:00+08:00",
    }
    new = dict(old, item_id="b" * 12, title="新", url="https://a.example/2")
    (data / "morning_ids.json").write_text(json.dumps([old["item_id"]]), "utf-8")
    (data / "evening/collected.json").write_text(
        json.dumps({"items": [old, new]}), "utf-8"
    )
    folder = tmp_path / "日报" / str(day)
    folder.mkdir(parents=True)
    for name in ("01_每日要闻.md", "16_产业要闻.md"):
        (folder / name).write_text("# x\n## 一、速览\n- y", "utf-8")
    picked = g.evening_items(day, [old, new], [{"item_id": old["item_id"]}])
    assert [i["item_id"] for i in picked] == [new["item_id"]]
    g.generate(day, "evening")
    text = (folder / "晚间更新.md").read_text("utf-8")
    assert "a.example/1" not in text


def test_model_call_deadline(monkeypatch) -> None:
    """A stalled model call is abandoned after the wall-clock cap."""
    import time

    import pytest

    class Slow:
        def __init__(self, *_: object) -> None:
            pass

        def chat_text(self, **_: object) -> str:
            time.sleep(5)
            return "late"

    monkeypatch.setattr(g, "LLMClient", Slow)
    monkeypatch.setattr(g, "load_settings", lambda **_: None)
    monkeypatch.setenv("CHENXI_LLM_CALL_TIMEOUT", "0.2")
    with pytest.raises(TimeoutError):
        g._call_with_deadline("s", "p")
    monkeypatch.setenv("CHENXI_LLM_CALL_TIMEOUT", "10")

    class Fast(Slow):
        def chat_text(self, **_: object) -> str:
            return "ok"

    monkeypatch.setattr(g, "LLMClient", Fast)
    assert g._call_with_deadline("s", "p") == "ok"

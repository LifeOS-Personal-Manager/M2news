"""Offline coverage for board generation and the daily runner."""

import json
from datetime import date
from pathlib import Path

import pytest

from src.chenxi import generate as gen
from src.chenxi import run
from src.chenxi.spec_extract import ROOT, SOURCE, extract
from src.chenxi.validate import validate

DAY = date(2026, 12, 17)
FIXTURE = Path(__file__).resolve().parent / "fixtures/collected.json"
FOLDER = Path("日报") / str(DAY)


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Isolate all writes and disable real calls."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CHENXI_LLM_FAKE", "1")
    monkeypatch.setenv("CHENXI_MAX_LLM_CALLS", "20")
    return gen.read_items(FIXTURE)


def test_extract(tmp_path: Path) -> None:
    """Ensure extraction is reproducible without an external master."""
    spec = tmp_path / "spec"
    spec.mkdir()
    (spec / SOURCE).write_bytes((ROOT / "spec" / SOURCE).read_bytes())
    boards = extract(tmp_path)
    assert len(boards) == len(list((spec / "prompts").glob("*.md"))) == 15
    assert boards == extract(tmp_path)
    assert boards == json.loads(
        (ROOT / "config/chenxi_boards.json").read_text(encoding="utf-8")
    )
    for file in spec.rglob("*.md"):
        original = ROOT / file.relative_to(tmp_path)
        assert original.read_text(encoding="utf-8") == file.read_text(encoding="utf-8")


def test_assign_and_prompt(offline: list[dict]) -> None:
    """Check board priority, date handling, source rank, cap and prompt order."""
    boards = json.loads((ROOT / "config/chenxi_boards.json").read_text("utf-8"))
    base = dict(offline[0], title="MRD", boards=["2"], summary="")
    fallback = dict(base, boards=[], item_id="fallback")
    result = gen.assign([base, fallback], boards)
    assert result["7"] == [fallback]
    rows = [
        dict(base, item_id=str(n), level="权威", published_at="2026-12-17")
        for n in range(45)
    ]
    rows += [
        dict(base, level="一手", item_id="old", published_at="2026-12-16"),
        dict(base, level="一手", item_id="empty", published_at=None),
    ]
    picked = gen.assign(rows, boards)["2"]
    assert len(picked) == 40 and picked[0]["item_id"] == "old"
    assert all(i["published_at"] for i in picked)
    prompt = gen.build_prompt(boards["7"], [fallback], DAY)
    assert prompt.index("2.1 三性") < prompt.index(boards["7"]["row"])
    assert prompt.index(boards["7"]["row"]) < prompt.index("可用条目清单")
    assert "[#fallback]" in prompt and "只能引用清单" in prompt
    assert "暂无可核实信息" in prompt


def test_validate(offline: list[dict]) -> None:
    """Reject unknown IDs and uncollected links and replace claimed ratios."""
    a = dict(offline[0], item_id="a", level="一手")
    b = dict(offline[1], item_id="b", level="二手")
    text, audit = validate(
        "[#a] [#a] [#b] [#bad] [外链](https://bad.example/x) http://bad.test\n"
        "## 五、自检\n| 准确性 | 占比 | 99% | |\n| 全面性 | 覆盖 | 3/5 | |",
        [a, b],
    )
    assert f'[{a["source_name"]}]({a["url"]})【一手】' in text
    assert audit.unknown == ["bad"]
    assert audit.removed == ["https://bad.example/x", "http://bad.test"]
    assert "bad" not in text and "99%" not in text and "50.0%" in text
    assert audit.ratios() == {"一手": 0.5, "权威": 0, "二手": 0.5}
    assert "占比由程序计算" in text and "模型自报" in text and "3/5" in text
    assert validate("[#bad]", [])[1].quality() == 0


def test_budget(offline: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """Exhausting the budget must still write later reports and all tracks."""
    monkeypatch.setenv("CHENXI_MAX_LLM_CALLS", "1")
    failed = gen.generate(DAY, with_deep=True, source=FIXTURE)
    # 并发分波后 16 最后生成；预算 1 次时其余 14 个板块都应失败
    assert len(failed) == 14 and failed[-1] == "16" and "4" in failed
    assert "本板块今日生成失败" in (FOLDER / gen.MORNING[0]).read_text("utf-8")
    b4 = FOLDER / "B线" / f"B4_三赛道_{DAY}.md"
    assert b4.read_text("utf-8").count("超出调用预算") == 3
    assert "调用次数 1" in Path("日报/运行记录.md").read_text("utf-8")


def test_evening(offline: list[dict]) -> None:
    """Exclude morning duplicates, missing dates and both time boundaries."""
    base = dict(offline[0], published_at="2026-12-16T22:01:00Z")
    new = dict(base, item_id="new", title="真正新增")
    rows = [
        base,
        new,
        dict(new, item_id="early", published_at="2026-12-16T22:00:00Z"),
        dict(new, item_id="late", published_at="2026-12-18T00:00:00+08:00"),
        dict(new, item_id="unknown", published_at=None),
    ]
    assert gen.evening_items(DAY, rows, [base]) == [new]
    gen.generate(DAY, "evening", source=FIXTURE)
    assert all((FOLDER / f).exists() for f in gen.MORNING)
    evening = FOLDER / "晚间更新.md"
    assert not evening.exists()
    path = Path("evening.json")
    path.write_text(json.dumps({"items": rows}), encoding="utf-8")
    gen.generate(DAY, "evening", source=path)
    text = evening.read_text("utf-8")
    assert "真正新增" in text and base["title"] not in text
    assert "三、新增条目" in text and "四、待跟踪更新" in text


def test_offline_run(offline: list[dict]) -> None:
    """Exercise the CLI with a small real collection and deterministic model."""
    assert 0 < len(offline) <= 30
    args = ["--date", str(DAY), "--mode", "full", "--offline-fixture", str(FIXTURE)]
    assert run.main(args) == 0
    assert len(list((FOLDER / "B线").glob("*.md"))) == 7
    assert len(list(FOLDER.glob("*.md"))) == 2
    for name in gen.MORNING:
        assert "占比由程序计算" in (FOLDER / name).read_text("utf-8")
    html = Path("site/index.html").read_text("utf-8")
    assert "晨夕简报" in html and "invalid.example" not in html
    assert run.main(["--date", str(DAY), "--offline-fixture", "missing.json"]) == 1
    assert "collect 失败" in Path("日报/运行记录.md").read_text("utf-8")


def test_listing_mode(offline: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """CHENXI_LLM=off builds every board without model calls and keeps citations."""
    monkeypatch.delenv("CHENXI_LLM_FAKE")
    monkeypatch.setenv("CHENXI_LLM", "off")
    monkeypatch.setenv("CHENXI_MAX_LLM_CALLS", "0")

    def boom(*_: object) -> str:
        raise AssertionError("model must not be called in listing mode")

    monkeypatch.setattr(gen, "_call_with_deadline", boom)
    assert gen.generate(DAY, source=FIXTURE) == []
    daily = (FOLDER / gen.MORNING[0]).read_text("utf-8")
    assert "清单模式" in daily and "占比由程序计算" in daily
    assert "[#" not in daily and "](http" in daily
    items = json.loads(
        (Path("data/chenxi") / str(DAY) / "items-full.json").read_text("utf-8")
    )
    assert items["01"] and {"title", "url", "level"} <= items["01"][0].keys()
    assert "调用次数 0" in Path("日报/运行记录.md").read_text("utf-8")


def test_listing_cell_escapes_pipes() -> None:
    """Table cells never break the Markdown table."""
    assert gen._cell("a|b\nc", 10) == "a／b c"
    assert gen._cell("[Title]", 10) == "［Title］"
    assert gen._cell("x" * 20, 5) == "xxxx…"

"""render_news.py 的最小测试：正常渲染 + 缺文件的异常路径。"""

from pathlib import Path

from src.chenxi import render_news as r


def test_inline_escapes_and_drops_local_links() -> None:
    out = r._inline("<b> **粗** [外链](https://a.com) [本地](x.md)")
    assert "&lt;b&gt;" in out
    assert "<strong>粗</strong>" in out
    assert 'href="https://a.com"' in out
    assert "x.md" not in out and "本地" in out


def test_table_becomes_stack_when_wide() -> None:
    md = "| a | b | c | d | e |\n|---|---|---|---|---|\n| 1 | 2 | 3 | 4 | 5 |"
    out = r.md_to_html(md)
    assert 'class="stack"' in out and "<td>5</td>" in out


def test_build_and_missing_file(tmp_path: Path) -> None:
    day = tmp_path / "2026-01-01"
    day.mkdir()
    (day / "01_每日要闻.md").write_text(
        "# 01\n## 一、速览\n- x\n## 三、详版\n正文", encoding="utf-8"
    )
    out = tmp_path / "o.html"
    # 缺少 16_产业要闻.md → 返回 1，且不生成文件
    assert r.main(["", str(tmp_path), "2026-01-01", str(out)]) == 1
    assert not out.exists()
    (day / "16_产业要闻.md").write_text("# 16\n## 一、速览\n- y", encoding="utf-8")
    assert r.main(["", str(tmp_path), "2026-01-01", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>") and 'id="industry"' in text


def test_detail_collapsed_by_default(tmp_path: Path) -> None:
    """01 有详版 → 默认折叠（不带 open）；16 只有速览 → 不出现折叠块。"""
    day = tmp_path / "2026-01-02"
    day.mkdir()
    (day / "01_每日要闻.md").write_text(
        "# 01\n## 一、速览\n- x\n## 三、详版\n详版正文", encoding="utf-8"
    )
    (day / "16_产业要闻.md").write_text("# 16\n## 一、速览\n- y", encoding="utf-8")
    out = tmp_path / "o.html"
    assert r.main(["", str(tmp_path), "2026-01-02", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.count('<details class="full">') == 1
    assert '<details class="full" open' not in text
    assert (
        text.index('class="brief"')
        < text.index('<details class="full">')
        < text.index("详版正文")
    )

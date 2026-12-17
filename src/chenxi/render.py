"""Render one Beijing day's Markdown archive."""

import argparse
from datetime import date, datetime
from pathlib import Path

from .models import BEIJING
from .render_news import CSS, build, md_to_html


def render(day: date) -> Path:
    """Keep partial archives readable without creating false morning files."""
    folder = Path("日报") / day.isoformat()
    try:
        html = build(folder, day.isoformat())
    except FileNotFoundError:
        files = sorted(folder.rglob("*.md"))
        if not files:
            raise
        html = (
            '<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>晨夕简报｜{day}</title><style>{CSS}</style><main>"
            + "".join(md_to_html(f.read_text(encoding="utf-8")) for f in files)
            + "</main></html>"
        )
    output = Path("site/index.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    return output


def main() -> None:
    """Parse the requested date and render its archive."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--date", type=date.fromisoformat, default=datetime.now(BEIJING).date()
    )
    render(parser.parse_args().date)


if __name__ == "__main__":
    main()

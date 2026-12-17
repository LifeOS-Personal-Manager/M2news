"""Run T1 collection, digest generation and rendering in sequence."""

import argparse
from datetime import date, datetime
from pathlib import Path

from . import collect
from .generate import effective_mode, generate, log_run
from .models import BEIJING
from .render import render


def main(argv: list[str] | None = None) -> int:
    """Report failed stages while still trying to render any available reports."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--date", type=date.fromisoformat, default=datetime.now(BEIJING).date()
    )
    parser.add_argument("--mode", choices=["full", "evening"], default="full")
    parser.add_argument(
        "--offline-fixture",
        type=Path,
        nargs="?",
        const=Path("tests/chenxi/fixtures/collected.json"),
    )
    args = parser.parse_args(argv)
    day = args.date
    mode = effective_mode(day, args.mode)
    target = Path("data/chenxi") / str(day)
    if mode == "evening":
        target /= "evening"
    failed = False
    try:
        if args.offline_fixture:
            if not args.offline_fixture.is_file():
                raise FileNotFoundError
        else:
            collect.main(["--date", str(day), "--mode", mode, "--out", str(target)])
    except Exception as exc:
        log_run(f"{day} {mode} collect 失败 {type(exc).__name__}")
        failed = True
    else:
        try:
            failed = bool(generate(day, mode, source=args.offline_fixture))
        except Exception as exc:
            log_run(f"{day} {mode} generate 失败 {type(exc).__name__}")
            failed = True
    try:
        render(day)
    except Exception as exc:
        log_run(f"{day} {mode} render 失败 {type(exc).__name__}")
        failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

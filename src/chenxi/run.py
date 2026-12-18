"""Run T1 collection, digest generation and rendering in sequence."""

import argparse
import logging
import time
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
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    log = logging.getLogger("chenxi.run")
    started = time.monotonic()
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
            log.info("collect start: %s %s", day, mode)
            collect.main(["--date", str(day), "--mode", mode, "--out", str(target)])
            log.info("collect done in %.0fs", time.monotonic() - started)
    except Exception as exc:
        log_run(f"{day} {mode} collect 失败 {type(exc).__name__}")
        failed = True
    else:
        try:
            log.info("generate start")
            failed = bool(generate(day, mode, source=args.offline_fixture))
            log.info("generate done in %.0fs", time.monotonic() - started)
        except Exception as exc:
            log_run(f"{day} {mode} generate 失败 {type(exc).__name__}")
            failed = True
    try:
        render(day)
    except Exception as exc:
        log_run(f"{day} {mode} render 失败 {type(exc).__name__}")
        failed = True
    log.info("run finished in %.0fs, failed=%s", time.monotonic() - started, failed)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

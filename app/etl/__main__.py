"""CLI: ``python -m app.etl load --data-dir data/sample``."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from app.config import get_settings
from app.etl.load import load_olist
from app.etl.parsing import DatasetError
from app.logging_config import configure_logging

logger = logging.getLogger("app.etl")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.etl", description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    load_parser = subparsers.add_parser("load", help="Replace warehouse tables from Olist CSVs.")
    load_parser.add_argument("--data-dir", type=Path, required=True)
    load_parser.add_argument(
        "--database-url",
        default=None,
        help="Defaults to DATABASE_URL or sqlite:///./data/app.db.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    database_url = args.database_url or settings.database_url
    try:
        report = load_olist(args.data_dir, database_url)
    except DatasetError as exc:
        logger.error("%s", exc)
        return 1
    except Exception:
        logger.exception("load failed")
        return 1

    loaded = ", ".join(f"{name}={count}" for name, count in report.loaded.items())
    logger.info("loaded %s", loaded)
    if report.dropped:
        dropped = ", ".join(f"{name}={count}" for name, count in report.dropped.items())
        logger.info("dropped %s", dropped)
    else:
        logger.info("dropped none")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Small, tested coercions for the Olist CSV extracts."""

from __future__ import annotations

import csv
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from app.domain import BR_STATES


class DatasetError(Exception):
    """The CSV directory is missing a file or a required column."""


def read_csv(path: Path, columns: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise DatasetError(f"missing file: {path.name}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise DatasetError(f"{path.name} has no header")
        fieldnames = [name.strip() for name in reader.fieldnames if name is not None]
        missing = [column for column in columns if column not in fieldnames]
        if missing:
            joined = ", ".join(missing)
            raise DatasetError(f"{path.name} is missing columns: {joined}")
        rows: list[dict[str, str]] = []
        for raw in reader:
            row: dict[str, str] = {}
            for key, value in raw.items():
                if key is None:
                    continue
                row[key.strip()] = "" if value is None else value
            rows.append(row)
        return rows


def blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if text == "":
        return None
    return text


def parse_datetime(value: str | None) -> datetime | None:
    text = blank_to_none(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def parse_money_cents(value: str | None) -> int | None:
    text = blank_to_none(value)
    if text is None:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    cents = (amount * 100).to_integral_value(rounding=ROUND_HALF_UP)
    return int(cents)


def parse_int(value: str | None) -> int | None:
    text = blank_to_none(value)
    if text is None:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if amount != amount.to_integral_value():
        return None
    return int(amount)


def normalize_state(value: str | None) -> str | None:
    text = blank_to_none(value)
    if text is None:
        return None
    state = text.upper()
    if state not in BR_STATES:
        return None
    return state


def normalize_zip(value: str | None) -> str | None:
    """Keep zip prefixes as 5-character strings.

    The published files store the prefix as a number, so prefixes below 10000
    lost their leading zero. Padding restores the CEP prefix width.
    """

    text = blank_to_none(value)
    if text is None or not text.isdigit() or len(text) > 5:
        return None
    return text.zfill(5)

#!/usr/bin/env python3
"""Append a structured Italian meal entry to the weekly food log under ${BRAIN_FOODTRACKER_PATH}."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from typing import Final, Literal, TypedDict

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from image_utils import TimestampSource, get_image_timestamp, resolve_timezone  # noqa: E402

MealType = Literal["Colazione", "Pranzo", "Cena", "Snack"]
DatetimeSource = Literal["user_override", "current_time"] | TimestampSource


class MealLogResult(TypedDict):
    success: bool
    path: str
    week: str
    meal_type: MealType
    timestamp: str
    source: DatetimeSource


class LogMealArgs(argparse.Namespace):
    summary: str
    items: list[str] | None
    image: str | None
    meal_type: str | None
    date: str | None
    notes: str | None
    timezone: str


VALID_MEAL_TYPES: Final[dict[str, MealType]] = {
    "colazione": "Colazione",
    "pranzo": "Pranzo",
    "cena": "Cena",
    "snack": "Snack",
}


def normalize_meal_type(value: str) -> MealType:
    """Validates and normalizes meal type to canonical Italian values."""
    key = value.strip().lower()
    if key not in VALID_MEAL_TYPES:
        allowed = ", ".join(VALID_MEAL_TYPES.values())
        raise ValueError(f"Invalid --meal-type {value!r}; expected one of: {allowed}.")
    return VALID_MEAL_TYPES[key]


def get_meal_type(dt: datetime) -> MealType:
    """
    Infers the Italian meal type from local hour/minute:
      05:00 - 10:30: Colazione
      12:00 - 14:30: Pranzo
      19:00 - 22:30: Cena
      All other times: Snack
    """
    time_hours = dt.hour + dt.minute / 60.0
    if 5.0 <= time_hours <= 10.5:
        return "Colazione"
    if 12.0 <= time_hours <= 14.5:
        return "Pranzo"
    if 19.0 <= time_hours <= 22.5:
        return "Cena"
    return "Snack"


def _normalize_items(summary: str, items: Sequence[str] | None) -> tuple[str, list[str]]:
    """Normalizes summary into a single line and extracts optional menu item bullets."""
    clean_items = [item.strip().lstrip("-* ").strip() for item in (items or []) if item.strip()]
    summary_lines = [line.strip() for line in summary.splitlines() if line.strip()]
    if not summary_lines:
        raise ValueError("--summary must be a non-empty string.")

    if len(summary_lines) == 1:
        return summary_lines[0], clean_items

    if not clean_items and all(line.startswith(("-", "*")) for line in summary_lines):
        extracted = [line.lstrip("-* ").strip() for line in summary_lines if line.lstrip("-* ").strip()]
        return "; ".join(extracted), extracted

    return " ".join(summary_lines), clean_items


def _resolve_datetime(
    override_date: str | None,
    image_path: str | None,
    tz_name: str,
) -> tuple[datetime, DatetimeSource]:
    """Resolves the meal datetime and its provenance source."""
    tz = resolve_timezone(tz_name)

    if override_date is not None:
        raw = override_date.strip()
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as e:
            raise ValueError(
                f"Invalid --date {override_date!r}; expected ISO 8601 format (e.g., 2026-12-18T13:15:00)."
            ) from e
        if dt.tzinfo is None and tz is not None:
            dt = dt.replace(tzinfo=tz)
        elif dt.tzinfo is not None and tz is not None:
            dt = dt.astimezone(tz)
        return dt, "user_override"

    if image_path is not None:
        metadata = get_image_timestamp(image_path, tz_name=tz_name)
        return datetime.fromisoformat(metadata["timestamp"]), metadata["source"]

    now = datetime.now(tz=tz) if tz is not None else datetime.now()
    return now.replace(microsecond=0), "current_time"


def log_meal(
    summary: str,
    *,
    items: Sequence[str] | None = None,
    image_path: str | None = None,
    meal_type: str | None = None,
    override_date: str | None = None,
    notes: str | None = None,
    tz_name: str = "Europe/Rome",
) -> MealLogResult:
    """Appends a meal entry to ${BRAIN_FOODTRACKER_PATH}/YYYY-Www.md and returns metadata."""
    tracker_env = os.environ.get("BRAIN_FOODTRACKER_PATH")
    if not tracker_env or not tracker_env.strip() or "${" in tracker_env:
        raise ValueError("BRAIN_FOODTRACKER_PATH environment variable is not set or unexpanded.")

    clean_summary, clean_items = _normalize_items(summary, items)
    dt, source = _resolve_datetime(override_date, image_path, tz_name)
    resolved_meal_type: MealType = (
        normalize_meal_type(meal_type) if meal_type and meal_type.strip() else get_meal_type(dt)
    )

    date_str = dt.strftime("%Y-%m-%d")
    time_str = dt.strftime("%H:%M")
    iso_year, iso_week, _ = dt.isocalendar()

    tracker_dir = Path(tracker_env.strip()).expanduser()
    tracker_dir.mkdir(parents=True, exist_ok=True)
    log_path = tracker_dir / f"{iso_year}-W{iso_week:02d}.md"
    header_needed = not log_path.exists() or log_path.stat().st_size == 0

    entry_lines = [
        f"## {date_str} - {time_str}",
        f"- **Tipo Pasto**: {resolved_meal_type}",
        f"- **Pasto**: {clean_summary}",
    ]
    if clean_items:
        entry_lines.append("- **Voci del Menu**:")
        for item in clean_items:
            entry_lines.append(f"  - {item}")
    if notes and notes.strip():
        entry_lines.append(f"- **Note**: {notes.strip()}")

    entry_text = "\n".join(entry_lines) + "\n\n"

    with log_path.open("a", encoding="utf-8") as f:
        if header_needed:
            f.write(f"# Diario Alimentare: Settimana {iso_week:02d} ({iso_year})\n\n")
        f.write(entry_text)

    return {
        "success": True,
        "path": str(log_path),
        "week": f"{iso_year}-W{iso_week:02d}",
        "meal_type": resolved_meal_type,
        "timestamp": dt.isoformat(timespec="seconds"),
        "source": source,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Log a meal entry to the weekly Markdown file under ${BRAIN_FOODTRACKER_PATH}.",
    )
    parser.add_argument(
        "--summary",
        required=True,
        help="Concise meal summary in Italian.",
    )
    parser.add_argument(
        "--item",
        action="append",
        dest="items",
        default=None,
        help="Individual dish or ingredient to list under 'Voci del Menu' (repeatable).",
    )
    parser.add_argument(
        "--image",
        default=None,
        help="Optional path to the meal photo (used for EXIF/mtime timestamp when --date is omitted).",
    )
    parser.add_argument(
        "--meal-type",
        default=None,
        help="Optional meal type (Colazione, Pranzo, Cena, or Snack; case-insensitive); inferred from time if omitted.",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Optional ISO 8601 date/time override (e.g., 2026-12-18T13:15:00).",
    )
    parser.add_argument(
        "--notes",
        default=None,
        help="Optional portion or nutritional notes.",
    )
    parser.add_argument(
        "--timezone",
        default="Europe/Rome",
        help="IANA timezone name for date/time resolution (default: Europe/Rome).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv, namespace=LogMealArgs())
    try:
        result = log_meal(
            args.summary,
            items=args.items,
            image_path=args.image,
            meal_type=args.meal_type,
            override_date=args.date,
            notes=args.notes,
            tz_name=args.timezone,
        )
    except (OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

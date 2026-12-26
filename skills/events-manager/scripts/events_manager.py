#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime
import json
import os
import re
import sys
import tempfile
from typing import Final, Literal


EventItem = dict[str, str]
REQUIRED_FIELDS: Final[tuple[str, ...]] = (
    "slug",
    "titolo",
    "data_inizio",
    "data_fine",
    "luogo",
    "fonte_url",
    "descrizione",
)


class EventArgs(argparse.Namespace):
    category: str
    command: Literal["add", "remove", "query", "archive"]
    title: str | None
    start_date: str | None
    end_date: str | None
    description: str | None
    url: str | None
    location: str | None
    slug: str | None
    before_date: str | None


def lint_events(data: object) -> list[str]:
    """Core linting logic that checks an in-memory list of events for consistency."""
    errors: list[str] = []
    if not isinstance(data, list):
        return [f"Database must be a JSON array, got {type(data).__name__}"]

    slugs: set[str] = set()
    urls: set[str] = set()

    for i, event in enumerate(data):
        if not isinstance(event, dict):
            errors.append(f"Event at index {i} is not an object.")
            continue

        # Check required fields
        for field in REQUIRED_FIELDS:
            val = event.get(field)
            if not val or not str(val).strip():
                errors.append(
                    f"Event at index {i} (slug: {event.get('slug', 'UNKNOWN')}) is missing or has empty required field: '{field}'"
                )

        raw_slug = event.get("slug", "")
        raw_url = event.get("fonte_url", "")
        slug = str(raw_slug) if raw_slug else ""
        url = str(raw_url) if raw_url else ""

        # Check uniqueness
        if slug:
            if slug in slugs:
                errors.append(f"Duplicate slug found: '{slug}' at index {i}")
            slugs.add(slug)

        if url:
            if url in urls:
                errors.append(f"Duplicate fonte_url found: '{url}' at index {i}")
            urls.add(url)

        # Check date logical consistency
        data_inizio = event.get("data_inizio")
        data_fine = event.get("data_fine")

        start_dt: datetime | None = None
        end_dt: datetime | None = None

        if data_inizio:
            if not isinstance(data_inizio, str):
                errors.append(f"Event at index {i} has invalid data_inizio format: '{data_inizio}'. Expected YYYY-MM-DD.")
            else:
                try:
                    start_dt = datetime.strptime(data_inizio, "%Y-%m-%d")
                except ValueError:
                    errors.append(
                        f"Event at index {i} has invalid data_inizio format: '{data_inizio}'. Expected YYYY-MM-DD."
                    )

        if data_fine:
            if not isinstance(data_fine, str):
                errors.append(f"Event at index {i} has invalid data_fine format: '{data_fine}'. Expected YYYY-MM-DD.")
            else:
                try:
                    end_dt = datetime.strptime(data_fine, "%Y-%m-%d")
                except ValueError:
                    errors.append(f"Event at index {i} has invalid data_fine format: '{data_fine}'. Expected YYYY-MM-DD.")

        if start_dt and end_dt and start_dt > end_dt:
            errors.append(f"Event at index {i} has data_inizio ({data_inizio}) after data_fine ({data_fine}).")

    return errors


def generate_slug(title: str, start_date: str) -> str:
    """Generate a kebab-case slug from start date (YYYYMMDD) and title."""
    date_formatted = start_date.replace("-", "")
    title_slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{date_formatted}-{title_slug}"


def get_db_path(category: str) -> str:
    """Determine the database path based on the BRAIN_EVENTSDB_PATH env var and category."""
    base_path = os.environ.get("BRAIN_EVENTSDB_PATH")
    if not base_path:
        print("Error: BRAIN_EVENTSDB_PATH environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    # Fallback to default if category is somehow empty
    if not category:
        category = "default"
    category = category.lower()

    return os.path.join(base_path, category, "events.json")


def load_events(db_path: str) -> list[EventItem]:
    """Load events from the JSON file, failing closed on corruption or I/O errors."""
    if not os.path.exists(db_path):
        return []

    try:
        with open(db_path, "r", encoding="utf-8") as f:
            raw: object = json.load(f)
    except json.JSONDecodeError as exc:
        print(
            f"Error: The file '{db_path}' contains invalid JSON ({exc}). Aborting to prevent data loss.",
            file=sys.stderr,
        )
        sys.exit(1)
    except OSError as exc:
        print(f"Error: Unable to read '{db_path}': {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(raw, list):
        print(
            f"Error: Expected a JSON array in '{db_path}', got {type(raw).__name__}. Aborting to prevent data loss.",
            file=sys.stderr,
        )
        sys.exit(1)

    result: list[EventItem] = []
    for item in raw:
        if isinstance(item, dict):
            result.append({str(k): str(v) for k, v in item.items() if v is not None})
    return result


def save_events(db_path: str, events: Sequence[EventItem]) -> None:
    """Atomically save events to the JSON file after linting them for consistency."""
    event_list = list(events)
    errors = lint_events(event_list)
    if errors:
        print("Error: In-memory database failed consistency linting. Aborting save.", file=sys.stderr)
        for err in errors:
            print(f" - {err}", file=sys.stderr)
        sys.exit(1)

    parent_dir = os.path.dirname(db_path) or "."
    tmp_path: str | None = None
    try:
        os.makedirs(parent_dir, exist_ok=True)
        # Write to a temporary file in the same directory and atomically swap it into place.
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent_dir,
            prefix=".events.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(event_list, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, db_path)
    except OSError as exc:
        # Clean up any leftover temp file before reporting failure to stderr.
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        print(f"Error: Unable to write '{db_path}': {exc}", file=sys.stderr)
        sys.exit(1)


def cmd_add(args: EventArgs) -> None:
    """Handle the 'add' operation mode."""
    if (
        args.title is None
        or args.start_date is None
        or args.end_date is None
        or args.location is None
        or args.description is None
        or args.url is None
    ):
        print("Error: Missing required arguments for 'add'.", file=sys.stderr)
        sys.exit(1)

    # Strict validation of date format
    try:
        datetime.strptime(args.start_date, "%Y-%m-%d")
        datetime.strptime(args.end_date, "%Y-%m-%d")
    except ValueError:
        print("Error: Dates must be strictly in YYYY-MM-DD format.", file=sys.stderr)
        sys.exit(1)

    db_path = get_db_path(args.category)
    events = load_events(db_path)

    slug = generate_slug(args.title, args.start_date)

    # Deduplication check: slug OR url
    for event in events:
        if event.get("slug") == slug or event.get("fonte_url") == args.url:
            print(f"Error: Event already exists (matching slug or url). Slug: {event.get('slug')}", file=sys.stderr)
            sys.exit(1)

    new_event: EventItem = {
        "slug": slug,
        "titolo": args.title,
        "data_inizio": args.start_date,
        "data_fine": args.end_date,
        "luogo": args.location,
        "descrizione": args.description,
        "fonte_url": args.url,
    }

    events.append(new_event)
    save_events(db_path, events)
    print(f"Event was added successfully. Slug: {slug}")


def cmd_remove(args: EventArgs) -> None:
    """Handle the 'remove' operation mode."""
    db_path = get_db_path(args.category)
    events = load_events(db_path)

    # Derive the target slug
    if args.slug:
        target_slug = args.slug
    elif args.title and args.start_date:
        target_slug = generate_slug(args.title, args.start_date)
    else:
        print("Error: Must provide either --slug OR both --title and --start-date to remove an event.", file=sys.stderr)
        sys.exit(1)

    initial_count = len(events)
    events = [e for e in events if e.get("slug") != target_slug]

    if len(events) == initial_count:
        print(f"Error: Event with slug '{target_slug}' could not be found.", file=sys.stderr)
        sys.exit(1)

    save_events(db_path, events)
    print(f"Event '{target_slug}' successfully removed.")


def cmd_query(args: EventArgs) -> None:
    """Handle the 'query' operation mode."""
    if args.start_date is None or args.end_date is None:
        print("Error: --start-date and --end-date are required.", file=sys.stderr)
        sys.exit(1)

    try:
        query_start = datetime.strptime(args.start_date, "%Y-%m-%d")
        query_end = datetime.strptime(args.end_date, "%Y-%m-%d")
    except ValueError:
        print("Error: Dates must be strictly in YYYY-MM-DD format.", file=sys.stderr)
        sys.exit(1)

    db_path = get_db_path(args.category)
    events = load_events(db_path)

    matching_events: list[EventItem] = []
    for event in events:
        raw_start = event.get("data_inizio")
        raw_end = event.get("data_fine")
        if raw_start is None or raw_end is None:
            continue
        try:
            ev_start = datetime.strptime(raw_start, "%Y-%m-%d")
            ev_end = datetime.strptime(raw_end, "%Y-%m-%d")
        except ValueError:
            continue  # Skip events with badly formatted dates

        # An event overlaps with the query range if its start date is before the query end
        # AND its end date is after the query start.
        if ev_start <= query_end and ev_end >= query_start:
            matching_events.append(event)

    # Sort matching events from most recent (soonest) to farthest in the future based on data_inizio
    matching_events.sort(key=lambda e: e.get("data_inizio", ""))

    # Output JSON directly to stdout
    print(json.dumps(matching_events, indent=2, ensure_ascii=False))


def cmd_archive(args: EventArgs) -> None:
    """Handle the 'archive' operation mode."""
    if args.before_date is None:
        print("Error: --before-date is required.", file=sys.stderr)
        sys.exit(1)

    try:
        cutoff_date = datetime.strptime(args.before_date, "%Y-%m-%d")
    except ValueError:
        print("Error: Date must be strictly in YYYY-MM-DD format.", file=sys.stderr)
        sys.exit(1)

    db_path = get_db_path(args.category)
    archive_path = os.path.join(os.path.dirname(db_path), "events_archive.json")

    events = load_events(db_path)
    archive_events = load_events(archive_path)

    # Track existing archive keys to avoid duplicate lint failures during archival.
    archived_slugs: set[str] = {e["slug"] for e in archive_events if e.get("slug")}
    archived_urls: set[str] = {e["fonte_url"] for e in archive_events if e.get("fonte_url")}

    active_events: list[EventItem] = []
    moved_count = 0

    for event in events:
        raw_end = event.get("data_fine")
        if raw_end is None:
            active_events.append(event)
            continue
        try:
            ev_end = datetime.strptime(raw_end, "%Y-%m-%d")
        except ValueError:
            # If we can't parse the end date, keep it in active
            active_events.append(event)
            continue

        if ev_end < cutoff_date:
            slug = event.get("slug", "")
            url = event.get("fonte_url", "")
            if slug not in archived_slugs and url not in archived_urls:
                archive_events.append(event)
                if slug:
                    archived_slugs.add(slug)
                if url:
                    archived_urls.add(url)
            moved_count += 1
        else:
            active_events.append(event)

    if moved_count > 0:
        # Persist the archive first so active events are never lost if archive saving fails.
        save_events(archive_path, archive_events)
        save_events(db_path, active_events)

    print(f"Archived {moved_count} events that ended before {args.before_date}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Events Manager CLI")
    parser.add_argument(
        "--category", type=str, default="default", help="Event category (sub-directory). Defaults to 'default'."
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 'add' command
    parser_add = subparsers.add_parser("add", help="Add a new event")
    parser_add.add_argument("--title", required=True, help="Title of the event")
    parser_add.add_argument("--start-date", required=True, help="Start date (YYYY-MM-DD)")
    parser_add.add_argument("--end-date", required=True, help="End date (YYYY-MM-DD)")
    parser_add.add_argument("--description", required=True, help="Description of the event")
    parser_add.add_argument("--url", required=True, help="Source URL")
    parser_add.add_argument("--location", required=True, help="Location/Venue")

    # 'remove' command
    parser_remove = subparsers.add_parser("remove", help="Remove an event")
    parser_remove.add_argument("--slug", required=False, default=None, help="Target slug to remove")
    parser_remove.add_argument(
        "--title", required=False, default=None, help="Title of the event (used with --start-date to derive slug)"
    )
    parser_remove.add_argument(
        "--start-date", required=False, default=None, help="Start date (YYYY-MM-DD) (used with --title to derive slug)"
    )

    # 'query' command
    parser_query = subparsers.add_parser("query", help="Query events by date range")
    parser_query.add_argument("--start-date", required=True, help="Query start date (YYYY-MM-DD)")
    parser_query.add_argument("--end-date", required=True, help="Query end date (YYYY-MM-DD)")

    # 'archive' command
    parser_archive = subparsers.add_parser("archive", help="Archive past events")
    parser_archive.add_argument(
        "--before-date", required=True, help="Archive events ending before this date (YYYY-MM-DD)"
    )

    args = parser.parse_args(namespace=EventArgs())
    if args.command == "add":
        cmd_add(args)
    elif args.command == "remove":
        cmd_remove(args)
    elif args.command == "query":
        cmd_query(args)
    elif args.command == "archive":
        cmd_archive(args)


if __name__ == "__main__":
    main()

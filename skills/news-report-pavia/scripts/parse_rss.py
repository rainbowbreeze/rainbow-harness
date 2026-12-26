#!/usr/bin/env python3
"""RSS Feed Parser for Pavia News.

Reads news sources from `assets/news-sources.json` (or a custom `--sources`
path), fetches their RSS feeds, and extracts articles published within the
requested lookback window (default: 24 hours). Uses only the Python standard
library.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import sys
from typing import Final, TypedDict
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


DEFAULT_HOURS: Final[int] = 24
DEFAULT_TIMEOUT_SECONDS: Final[int] = 10


class ArticleItem(TypedDict):
    """Normalized RSS article metadata."""

    title: str
    link: str
    published: str
    description: str


class ParseRssArgs(argparse.Namespace):
    """Typed CLI arguments parsed by argparse."""

    sources: str
    hours: int
    timeout: int


def parse_rss(url: str, hours: int = DEFAULT_HOURS, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> list[ArticleItem]:
    """Fetch and parse an RSS feed, returning articles within the last `hours`."""
    try:
        # Use a browser-like User-Agent to avoid 403 Forbidden responses.
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})

        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                content: bytes = response.read()
        except urllib.error.URLError as url_err:
            print(f"Warning: URL error when fetching {url}: {url_err}", file=sys.stderr)
            return []
        except (TimeoutError, OSError) as fetch_err:
            print(f"Warning: Network error when fetching {url}: {fetch_err}", file=sys.stderr)
            return []

        try:
            root = ET.fromstring(content)
        except ET.ParseError as parse_err:
            print(f"Warning: XML parsing error for {url}: {parse_err}", file=sys.stderr)
            return []

        items: list[ArticleItem] = []
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=hours)

        for item in root.findall(".//item"):
            try:
                title_el = item.find("title")
                link_el = item.find("link")
                pubdate_el = item.find("pubDate")
                desc_el = item.find("description")

                # Skip entries missing essential RSS fields.
                if title_el is None or link_el is None or pubdate_el is None:
                    continue

                title = title_el.text
                link = link_el.text
                pubdate_str = pubdate_el.text
                if title is None or link is None or pubdate_str is None:
                    continue
                desc = desc_el.text if desc_el is not None and desc_el.text is not None else ""

                try:
                    pubdate = parsedate_to_datetime(pubdate_str)
                    if pubdate.tzinfo is None:
                        pubdate = pubdate.replace(tzinfo=timezone.utc)
                    else:
                        pubdate = pubdate.astimezone(timezone.utc)
                except (TypeError, ValueError) as date_err:
                    print(
                        f"Warning: Date parsing error for item '{title}': {date_err}",
                        file=sys.stderr,
                    )
                    continue

                if pubdate >= cutoff:
                    items.append(
                        {
                            "title": title,
                            "link": link,
                            "published": pubdate.strftime("%Y-%m-%d %H:%M:%S UTC"),
                            "description": desc,
                        }
                    )
            except Exception as item_err:
                print(
                    f"Warning: Unexpected error processing an item from {url}: {item_err}",
                    file=sys.stderr,
                )
                continue

        return items

    except Exception as exc:
        print(f"Warning: Critical error in parse_rss for {url}: {exc}", file=sys.stderr)
        return []


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with explicit named flags."""
    default_sources = str(
        Path(__file__).resolve().parent.parent / "assets" / "news-sources.json"
    )
    parser = argparse.ArgumentParser(
        description="Fetch and filter recent RSS news items for Pavia."
    )
    parser.add_argument(
        "--sources",
        default=default_sources,
        help=f"Path to the news sources JSON file (default: {default_sources}).",
    )
    parser.add_argument(
        "--hours",
        type=int,
        default=DEFAULT_HOURS,
        help=f"Lookback window in hours (default: {DEFAULT_HOURS}).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP timeout per RSS feed in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an explicit shell exit status."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=ParseRssArgs())

    if args.hours <= 0:
        print("Error: --hours must be a positive integer.", file=sys.stderr)
        return 1
    if args.timeout <= 0:
        print("Error: --timeout must be a positive integer.", file=sys.stderr)
        return 1

    sources_path = Path(args.sources)
    if not sources_path.is_file():
        print(f"Error: Sources file not found at '{sources_path}'.", file=sys.stderr)
        return 1

    try:
        raw_text = sources_path.read_text(encoding="utf-8")
    except OSError as io_err:
        print(f"Error: Unable to read '{sources_path}': {io_err}", file=sys.stderr)
        return 1

    try:
        raw_sources: object = json.loads(raw_text)
    except json.JSONDecodeError as json_err:
        print(f"Error: Invalid JSON in '{sources_path}': {json_err}", file=sys.stderr)
        return 1

    if not isinstance(raw_sources, list):
        print(
            f"Error: Expected a JSON list in '{sources_path}', got {type(raw_sources).__name__}.",
            file=sys.stderr,
        )
        return 1

    all_news: dict[str, list[ArticleItem]] = {}
    for entry in raw_sources:
        if not isinstance(entry, dict):
            continue
        source_dict: dict[str, object] = {str(k): v for k, v in entry.items()}
        rss_url = source_dict.get("rss")
        if isinstance(rss_url, str) and rss_url:
            raw_name = source_dict.get("name")
            name = raw_name if isinstance(raw_name, str) and raw_name else "Unknown Source"
            all_news[name] = parse_rss(rss_url, hours=args.hours, timeout=args.timeout)

    print(json.dumps(all_news, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

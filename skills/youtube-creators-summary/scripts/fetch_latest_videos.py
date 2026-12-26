#!/usr/bin/env python3
"""Fetch recent YouTube videos from creator RSS feeds concurrently.

Reads creator groups (`GROUP_A`, `GROUP_B`) from a JSON file, fetches each
channel's Atom feed with a bounded HTTP timeout across a thread pool, filters
out Shorts and videos older than the requested lookback window, and prints a
structured JSON report to stdout. Uses only the Python standard library.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Final, Literal, TypedDict
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


# XML namespaces used in YouTube Atom feeds.
YOUTUBE_NS: Final[dict[str, str]] = {
    "ns": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}

# Default lookback window, HTTP timeout, and concurrency limits.
DEFAULT_HOURS: Final[int] = 24
DEFAULT_TIMEOUT_SECONDS: Final[int] = 10
DEFAULT_WORKERS: Final[int] = 8

GroupKey = Literal["group_a", "group_b"]


class VideoEntry(TypedDict):
    """Normalized metadata for a single recent YouTube video."""

    video_id: str
    title: str
    published: str
    link: str
    description: str


class CreatorsReport(TypedDict):
    """Top-level JSON report grouped by creator priority."""

    group_a: dict[str, list[VideoEntry]]
    group_b: dict[str, list[VideoEntry]]


class FetchArgs(argparse.Namespace):
    """Typed CLI arguments parsed by argparse."""

    creators: str
    hours: int
    timeout: int
    workers: int


def fetch_rss(channel_id: str, handle: str, timeout: int) -> bytes | None:
    """Fetch raw XML bytes for a single YouTube channel RSS feed."""
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data: bytes = response.read()
            return data
    except urllib.error.URLError as exc:
        print(
            f"Warning: Failed to fetch RSS feed for '{handle}' ({channel_id}): {exc}",
            file=sys.stderr,
        )
        return None
    except (TimeoutError, OSError) as exc:
        print(
            f"Warning: Network/timeout error fetching '{handle}' ({channel_id}): {exc}",
            file=sys.stderr,
        )
        return None


def parse_rss(xml_content: bytes, hours: int, handle: str) -> list[VideoEntry]:
    """Parse Atom XML and return non-Short videos published within `hours`."""
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as exc:
        print(
            f"Warning: Malformed XML feed for '{handle}': {exc}",
            file=sys.stderr,
        )
        return []

    videos: list[VideoEntry] = []
    now = datetime.now(timezone.utc)
    threshold = now - timedelta(hours=hours)

    for entry in root.findall("ns:entry", YOUTUBE_NS):
        published_elem = entry.find("ns:published", YOUTUBE_NS)
        if published_elem is None or published_elem.text is None:
            continue

        try:
            published = datetime.fromisoformat(published_elem.text.replace("Z", "+00:00"))
        except ValueError as exc:
            print(
                f"Warning: Invalid timestamp '{published_elem.text}' for '{handle}': {exc}",
                file=sys.stderr,
            )
            continue

        link_elem = entry.find("ns:link", YOUTUBE_NS)
        if link_elem is None or "href" not in link_elem.attrib:
            continue
        link = link_elem.attrib["href"]

        # Skip YouTube Shorts automatically.
        if "/shorts/" in link:
            continue

        if published > threshold:
            media_group = entry.find("media:group", YOUTUBE_NS)
            desc_elem = (
                media_group.find("media:description", YOUTUBE_NS)
                if media_group is not None
                else None
            )
            description = (
                desc_elem.text if desc_elem is not None and desc_elem.text is not None else ""
            )
            video_id_elem = entry.find("yt:videoId", YOUTUBE_NS)
            title_elem = entry.find("ns:title", YOUTUBE_NS)
            videos.append(
                {
                    "video_id": (
                        video_id_elem.text
                        if video_id_elem is not None and video_id_elem.text is not None
                        else ""
                    ),
                    "title": (
                        title_elem.text
                        if title_elem is not None and title_elem.text is not None
                        else ""
                    ),
                    "published": published.strftime("%Y-%m-%d %H:%M:%S"),
                    "link": link,
                    "description": description,
                }
            )
    return videos


def _extract_channel_map(raw: object) -> dict[str, str]:
    """Validate and narrow a raw JSON mapping of handle -> channel_id."""
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in raw.items()
        if isinstance(k, str) and isinstance(v, str)
    }


def _fetch_and_parse(
    group: GroupKey,
    handle: str,
    channel_id: str,
    hours: int,
    timeout: int,
) -> tuple[GroupKey, str, list[VideoEntry]]:
    """Worker task that fetches and parses a single creator's feed."""
    xml_bytes = fetch_rss(channel_id, handle=handle, timeout=timeout)
    if xml_bytes is None:
        return group, handle, []
    return group, handle, parse_rss(xml_bytes, hours=hours, handle=handle)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with explicit named flags."""
    default_creators = str(
        Path(__file__).resolve().parent.parent / "assets" / "creators.json"
    )
    parser = argparse.ArgumentParser(
        description=(
            "Fetch YouTube videos published within the lookback window from "
            "the configured creators RSS list."
        )
    )
    parser.add_argument(
        "--creators",
        default=default_creators,
        help=f"Path to the creators JSON file (default: {default_creators}).",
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
        help=f"HTTP timeout per RSS request in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Maximum concurrent RSS fetch threads (default: {DEFAULT_WORKERS}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an explicit shell exit code."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=FetchArgs())

    if args.hours <= 0:
        print("Error: --hours must be a positive integer.", file=sys.stderr)
        return 1
    if args.timeout <= 0:
        print("Error: --timeout must be a positive integer.", file=sys.stderr)
        return 1
    if args.workers <= 0:
        print("Error: --workers must be a positive integer.", file=sys.stderr)
        return 1

    creators_path = Path(args.creators)
    try:
        raw_text = creators_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Error: Cannot read creators file '{creators_path}': {exc}", file=sys.stderr)
        return 1

    try:
        raw_creators: object = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        print(f"Error: Invalid JSON in creators file '{creators_path}': {exc}", file=sys.stderr)
        return 1

    if not isinstance(raw_creators, dict):
        print(
            f"Error: Expected a JSON object in '{creators_path}', got {type(raw_creators).__name__}.",
            file=sys.stderr,
        )
        return 1

    creators_dict: dict[str, object] = {str(k): v for k, v in raw_creators.items()}
    group_a = _extract_channel_map(creators_dict.get("GROUP_A"))
    group_b = _extract_channel_map(creators_dict.get("GROUP_B"))

    tasks: list[tuple[GroupKey, str, str]] = [
        ("group_a", handle, cid) for handle, cid in group_a.items()
    ] + [("group_b", handle, cid) for handle, cid in group_b.items()]

    # Fetch all feeds concurrently while collecting results into a deterministic report.
    fetched: dict[tuple[GroupKey, str], list[VideoEntry]] = {}
    if tasks:
        max_workers = min(args.workers, len(tasks))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(_fetch_and_parse, group, handle, cid, args.hours, args.timeout)
                for group, handle, cid in tasks
            ]
            for future in as_completed(futures):
                group, handle, videos = future.result()
                if videos:
                    fetched[(group, handle)] = videos

    # Preserve original JSON order per group for deterministic output.
    report: CreatorsReport = {"group_a": {}, "group_b": {}}
    for group, handle, _ in tasks:
        entries = fetched.get((group, handle))
        if entries:
            report[group][handle] = entries

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

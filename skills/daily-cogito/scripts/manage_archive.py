#!/usr/bin/env python3
"""Manage the Daily Cogito thoughts archive stored at `${BRAIN_WISDOMDB_PATH}`.

Supports adding thoughts (via `--body` or `--body-file`, including `-` for stdin),
retrieving a random thought, and checking URL deduplication (with YouTube video
ID normalization). Uses only the Python standard library.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import sys
import tempfile
from typing import Final, Literal, TypedDict
from urllib.parse import parse_qs, urlparse


BRAIN_WISDOMDB_ENV_VAR: Final[str] = "BRAIN_WISDOMDB_PATH"
YOUTUBE_VIDEO_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_-]{11}$")
ActionType = Literal["add", "random", "check"]


class ThoughtEntry(TypedDict):
    """Normalized representation of a stored thought."""

    submission_date: str
    body: str
    url: str


class ArchiveArgs(argparse.Namespace):
    """Typed CLI arguments parsed by argparse."""

    action: ActionType
    body: str | None
    body_file: str | None
    url: str


def extract_youtube_video_id(raw_url: str) -> str | None:
    """Extract canonical 11-character YouTube video ID from common YouTube URL formats."""
    cleaned = raw_url.strip()
    if not cleaned:
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None

    host = (parsed.hostname or "").lower()
    candidate: str | None = None

    if host in ("youtu.be", "www.youtu.be"):
        parts = [p for p in parsed.path.split("/") if p]
        if parts:
            candidate = parts[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            v_vals = parse_qs(parsed.query).get("v")
            if v_vals:
                candidate = v_vals[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
                candidate = parts[1]

    if candidate and YOUTUBE_VIDEO_ID_RE.match(candidate):
        return candidate
    return None


def urls_match(url_a: str, url_b: str) -> bool:
    """Return True if two URLs are identical or refer to the same YouTube video ID."""
    a_clean = url_a.strip()
    b_clean = url_b.strip()
    if not a_clean or not b_clean:
        return False
    if a_clean == b_clean:
        return True
    yt_a = extract_youtube_video_id(a_clean)
    yt_b = extract_youtube_video_id(b_clean)
    return yt_a is not None and yt_a == yt_b


def get_archive_path() -> str:
    """Resolve the JSON archive path from `${BRAIN_WISDOMDB_PATH}`."""
    path = (os.environ.get(BRAIN_WISDOMDB_ENV_VAR) or "").strip()
    if not path or "${" in path:
        print(
            f"Error: {BRAIN_WISDOMDB_ENV_VAR} environment variable is not set or unexpanded.",
            file=sys.stderr,
        )
        sys.exit(1)
    return path


def load_archive(path: str) -> list[ThoughtEntry]:
    """Load and validate thought entries from disk, failing closed on corruption."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw: object = json.load(handle)
    except json.JSONDecodeError as exc:
        print(f"Error: Malformed JSON in archive file at '{path}': {exc}", file=sys.stderr)
        sys.exit(1)
    except OSError as exc:
        print(f"Error: Unable to read archive file '{path}': {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(raw, list):
        print(f"Error: Expected a JSON list in archive file at '{path}'.", file=sys.stderr)
        sys.exit(1)

    entries: list[ThoughtEntry] = []
    for item in raw:
        if isinstance(item, dict):
            item_dict: dict[str, object] = {str(k): v for k, v in item.items()}
            entries.append(
                {
                    "submission_date": str(item_dict.get("submission_date", "")),
                    "body": str(item_dict.get("body", "")),
                    "url": str(item_dict.get("url", "")),
                }
            )
    return entries


def save_archive(path: str, data: Sequence[ThoughtEntry]) -> None:
    """Atomically write thought entries to disk, creating parent folders inside error handling."""
    dir_path = os.path.dirname(os.path.abspath(path)) or "."
    tmp_path: str | None = None
    try:
        os.makedirs(dir_path, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dir_path,
            prefix=".wisdom.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(list(data), tmp_file, indent=4, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
    except OSError as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        print(f"Error: Unable to write archive file '{path}': {exc}", file=sys.stderr)
        sys.exit(1)


def _resolve_body(body_arg: str | None, body_file_arg: str | None) -> str:
    """Resolve thought body from `--body`, `--body-file <path>`, or `--body-file -` (stdin)."""
    if body_arg is not None and body_file_arg is not None:
        print("Error: Provide either --body or --body-file, not both.", file=sys.stderr)
        sys.exit(1)

    if body_file_arg is not None:
        if body_file_arg == "-":
            content = sys.stdin.read().strip()
        else:
            try:
                content = Path(body_file_arg).read_text(encoding="utf-8").strip()
            except OSError as exc:
                print(f"Error: Cannot read --body-file '{body_file_arg}': {exc}", file=sys.stderr)
                sys.exit(1)
        if not content:
            print("Error: Thought body read from --body-file is empty.", file=sys.stderr)
            sys.exit(1)
        return content

    if body_arg is not None and body_arg.strip():
        return body_arg.strip()

    print("Error: --body or --body-file is required when action is 'add'.", file=sys.stderr)
    sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with explicit named flags."""
    parser = argparse.ArgumentParser(description="Manage the Daily Cogito thoughts archive.")
    parser.add_argument(
        "--action",
        required=True,
        choices=["add", "random", "check"],
        help="Action to perform.",
    )
    parser.add_argument(
        "--body",
        type=str,
        default=None,
        help="Body of the thought (for 'add'; mutually exclusive with --body-file).",
    )
    parser.add_argument(
        "--body-file",
        type=str,
        default=None,
        help="Path to a UTF-8 file containing the thought body, or '-' to read from stdin.",
    )
    parser.add_argument(
        "--url",
        type=str,
        default="",
        help="Source URL of the thought (optional for 'add', required for 'check').",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Manage the Daily Cogito thoughts archive."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=ArchiveArgs())
    archive_path = get_archive_path()

    if args.action == "add":
        body_text = _resolve_body(args.body, args.body_file)
        archive = load_archive(archive_path)
        new_thought: ThoughtEntry = {
            "submission_date": datetime.now(timezone.utc).isoformat(),
            "body": body_text,
            "url": args.url.strip(),
        }
        archive.append(new_thought)
        save_archive(archive_path, archive)
        print("Thought successfully added to the archive.")

    elif args.action == "random":
        archive = load_archive(archive_path)
        if not archive:
            print("Error: The archive is empty or does not exist.", file=sys.stderr)
            sys.exit(1)

        thought = random.choice(archive)
        print(f"Body:\n{thought.get('body', '')}\n")
        if thought.get("url"):
            print(f"URL: {thought.get('url')}")

    elif args.action == "check":
        if not args.url.strip():
            print("Error: --url is required when action is 'check'.", file=sys.stderr)
            sys.exit(1)

        archive = load_archive(archive_path)
        for thought in archive:
            if urls_match(thought.get("url", ""), args.url):
                print("EXISTS")
                return
        print("NOT_FOUND")


if __name__ == "__main__":
    main()

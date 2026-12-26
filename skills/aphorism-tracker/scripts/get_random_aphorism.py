#!/usr/bin/env python3
"""Manage and retrieve aphorisms stored in `${BRAIN_APHORISMS_PATH}/aphorisms.json`.

Supports retrieving a random aphorism (default action for backwards compatibility)
and safely appending new aphorisms with atomic JSON writes and directory
bootstrapping. Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
import os
import random
import sys
import tempfile
from typing import Final, Literal, TypedDict


BRAIN_APHORISMS_ENV_VAR: Final[str] = "BRAIN_APHORISMS_PATH"
ActionType = Literal["random", "add"]


class AphorismArgs(argparse.Namespace):
    """Typed CLI arguments parsed by argparse."""

    action: ActionType
    file: str | None
    text: str | None
    author: list[str] | None
    source: str | None
    imagesrc: str | None


class AphorismEntry(TypedDict, total=False):
    """Normalized schema of a single aphorism entry."""

    text: str
    author: list[str]
    source: str
    imagesrc: str


def _resolve_json_path(file_override: str | None) -> str:
    """Resolve the aphorisms JSON file path from `--file` or `${BRAIN_APHORISMS_PATH}`."""
    if file_override and file_override.strip():
        return file_override.strip()

    env_dir = (os.environ.get(BRAIN_APHORISMS_ENV_VAR) or "").strip()
    if not env_dir or "${" in env_dir:
        raise ValueError(
            f"Neither --file nor '{BRAIN_APHORISMS_ENV_VAR}' is set. "
            "Configure the environment variable or pass --file."
        )
    return os.path.join(env_dir, "aphorisms.json")


def _parse_aphorisms(raw: object) -> list[AphorismEntry]:
    """Validate and normalize a decoded JSON array into `AphorismEntry` objects."""
    if not isinstance(raw, list):
        raise ValueError("Expected a JSON array of aphorisms.")
    entries: list[AphorismEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        item_dict: dict[str, object] = {str(k): v for k, v in item.items()}
        entry: AphorismEntry = {}
        text = item_dict.get("text")
        if isinstance(text, str):
            entry["text"] = text
        authors = item_dict.get("author")
        if isinstance(authors, list):
            entry["author"] = [str(a) for a in authors]
        elif isinstance(authors, str):
            entry["author"] = [authors]
        source = item_dict.get("source")
        if isinstance(source, str):
            entry["source"] = source
        imagesrc = item_dict.get("imagesrc")
        if isinstance(imagesrc, str):
            entry["imagesrc"] = imagesrc
        entries.append(entry)
    return entries


def _load_aphorisms(json_file_path: str, *, allow_missing: bool) -> list[AphorismEntry]:
    """Read and parse aphorisms from disk, failing closed on corruption."""
    if not os.path.isfile(json_file_path):
        if allow_missing:
            return []
        raise FileNotFoundError(f"The aphorisms file was not found at '{json_file_path}'.")

    with open(json_file_path, "r", encoding="utf-8") as handle:
        raw_data: object = json.load(handle)
    return _parse_aphorisms(raw_data)


def _save_aphorisms(json_file_path: str, entries: Sequence[AphorismEntry]) -> None:
    """Atomically write aphorisms JSON to disk, creating parent directories if needed."""
    parent_dir = os.path.dirname(os.path.abspath(json_file_path)) or "."
    tmp_path: str | None = None
    try:
        os.makedirs(parent_dir, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent_dir,
            prefix=".aphorisms.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(list(entries), tmp_file, indent=2, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, json_file_path)
    except OSError:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with explicit named flags."""
    parser = argparse.ArgumentParser(
        description=(
            "Retrieve a random aphorism or safely append a new aphorism to "
            "${BRAIN_APHORISMS_PATH}/aphorisms.json."
        )
    )
    parser.add_argument(
        "--action",
        choices=["random", "add"],
        default="random",
        help="Action to perform: 'random' (default) or 'add'.",
    )
    parser.add_argument(
        "--file",
        default=None,
        help="Optional explicit path to aphorisms.json (defaults to ${BRAIN_APHORISMS_PATH}/aphorisms.json).",
    )
    parser.add_argument(
        "--text",
        default=None,
        help="Quote/aphorism text (required when --action add).",
    )
    parser.add_argument(
        "--author",
        action="append",
        default=None,
        help="Author name (repeatable; used when --action add).",
    )
    parser.add_argument(
        "--source",
        default=None,
        help="Optional source context or URL (used when --action add).",
    )
    parser.add_argument(
        "--imagesrc",
        default=None,
        help="Optional saved image filename in sources/ (used when --action add).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an explicit shell exit status."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=AphorismArgs())

    try:
        json_file_path = _resolve_json_path(args.file)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.action == "add":
        if not args.text or not args.text.strip():
            print("Error: --text is required when --action is 'add'.", file=sys.stderr)
            return 1
        try:
            aphorisms = _load_aphorisms(json_file_path, allow_missing=True)
        except (json.JSONDecodeError, ValueError, OSError) as exc:
            print(f"Error: Failed to load '{json_file_path}': {exc}", file=sys.stderr)
            return 1

        new_entry: AphorismEntry = {
            "text": args.text.strip(),
            "author": [a.strip() for a in (args.author or []) if a.strip()],
        }
        if args.source and args.source.strip():
            new_entry["source"] = args.source.strip()
        if args.imagesrc and args.imagesrc.strip():
            new_entry["imagesrc"] = args.imagesrc.strip()

        aphorisms.append(new_entry)
        try:
            _save_aphorisms(json_file_path, aphorisms)
        except OSError as exc:
            print(f"Error: Failed to write '{json_file_path}': {exc}", file=sys.stderr)
            return 1

        print(f"Aphorism saved successfully ({len(aphorisms)} total).")
        return 0

    # Default action: 'random'
    try:
        aphorisms = _load_aphorisms(json_file_path, allow_missing=False)
    except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not aphorisms:
        print("Error: The aphorisms list is empty.", file=sys.stderr)
        return 1

    random_entry = random.choice(aphorisms)
    text = random_entry.get("text", "Unknown quote")
    authors = random_entry.get("author", [])
    source = random_entry.get("source", "")
    author_str = ", ".join(authors) if authors else "Unknown Author"

    output = f'"{text}"\n- {author_str}'
    if source:
        output += f" ({source})"
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

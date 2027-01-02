#!/usr/bin/env python3
"""Check for and download new chapters of Surviving The Game as a Barbarian."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Final, TypedDict, cast

# Allow importing sibling module regardless of cwd
sys.path.insert(0, str(Path(__file__).resolve().parent))

from toongod_client import (  # noqa: E402
    SERIES_URL,
    ChapterInfo,
    DownloadResult,
    chapter_folder_name,
    close_camofox_session,
    download_chapter_images,
    fetch_available_chapters,
    fetch_chapter_image_urls,
    parse_chapter_sort_key,
)

# Constants for chapter directory matching and series metadata
CHAPTER_DIR_RE: Final[re.Pattern[str]] = re.compile(r"^chapter-(\d+(?:-\d+)?)$", re.IGNORECASE)
SERIES_TITLE: Final[str] = "Surviving The Game as a Barbarian"


class SyncState(TypedDict):
    """Persistent synchronization state stored in state.json."""

    series: str
    series_url: str
    last_downloaded: str | None
    last_downloaded_folder: str | None
    chapters_on_disk: int
    last_checked_at: str | None
    last_downloaded_at: str | None


class DownloadedChapterEntry(TypedDict):
    """Summary entry for a successfully downloaded chapter."""

    chapter: str
    folder: str
    images: int
    mb: float


class _FailedChapterRequired(TypedDict):
    """Required key shared by all failed chapter summary entries."""

    chapter: str


class FailedChapterEntry(_FailedChapterRequired, total=False):
    """Summary entry for a chapter that failed or downloaded partially."""

    error: str
    downloaded: int
    expected: int
    errors: list[str]


class _SyncSummaryRequired(TypedDict):
    """Required keys always present in the machine-readable JSON summary."""

    series_dir: str
    state_file: str
    last_downloaded_before: str | None
    latest_online: str
    new_chapters_found: list[str]
    downloaded: list[DownloadedChapterEntry]
    failed: list[FailedChapterEntry]


class SyncSummary(_SyncSummaryRequired, total=False):
    """Machine-readable run summary emitted with --json."""

    last_downloaded_after: str | None


class SyncArgs(argparse.Namespace):
    """Strictly typed argparse Namespace for CLI options."""

    check_only: bool = False
    delay: int = 60
    max_chapters: int = 0
    chapter: str | None = None
    force: bool = False
    json: bool = False
    notify: bool = False


def now_iso() -> str:
    """Return the current UTC timestamp formatted in ISO-8601 without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_series_dir() -> Path:
    """Resolve the series folder dynamically from BRAIN_MANGA_PATH."""
    # Read the manga BRAIN root from the declared environment variable (no hardcoded fallback)
    manga_root = os.environ.get("BRAIN_MANGA_PATH", "").strip()
    if not manga_root:
        raise RuntimeError(
            "Missing required environment variable BRAIN_MANGA_PATH. "
            "Set BRAIN_MANGA_PATH to your manga BRAIN directory before running this script."
        )
    return Path(manga_root).expanduser() / "survive-as-barbarian"


def _has_downloaded_files(chapter_dir: Path) -> bool:
    """Return True if chapter_dir contains at least one finalized (non-hidden, non-tmp) file."""
    if not chapter_dir.is_dir():
        return False
    return any(
        f.is_file() and not f.name.startswith(".") and not f.name.endswith(".tmp")
        for f in chapter_dir.iterdir()
    )


def scan_downloaded_chapters(series_dir: Path) -> list[str]:
    """Discover existing non-empty chapter-* directories on disk, sorted ascending."""
    if not series_dir.is_dir():
        return []

    found: list[str] = []
    for entry in series_dir.iterdir():
        if not entry.is_dir():
            continue
        match = CHAPTER_DIR_RE.match(entry.name)
        if not match:
            continue
        # Only count directories that contain at least one finalized (non-hidden, non-tmp) file
        if _has_downloaded_files(entry):
            # Normalize leading zeros: '001' -> '1', '175-5' -> '175-5'
            parts = match.group(1).split("-")
            norm = str(int(parts[0])) + (f"-{'-'.join(parts[1:])}" if len(parts) > 1 else "")
            found.append(norm)

    return sorted(found, key=parse_chapter_sort_key)


def _opt_str(data: dict[str, object], key: str, default: str | None = None) -> str | None:
    """Safely extract an optional string field from a decoded JSON object."""
    value = data.get(key)
    if value is None:
        return default
    if isinstance(value, str):
        return value
    return str(value)


def _req_str(data: dict[str, object], key: str, default: str) -> str:
    """Safely extract a required string field from a decoded JSON object."""
    value = data.get(key)
    return value if isinstance(value, str) and value else default


def _req_int(data: dict[str, object], key: str, default: int) -> int:
    """Safely extract an integer field from a decoded JSON object."""
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return default


def load_state(series_dir: Path, state_path: Path) -> SyncState:
    """Load state.json or bootstrap it from existing chapter folders on disk."""
    on_disk = scan_downloaded_chapters(series_dir)

    if state_path.is_file():
        try:
            raw_obj: object = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Failed to read state file {state_path}: {exc}") from exc

        if not isinstance(raw_obj, dict):
            raise RuntimeError(f"State file {state_path} must contain a JSON object.")

        # Narrow keys into a dict[str, object] and validate every field
        raw_dict = cast(dict[object, object], raw_obj)
        raw_map: dict[str, object] = {str(k): v for k, v in raw_dict.items()}
        state = SyncState(
            series=_req_str(raw_map, "series", SERIES_TITLE),
            series_url=_req_str(raw_map, "series_url", SERIES_URL),
            last_downloaded=_opt_str(raw_map, "last_downloaded"),
            last_downloaded_folder=_opt_str(raw_map, "last_downloaded_folder"),
            chapters_on_disk=_req_int(raw_map, "chapters_on_disk", len(on_disk)),
            last_checked_at=_opt_str(raw_map, "last_checked_at"),
            last_downloaded_at=_opt_str(raw_map, "last_downloaded_at"),
        )
    else:
        last_label = on_disk[-1] if on_disk else None
        state = SyncState(
            series=SERIES_TITLE,
            series_url=SERIES_URL,
            last_downloaded=last_label,
            last_downloaded_folder=chapter_folder_name(last_label) if last_label else None,
            chapters_on_disk=len(on_disk),
            last_checked_at=None,
            last_downloaded_at=None,
        )

    # Never fall behind what is already present on disk
    if on_disk:
        disk_max = on_disk[-1]
        cur = state["last_downloaded"]
        if cur is None or parse_chapter_sort_key(disk_max) > parse_chapter_sort_key(cur):
            state["last_downloaded"] = disk_max
            state["last_downloaded_folder"] = chapter_folder_name(disk_max)

    state["chapters_on_disk"] = len(on_disk)
    return state


def save_state(state_path: Path, state: SyncState) -> None:
    """Atomically write state.json to disk."""
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = state_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, state_path)
    except OSError as exc:
        raise RuntimeError(f"Failed to write state file {state_path}: {exc}") from exc


def _emit_fatal_error(args: SyncArgs, prefix: str, message: str) -> None:
    """Report a fatal error to stderr and, if requested, formatted to stdout."""
    print(f"ERROR ({prefix}): {message}", file=sys.stderr)
    if args.notify:
        print(f"**{SERIES_TITLE}** — {prefix}: {message}")
    elif args.json:
        print(json.dumps({"error": message}, indent=2))


async def run(args: SyncArgs) -> int:
    """Execute the chapter check/download workflow and return an exit status code."""
    # Validate required storage environment variable before touching disk or network
    try:
        series_dir = get_series_dir()
    except RuntimeError as exc:
        _emit_fatal_error(args, "errore configurazione", str(exc))
        return 1

    state_path = series_dir / "state.json"
    try:
        state = load_state(series_dir, state_path)
    except (RuntimeError, ValueError) as exc:
        _emit_fatal_error(args, "errore lettura stato", str(exc))
        return 1

    # Validate --chapter syntax locally before issuing any network request
    target_key: tuple[int, int] | None = None
    if args.chapter:
        try:
            target_key = parse_chapter_sort_key(args.chapter)
        except ValueError as exc:
            _emit_fatal_error(args, "capitolo non valido", str(exc))
            return 1

    try:
        available: list[ChapterInfo] = await fetch_available_chapters(SERIES_URL)
    except Exception as exc:
        _emit_fatal_error(args, "errore controllo nuovi capitoli", str(exc))
        return 1

    latest_online = available[-1]
    state["last_checked_at"] = now_iso()

    pending: list[ChapterInfo]
    if target_key is not None:
        pending = [c for c in available if (c["major"], c["minor"]) == target_key]
        if not pending:
            msg = f"Chapter {args.chapter} not found on <{SERIES_URL}>"
            _emit_fatal_error(args, "capitolo non trovato", msg)
            return 1
    else:
        last_dl = state["last_downloaded"]
        if args.force or last_dl is None:
            pending = list(available)
        else:
            last_key = parse_chapter_sort_key(last_dl)
            pending = [c for c in available if (c["major"], c["minor"]) > last_key]

    if args.max_chapters > 0:
        pending = pending[: args.max_chapters]

    summary: SyncSummary = {
        "series_dir": str(series_dir),
        "state_file": str(state_path),
        "last_downloaded_before": state["last_downloaded"],
        "latest_online": latest_online["label"],
        "new_chapters_found": [c["label"] for c in pending],
        "downloaded": [],
        "failed": [],
    }

    quiet = args.json or args.notify

    if args.check_only or not pending:
        try:
            save_state(state_path, state)
        except RuntimeError as exc:
            _emit_fatal_error(args, "errore salvataggio stato", str(exc))
            return 1

        if args.notify:
            return 0
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(f"Last downloaded: {state['last_downloaded'] or 'none'}")
            print(f"Latest online:   {latest_online['label']} (<{latest_online['url']}>)")
            if pending:
                print(f"New available ({len(pending)}): {', '.join(c['label'] for c in pending)}")
            else:
                print("Up to date — no new chapters available.")
        return 0

    for idx, ch in enumerate(pending):
        out_dir = series_dir / ch["folder"]
        if not args.force and _has_downloaded_files(out_dir):
            if not quiet:
                print(f"[{ch['folder']}] Already exists on disk — skipping (use --force to overwrite).")
            continue

        if not quiet:
            print(f"[{ch['folder']}] Fetching <{ch['url']}> ...", flush=True)

        try:
            img_urls = await fetch_chapter_image_urls(ch["url"])
            result: DownloadResult = download_chapter_images(img_urls, out_dir)
        except Exception as exc:
            summary["failed"].append(FailedChapterEntry(chapter=ch["label"], error=str(exc)))
            if not quiet:
                print(f"[{ch['folder']}] FAILED: {exc}", flush=True)
            continue

        if result["errors"] or result["downloaded"] != result["expected"]:
            summary["failed"].append(
                FailedChapterEntry(
                    chapter=ch["label"],
                    downloaded=result["downloaded"],
                    expected=result["expected"],
                    errors=result["errors"][:3],
                )
            )
            if not quiet:
                print(
                    f"[{ch['folder']}] PARTIAL: {result['downloaded']}/{result['expected']} imgs "
                    f"({result['errors'][:2]})",
                    flush=True,
                )
        else:
            mb = result["bytes"] / (1024 * 1024)
            summary["downloaded"].append(
                DownloadedChapterEntry(
                    chapter=ch["label"],
                    folder=ch["folder"],
                    images=result["downloaded"],
                    mb=round(mb, 2),
                )
            )
            cur = state["last_downloaded"]
            if cur is None or (ch["major"], ch["minor"]) > parse_chapter_sort_key(cur):
                state["last_downloaded"] = ch["label"]
                state["last_downloaded_folder"] = ch["folder"]
            state["last_downloaded_at"] = now_iso()
            state["chapters_on_disk"] = len(scan_downloaded_chapters(series_dir))
            try:
                save_state(state_path, state)
            except RuntimeError as exc:
                _emit_fatal_error(args, "errore salvataggio stato", str(exc))
                return 1
            if not quiet:
                print(
                    f"[{ch['folder']}] OK: {result['downloaded']}/{result['expected']} imgs, {mb:.1f} MB",
                    flush=True,
                )

        if idx < len(pending) - 1 and args.delay > 0:
            if not quiet:
                print(f"Waiting {args.delay}s before next chapter...", flush=True)
            await asyncio.sleep(args.delay)

    summary["last_downloaded_after"] = state["last_downloaded"]
    try:
        save_state(state_path, state)
    except RuntimeError as exc:
        _emit_fatal_error(args, "errore salvataggio stato", str(exc))
        return 1

    if args.notify:
        lines: list[str] = []
        if summary["downloaded"]:
            lines.append(f"**{SERIES_TITLE}** — nuovi capitoli scaricati:")
            for item in summary["downloaded"]:
                lines.append(f"- `{item['folder']}`: {item['images']} immagini ({item['mb']:.1f} MB)")
        if summary["failed"]:
            if lines:
                lines.append("")
            lines.append("**Errori download:**")
            for err in summary["failed"]:
                detail = err.get("error") or f"{err.get('downloaded', 0)}/{err.get('expected', 0)} immagini"
                lines.append(f"- chapter-{err['chapter']}: {detail}")
        if lines:
            print("\n".join(lines))
    elif args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"\nDone: downloaded={len(summary['downloaded'])}, failed={len(summary['failed'])}, "
            f"last_downloaded={state['last_downloaded']}"
        )

    return 1 if summary["failed"] else 0


def parse_args(argv: Sequence[str] | None = None) -> SyncArgs:
    """Build the CLI argument parser and return a strictly typed SyncArgs instance."""
    parser = argparse.ArgumentParser(
        description="Sync Surviving The Game as a Barbarian chapters from ToonGod into BRAIN."
    )
    parser.add_argument("--check-only", action="store_true", help="Check for new chapters without downloading.")
    parser.add_argument("--delay", type=int, default=60, help="Seconds to wait between chapters (default: 60).")
    parser.add_argument("--max-chapters", type=int, default=0, help="Optional max number of new chapters to download.")
    parser.add_argument("--chapter", type=str, default=None, help="Download a specific chapter label (e.g. 175).")
    parser.add_argument("--force", action="store_true", help="Overwrite chapters already on disk.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON summary.")
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Cron-friendly mode: print nothing if no new chapters, otherwise print a concise summary.",
    )
    return parser.parse_args(argv, namespace=SyncArgs())


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    try:
        return asyncio.run(run(args))
    finally:
        close_camofox_session()


if __name__ == "__main__":
    raise SystemExit(main())

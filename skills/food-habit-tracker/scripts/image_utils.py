#!/usr/bin/env python3
"""Extract the best available timestamp from a meal image file."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime, tzinfo
import json
import os
from pathlib import Path
import sys
from types import TracebackType
from typing import Final, Literal, Protocol, TypedDict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

EXIF_IFD_TAG: Final[int] = 0x8769
EXIF_DATETIME_ORIGINAL: Final[int] = 36867
EXIF_DATETIME: Final[int] = 306
EXIF_DATE_FORMAT: Final[str] = "%Y:%m:%d %H:%M:%S"

TimestampSource = Literal["exif", "file_mtime"]


class ImageTimestamp(TypedDict):
    path: str
    timestamp: str
    source: TimestampSource


class ImageArgs(argparse.Namespace):
    image: str
    timezone: str


class _ExifMap(Protocol):
    def get(self, key: int, default: object = None) -> object: ...
    def get_ifd(self, key: int) -> _ExifMap: ...


class _PilImage(Protocol):
    def __enter__(self) -> _PilImage: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None: ...
    def getexif(self) -> _ExifMap: ...


class _PilImageModule(Protocol):
    def open(self, fp: Path) -> _PilImage: ...


def resolve_timezone(tz_name: str) -> tzinfo | None:
    """Returns a ZoneInfo timezone when available, or None (with a stderr warning) to use system local time."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        print(
            f"Warning: timezone '{tz_name}' not found (install tzdata or check IANA name); "
            "falling back to system local time.",
            file=sys.stderr,
        )
        return None


def _read_exif_datetime(image_path: Path, tz: tzinfo | None) -> str | None:
    """Attempts to read EXIF DateTimeOriginal (or DateTime) using Pillow if installed."""
    try:
        from PIL import Image  # type: ignore[import-not-found]
    except ImportError:
        return None

    pil_image: _PilImageModule = Image
    try:
        with pil_image.open(image_path) as img:
            exif = img.getexif()
            if not exif:
                return None
            raw_dt: object = None
            try:
                exif_ifd = exif.get_ifd(EXIF_IFD_TAG)
                raw_dt = exif_ifd.get(EXIF_DATETIME_ORIGINAL)
            except (AttributeError, KeyError, ValueError):
                raw_dt = None
            if not raw_dt:
                raw_dt = exif.get(EXIF_DATETIME_ORIGINAL) or exif.get(EXIF_DATETIME)
            if not isinstance(raw_dt, str) or not raw_dt.strip():
                return None
            dt = datetime.strptime(raw_dt.strip(), EXIF_DATE_FORMAT)
            if tz is not None:
                dt = dt.replace(tzinfo=tz)
            return dt.isoformat(timespec="seconds")
    except (OSError, ValueError):
        return None


def get_image_timestamp(image_path: str | Path, tz_name: str = "Europe/Rome") -> ImageTimestamp:
    """
    Extracts the best possible timestamp from an existing image file:
    1. EXIF DateTimeOriginal / DateTime (when Pillow is available and EXIF is present)
    2. File modification time on disk
    Raises FileNotFoundError if image_path does not exist or is not a file.
    """
    path = Path(image_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")

    tz = resolve_timezone(tz_name)

    exif_ts = _read_exif_datetime(path, tz)
    if exif_ts is not None:
        return {
            "path": str(path),
            "timestamp": exif_ts,
            "source": "exif",
        }

    mtime = os.path.getmtime(path)
    dt = datetime.fromtimestamp(mtime, tz=tz) if tz is not None else datetime.fromtimestamp(mtime)
    return {
        "path": str(path),
        "timestamp": dt.isoformat(timespec="seconds"),
        "source": "file_mtime",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract the best available timestamp (EXIF or mtime) from an image file.",
    )
    parser.add_argument(
        "--image",
        required=True,
        help="Path to the image file.",
    )
    parser.add_argument(
        "--timezone",
        default="Europe/Rome",
        help="IANA timezone name for timestamp localization (default: Europe/Rome).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv, namespace=ImageArgs())
    try:
        result = get_image_timestamp(args.image, tz_name=args.timezone)
    except OSError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

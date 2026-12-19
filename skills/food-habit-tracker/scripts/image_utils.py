#!/usr/bin/env python3
"""Extract the best available timestamp from a meal image file (stdlib only)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime, tzinfo
import json
import os
from pathlib import Path
import sys
from typing import BinaryIO, Final, Literal, TypedDict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

EXIF_HEADER_PREFIX: Final[bytes] = b"Exif\x00\x00"
PNG_SIGNATURE: Final[bytes] = b"\x89PNG\r\n\x1a\n"
EXIF_IFD_TAG: Final[int] = 0x8769
EXIF_DATETIME_ORIGINAL: Final[int] = 0x9003
EXIF_DATETIME_DIGITIZED: Final[int] = 0x9004
EXIF_DATETIME: Final[int] = 0x0132
TIFF_TYPE_ASCII: Final[int] = 2
TIFF_TYPE_LONG: Final[int] = 4
TIFF_TYPE_IFD: Final[int] = 13
EXIF_DATE_FORMAT: Final[str] = "%Y:%m:%d %H:%M:%S"

MAX_EXIF_BYTES: Final[int] = 2 * 1024 * 1024
MAX_CONTAINER_CHUNKS: Final[int] = 512
MAX_IFD_ENTRIES: Final[int] = 512
MAX_ASCII_DATETIME_BYTES: Final[int] = 64

ByteOrder = Literal["little", "big"]
TimestampSource = Literal["exif", "file_mtime"]


class ImageTimestamp(TypedDict):
    path: str
    timestamp: str
    source: TimestampSource


class ImageArgs(argparse.Namespace):
    image: str
    timezone: str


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


def _read_u16(data: bytes, offset: int, byteorder: ByteOrder) -> int:
    return int.from_bytes(data[offset : offset + 2], byteorder=byteorder)


def _read_u32(data: bytes, offset: int, byteorder: ByteOrder) -> int:
    return int.from_bytes(data[offset : offset + 4], byteorder=byteorder)


def _parse_exif_datetime_str(raw_dt: str, tz: tzinfo | None) -> str | None:
    try:
        dt = datetime.strptime(raw_dt.strip(), EXIF_DATE_FORMAT)
    except ValueError:
        return None
    if tz is not None:
        dt = dt.replace(tzinfo=tz)
    return dt.isoformat(timespec="seconds")


def _parse_ifd(
    tiff_data: bytes,
    offset: int,
    byteorder: ByteOrder,
) -> tuple[dict[int, str], int | None]:
    """Parses datetime ASCII tags and the Exif SubIFD pointer from a single TIFF IFD."""
    data_len = len(tiff_data)
    if offset < 0 or offset + 2 > data_len:
        return {}, None

    num_entries = _read_u16(tiff_data, offset, byteorder)
    limit = min(num_entries, MAX_IFD_ENTRIES)
    ascii_tags: dict[int, str] = {}
    exif_subifd_offset: int | None = None

    for idx in range(limit):
        entry_pos = offset + 2 + idx * 12
        if entry_pos + 12 > data_len:
            break

        tag = _read_u16(tiff_data, entry_pos, byteorder)
        field_type = _read_u16(tiff_data, entry_pos + 2, byteorder)
        count = _read_u32(tiff_data, entry_pos + 4, byteorder)
        val_field = tiff_data[entry_pos + 8 : entry_pos + 12]

        if tag == EXIF_IFD_TAG and field_type in (TIFF_TYPE_LONG, TIFF_TYPE_IFD) and count == 1:
            exif_subifd_offset = int.from_bytes(val_field, byteorder=byteorder)
        elif (
            tag in (EXIF_DATETIME_ORIGINAL, EXIF_DATETIME_DIGITIZED, EXIF_DATETIME)
            and field_type == TIFF_TYPE_ASCII
            and 0 < count <= MAX_ASCII_DATETIME_BYTES
        ):
            if count <= 4:
                raw_bytes = val_field[:count]
            else:
                val_offset = int.from_bytes(val_field, byteorder=byteorder)
                if val_offset + count > data_len:
                    continue
                raw_bytes = tiff_data[val_offset : val_offset + count]
            text = raw_bytes.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
            if text:
                ascii_tags[tag] = text

    return ascii_tags, exif_subifd_offset


def _extract_exif_datetime_from_tiff(tiff_data: bytes, tz: tzinfo | None) -> str | None:
    """Extracts EXIF DateTimeOriginal / DateTimeDigitized / DateTime from raw TIFF bytes."""
    if len(tiff_data) < 8:
        return None

    byte_mark = tiff_data[0:2]
    byteorder: ByteOrder
    if byte_mark == b"II":
        byteorder = "little"
    elif byte_mark == b"MM":
        byteorder = "big"
    else:
        return None

    if _read_u16(tiff_data, 2, byteorder) != 42:
        return None

    ifd0_offset = _read_u32(tiff_data, 4, byteorder)
    ifd0_tags, subifd_offset = _parse_ifd(tiff_data, ifd0_offset, byteorder)

    subifd_tags: dict[int, str] = {}
    if subifd_offset is not None and subifd_offset != ifd0_offset:
        subifd_tags, _ = _parse_ifd(tiff_data, subifd_offset, byteorder)

    candidates = (
        subifd_tags.get(EXIF_DATETIME_ORIGINAL),
        ifd0_tags.get(EXIF_DATETIME_ORIGINAL),
        subifd_tags.get(EXIF_DATETIME_DIGITIZED),
        ifd0_tags.get(EXIF_DATETIME),
    )
    for raw_dt in candidates:
        if raw_dt is None:
            continue
        parsed = _parse_exif_datetime_str(raw_dt, tz)
        if parsed is not None:
            return parsed
    return None


def _extract_tiff_from_jpeg(fp: BinaryIO) -> bytes | None:
    """Scans JPEG segments after SOI (0xFFD8) and returns the first APP1 Exif TIFF payload."""
    fp.seek(2)
    for _ in range(MAX_CONTAINER_CHUNKS):
        byte = fp.read(1)
        if not byte or byte != b"\xff":
            return None

        # Skip any fill 0xFF bytes before the marker code.
        marker_byte = fp.read(1)
        while marker_byte == b"\xff":
            marker_byte = fp.read(1)
        if not marker_byte:
            return None

        marker = marker_byte[0]
        # Stop at End Of Image (0xD9) or Start Of Scan (0xDA).
        if marker in (0xD9, 0xDA):
            return None
        # Standalone markers without a length field.
        if marker in (0x00, 0x01) or 0xD0 <= marker <= 0xD8:
            continue

        len_bytes = fp.read(2)
        if len(len_bytes) < 2:
            return None
        seg_len = int.from_bytes(len_bytes, byteorder="big")
        if seg_len < 2:
            return None
        payload_len = seg_len - 2

        if marker == 0xE1:
            payload = fp.read(payload_len)
            if len(payload) < payload_len:
                return None
            if payload.startswith(EXIF_HEADER_PREFIX):
                return payload[len(EXIF_HEADER_PREFIX) :]
        else:
            fp.seek(payload_len, os.SEEK_CUR)
    return None


def _extract_tiff_from_png(fp: BinaryIO) -> bytes | None:
    """Scans PNG chunks after the 8-byte signature for an eXIf chunk."""
    fp.seek(len(PNG_SIGNATURE))
    for _ in range(MAX_CONTAINER_CHUNKS):
        header = fp.read(8)
        if len(header) < 8:
            return None
        chunk_len = int.from_bytes(header[0:4], byteorder="big")
        chunk_type = header[4:8]
        if chunk_type == b"eXIf":
            if 0 < chunk_len <= MAX_EXIF_BYTES:
                data = fp.read(chunk_len)
                return data if len(data) == chunk_len else None
            return None
        if chunk_type == b"IEND":
            return None
        fp.seek(chunk_len + 4, os.SEEK_CUR)
    return None


def _extract_tiff_from_webp(fp: BinaryIO) -> bytes | None:
    """Scans WebP RIFF chunks after the 12-byte header for an EXIF chunk."""
    fp.seek(12)
    for _ in range(MAX_CONTAINER_CHUNKS):
        header = fp.read(8)
        if len(header) < 8:
            return None
        chunk_id = header[0:4]
        chunk_size = int.from_bytes(header[4:8], byteorder="little")
        padded_size = chunk_size + (chunk_size & 1)
        if chunk_id == b"EXIF":
            if 0 < chunk_size <= MAX_EXIF_BYTES:
                payload = fp.read(chunk_size)
                if len(payload) < chunk_size:
                    return None
                if payload.startswith(EXIF_HEADER_PREFIX):
                    return payload[len(EXIF_HEADER_PREFIX) :]
                return payload
            return None
        fp.seek(padded_size, os.SEEK_CUR)
    return None


def _read_exif_datetime(image_path: Path, tz: tzinfo | None) -> str | None:
    """Reads EXIF DateTimeOriginal (or DateTime) from JPEG, PNG, WebP, or TIFF using stdlib only."""
    try:
        with image_path.open("rb") as fp:
            magic = fp.read(12)
            tiff_data: bytes | None = None
            if magic.startswith(b"\xff\xd8"):
                tiff_data = _extract_tiff_from_jpeg(fp)
            elif magic.startswith(PNG_SIGNATURE):
                tiff_data = _extract_tiff_from_png(fp)
            elif len(magic) >= 12 and magic[0:4] == b"RIFF" and magic[8:12] == b"WEBP":
                tiff_data = _extract_tiff_from_webp(fp)
            elif magic.startswith((b"II\x2a\x00", b"MM\x00\x2a")):
                fp.seek(0)
                tiff_data = fp.read(MAX_EXIF_BYTES)
    except OSError:
        return None

    if not tiff_data:
        return None
    return _extract_exif_datetime_from_tiff(tiff_data, tz)


def get_image_timestamp(image_path: str | Path, tz_name: str = "Europe/Rome") -> ImageTimestamp:
    """
    Extracts the best possible timestamp from an existing image file:
    1. EXIF DateTimeOriginal / DateTimeDigitized / DateTime (JPEG, PNG, WebP, TIFF via stdlib)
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

#!/usr/bin/env python3
"""Unit tests for food-habit-tracker scripts."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Literal
import unittest

ByteOrder = Literal["little", "big"]


def _parse_json_object(raw: str) -> dict[str, object]:
    """Parses a JSON object string into a typed dict[str, object]."""
    loaded: object = json.loads(raw)
    if not isinstance(loaded, dict):
        raise AssertionError(f"Expected JSON object, got {type(loaded).__name__}")
    result: dict[str, object] = {}
    for key, value in loaded.items():
        if not isinstance(key, str):
            raise AssertionError(f"Expected string JSON key, got {type(key).__name__}")
        result[key] = value
    return result


def _u16(val: int, byteorder: ByteOrder) -> bytes:
    return val.to_bytes(2, byteorder=byteorder)


def _u32(val: int, byteorder: ByteOrder) -> bytes:
    return val.to_bytes(4, byteorder=byteorder)


def _build_tiff_exif(
    *,
    byteorder: ByteOrder = "little",
    datetime_original: str | None = None,
    datetime_ifd0: str | None = None,
) -> bytes:
    """Builds a valid minimal TIFF payload containing IFD0 and optional Exif SubIFD datetime tags."""
    header = (b"II" if byteorder == "little" else b"MM") + _u16(42, byteorder) + _u32(8, byteorder)

    ifd0_entries_count = (1 if datetime_ifd0 is not None else 0) + (1 if datetime_original is not None else 0)
    ifd0_size = 2 + ifd0_entries_count * 12 + 4
    cursor = 8 + ifd0_size

    data_blobs: list[bytes] = []
    ifd0_raw_entries: list[bytes] = []

    if datetime_ifd0 is not None:
        encoded = datetime_ifd0.encode("ascii") + b"\x00"
        ifd0_raw_entries.append(
            _u16(0x0132, byteorder)
            + _u16(2, byteorder)
            + _u32(len(encoded), byteorder)
            + _u32(cursor, byteorder)
        )
        data_blobs.append(encoded)
        cursor += len(encoded)

    subifd_bytes = b""
    if datetime_original is not None:
        subifd_offset = cursor
        ifd0_raw_entries.append(
            _u16(0x8769, byteorder)
            + _u16(4, byteorder)
            + _u32(1, byteorder)
            + _u32(subifd_offset, byteorder)
        )
        encoded_orig = datetime_original.encode("ascii") + b"\x00"
        subifd_size = 2 + 12 + 4
        orig_value_offset = subifd_offset + subifd_size
        subifd_bytes = (
            _u16(1, byteorder)
            + _u16(0x9003, byteorder)
            + _u16(2, byteorder)
            + _u32(len(encoded_orig), byteorder)
            + _u32(orig_value_offset, byteorder)
            + _u32(0, byteorder)
            + encoded_orig
        )

    ifd0 = _u16(ifd0_entries_count, byteorder) + b"".join(ifd0_raw_entries) + _u32(0, byteorder)
    return header + ifd0 + b"".join(data_blobs) + subifd_bytes


def _build_jpeg_with_exif(tiff_payload: bytes, *, include_preceding_segments: bool = False) -> bytes:
    """Wraps a TIFF EXIF payload inside a minimal JPEG container."""
    parts: list[bytes] = [b"\xff\xd8"]
    if include_preceding_segments:
        # APP0 JFIF stub
        app0_body = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        parts.append(b"\xff\xe0" + (len(app0_body) + 2).to_bytes(2, "big") + app0_body)
        # Non-EXIF APP1 (XMP) before EXIF APP1
        xmp_body = b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>"
        parts.append(b"\xff\xe1" + (len(xmp_body) + 2).to_bytes(2, "big") + xmp_body)

    exif_body = b"Exif\x00\x00" + tiff_payload
    parts.append(b"\xff\xff\xe1" + (len(exif_body) + 2).to_bytes(2, "big") + exif_body)
    parts.append(b"\xff\xd9")
    return b"".join(parts)


def _build_png_with_exif(tiff_payload: bytes) -> bytes:
    """Wraps a TIFF EXIF payload inside a minimal PNG container with an eXIf chunk."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4, "big") + ctype + data + b"\x00\x00\x00\x00"

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", b"\x00" * 13)
        + chunk(b"eXIf", tiff_payload)
        + chunk(b"IEND", b"")
    )


def _build_webp_with_exif(tiff_payload: bytes) -> bytes:
    """Wraps a TIFF EXIF payload inside a minimal WebP RIFF container (including odd-length padding)."""
    vp8x_data = b"\x00\x00\x00"  # Odd length (3 bytes) to exercise RIFF padding alignment
    vp8x_chunk = b"VP8X" + len(vp8x_data).to_bytes(4, "little") + vp8x_data + b"\x00"
    exif_body = b"Exif\x00\x00" + tiff_payload
    exif_pad = b"\x00" if len(exif_body) % 2 == 1 else b""
    exif_chunk = b"EXIF" + len(exif_body).to_bytes(4, "little") + exif_body + exif_pad
    body = b"WEBP" + vp8x_chunk + exif_chunk
    return b"RIFF" + len(body).to_bytes(4, "little") + body


class TestFoodHabitTracker(unittest.TestCase):
    tmp: tempfile.TemporaryDirectory[str]
    root: Path
    env: dict[str, str]
    log_script: str
    img_script: str

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "food-tracker"
        self.env = {
            "PATH": os.defpath,
            "BRAIN_FOODTRACKER_PATH": str(self.root),
        }
        scripts_dir = Path(__file__).resolve().parent
        self.log_script = str(scripts_dir / "log_meal.py")
        self.img_script = str(scripts_dir / "image_utils.py")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(
        self,
        script: str,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, script, *args],
            env=env if env is not None else self.env,
            capture_output=True,
            text=True,
        )

    def test_missing_env_var_fails_gracefully(self) -> None:
        res = self.run_cli(
            self.log_script,
            "--summary", "Caffè e brioche",
            env={"PATH": os.defpath},
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("BRAIN_FOODTRACKER_PATH", res.stderr)

    def test_log_meal_creates_italian_weekly_file_and_infers_meal_type(self) -> None:
        res = self.run_cli(
            self.log_script,
            "--summary", "Pasta al pomodoro e insalata",
            "--item", "Pasta al pomodoro",
            "--item", "Insalata mista",
            "--date", "2026-12-18T13:15:00",
            "--notes", "Porzione media",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertIs(data["success"], True)
        self.assertEqual(data["week"], "2026-W51")
        self.assertEqual(data["meal_type"], "Pranzo")
        self.assertEqual(data["source"], "user_override")

        weekly = self.root / "2026-W51.md"
        self.assertTrue(weekly.is_file())
        content = weekly.read_text(encoding="utf-8")
        self.assertIn("# Diario Alimentare: Settimana 51 (2026)", content)
        self.assertIn("## 2026-12-18 - 13:15", content)
        self.assertIn("- **Tipo Pasto**: Pranzo", content)
        self.assertIn("  - Pasta al pomodoro", content)
        self.assertIn("- **Note**: Porzione media", content)

    def test_meal_type_normalization_and_validation(self) -> None:
        # Case-insensitive Italian meal type succeeds
        ok = self.run_cli(
            self.log_script,
            "--summary", "Yogurt greco",
            "--meal-type", "colazione",
            "--date", "2026-12-18T11:15:00",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(_parse_json_object(ok.stdout)["meal_type"], "Colazione")

        # Invalid English meal type rejected
        bad = self.run_cli(
            self.log_script,
            "--summary", "Panino",
            "--meal-type", "Lunch",
            "--date", "2026-12-18T13:00:00",
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Invalid --meal-type", bad.stderr)

    def test_image_mtime_and_invalid_timezone_warning(self) -> None:
        img = Path(self.tmp.name) / "meal.jpg"
        img.write_bytes(b"not-a-real-jpeg")

        res = self.run_cli(self.img_script, "--image", str(img))
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertEqual(data["source"], "file_mtime")

        # Invalid timezone emits explicit warning to stderr (never silent)
        warn = self.run_cli(self.img_script, "--image", str(img), "--timezone", "Mars/Olympus")
        self.assertEqual(warn.returncode, 0)
        self.assertIn("Warning: timezone 'Mars/Olympus' not found", warn.stderr)

        # Missing image exits non-zero
        missing = self.run_cli(self.img_script, "--image", str(Path(self.tmp.name) / "missing.jpg"))
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("Image file not found", missing.stderr)

    def test_jpeg_exif_little_endian_and_log_meal_end_to_end(self) -> None:
        tiff = _build_tiff_exif(
            byteorder="little",
            datetime_original="2026:12:17 20:10:00",
            datetime_ifd0="2026:12:17 23:59:59",
        )
        img = Path(self.tmp.name) / "dinner.jpg"
        img.write_bytes(_build_jpeg_with_exif(tiff, include_preceding_segments=True))

        res = self.run_cli(
            self.log_script,
            "--image", str(img),
            "--summary", "Risotto ai funghi porcini",
            "--item", "Risotto ai funghi porcini",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertEqual(data["source"], "exif")
        self.assertEqual(data["meal_type"], "Cena")
        self.assertEqual(data["timestamp"], "2026-12-17T20:10:00+01:00")
        self.assertEqual(data["week"], "2026-W51")

        content = (self.root / "2026-W51.md").read_text(encoding="utf-8")
        self.assertIn("## 2026-12-17 - 20:10", content)
        self.assertIn("- **Tipo Pasto**: Cena", content)

    def test_jpeg_exif_big_endian_falls_back_from_zero_date_to_ifd0_datetime(self) -> None:
        tiff = _build_tiff_exif(
            byteorder="big",
            datetime_original="0000:00:00 00:00:00",
            datetime_ifd0="2026:07:10 08:30:00",
        )
        img = Path(self.tmp.name) / "breakfast.jpg"
        img.write_bytes(_build_jpeg_with_exif(tiff))

        res = self.run_cli(self.img_script, "--image", str(img))
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertEqual(data["source"], "exif")
        self.assertEqual(data["timestamp"], "2026-07-10T08:30:00+02:00")

    def test_png_webp_and_tiff_exif_extraction(self) -> None:
        png_tiff = _build_tiff_exif(byteorder="little", datetime_original="2026:12:18 12:45:00")
        png_path = Path(self.tmp.name) / "lunch.png"
        png_path.write_bytes(_build_png_with_exif(png_tiff))

        res_png = self.run_cli(self.img_script, "--image", str(png_path))
        self.assertEqual(res_png.returncode, 0, res_png.stderr)
        png_data = _parse_json_object(res_png.stdout)
        self.assertEqual(png_data["source"], "exif")
        self.assertEqual(png_data["timestamp"], "2026-12-18T12:45:00+01:00")

        webp_tiff = _build_tiff_exif(byteorder="big", datetime_original="2026:12:18 16:20:00")
        webp_path = Path(self.tmp.name) / "snack.webp"
        webp_path.write_bytes(_build_webp_with_exif(webp_tiff))

        res_webp = self.run_cli(self.img_script, "--image", str(webp_path))
        self.assertEqual(res_webp.returncode, 0, res_webp.stderr)
        webp_data = _parse_json_object(res_webp.stdout)
        self.assertEqual(webp_data["source"], "exif")
        self.assertEqual(webp_data["timestamp"], "2026-12-18T16:20:00+01:00")

        raw_tiff = _build_tiff_exif(byteorder="little", datetime_original="2026:12:19 09:05:00")
        tiff_path = Path(self.tmp.name) / "coffee.tiff"
        tiff_path.write_bytes(raw_tiff)

        res_tiff = self.run_cli(self.img_script, "--image", str(tiff_path))
        self.assertEqual(res_tiff.returncode, 0, res_tiff.stderr)
        tiff_data = _parse_json_object(res_tiff.stdout)
        self.assertEqual(tiff_data["source"], "exif")
        self.assertEqual(tiff_data["timestamp"], "2026-12-19T09:05:00+01:00")

    def test_corrupted_jpeg_exif_falls_back_cleanly_to_file_mtime(self) -> None:
        # Valid JPEG SOI + APP1 Exif prefix, but truncated/garbage TIFF header
        bad_img = Path(self.tmp.name) / "corrupted.jpg"
        bad_payload = b"Exif\x00\x00II\x2a\x00\xff\xff\xff\xff"
        bad_img.write_bytes(b"\xff\xd8\xff\xe1" + (len(bad_payload) + 2).to_bytes(2, "big") + bad_payload + b"\xff\xd9")

        res = self.run_cli(self.img_script, "--image", str(bad_img))
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertEqual(data["source"], "file_mtime")


if __name__ == "__main__":
    unittest.main()

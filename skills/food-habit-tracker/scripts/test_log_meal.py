#!/usr/bin/env python3
"""Unit tests for food-habit-tracker scripts."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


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


if __name__ == "__main__":
    unittest.main()

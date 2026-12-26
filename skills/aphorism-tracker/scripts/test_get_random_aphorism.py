#!/usr/bin/env python3
"""Unit tests for aphorism-tracker/scripts/get_random_aphorism.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestGetRandomAphorism(unittest.TestCase):
    """End-to-end CLI tests for aphorism retrieval and safe adding."""

    test_dir: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    script_path: Path

    def setUp(self) -> None:
        self.test_dir = tempfile.TemporaryDirectory()
        self.env = {
            "PATH": os.defpath,
            "BRAIN_APHORISMS_PATH": self.test_dir.name,
        }
        self.script_path = Path(__file__).resolve().parent / "get_random_aphorism.py"

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def _run_cli(
        self, *args: str, env_override: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(self.script_path), *args]
        return subprocess.run(
            cmd,
            env=env_override if env_override is not None else self.env,
            capture_output=True,
            text=True,
        )

    def test_add_bootstraps_and_random_uses_env_var(self) -> None:
        """--action add creates aphorisms.json from BRAIN_APHORISMS_PATH and random reads it."""
        res_add = self._run_cli(
            "--action",
            "add",
            "--text",
            "La semplicità è la massima sofisticazione.",
            "--author",
            "Leonardo da Vinci",
            "--source",
            "https://example.com/quote",
        )
        self.assertEqual(res_add.returncode, 0, res_add.stderr)
        self.assertIn("saved successfully", res_add.stdout)

        db_path = Path(self.test_dir.name) / "aphorisms.json"
        self.assertTrue(db_path.is_file())

        # Default action ('random') reads from BRAIN_APHORISMS_PATH without --file.
        res_rand = self._run_cli()
        self.assertEqual(res_rand.returncode, 0, res_rand.stderr)
        self.assertIn("La semplicità è la massima sofisticazione.", res_rand.stdout)
        self.assertIn("Leonardo da Vinci", res_rand.stdout)
        self.assertIn("https://example.com/quote", res_rand.stdout)

        # Backwards-compatible explicit --file also works without env var.
        res_file = self._run_cli(
            "--file", str(db_path), env_override={"PATH": os.defpath}
        )
        self.assertEqual(res_file.returncode, 0, res_file.stderr)
        self.assertIn("Leonardo da Vinci", res_file.stdout)

    def test_corrupted_json_fails_closed(self) -> None:
        """Corrupted aphorisms.json must fail closed with error on stderr."""
        db_path = Path(self.test_dir.name) / "aphorisms.json"
        db_path.write_text("{corrupt", encoding="utf-8")

        res_add = self._run_cli("--action", "add", "--text", "Nuova frase")
        self.assertNotEqual(res_add.returncode, 0)
        self.assertIn("Error:", res_add.stderr)
        self.assertEqual(db_path.read_text(encoding="utf-8"), "{corrupt")

        # Missing env and missing --file must fail cleanly on stderr.
        res_no_env = self._run_cli(env_override={"PATH": os.defpath})
        self.assertNotEqual(res_no_env.returncode, 0)
        self.assertIn("BRAIN_APHORISMS_PATH", res_no_env.stderr)
        # Ensure valid JSON check does not crash when list is empty
        db_path.write_text(json.dumps([]), encoding="utf-8")
        res_empty = self._run_cli()
        self.assertNotEqual(res_empty.returncode, 0)
        self.assertIn("empty", res_empty.stderr)


if __name__ == "__main__":
    unittest.main()

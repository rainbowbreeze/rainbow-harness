#!/usr/bin/env python3
"""Unit tests for daily-cogito/scripts/manage_archive.py."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestManageArchive(unittest.TestCase):
    """End-to-end CLI tests for Daily Cogito archive management."""

    test_dir: tempfile.TemporaryDirectory[str]
    archive_path: Path
    env: dict[str, str]
    script_path: Path

    def setUp(self) -> None:
        self.test_dir = tempfile.TemporaryDirectory()
        self.archive_path = Path(self.test_dir.name) / "wisdom.json"
        self.env = {
            "PATH": os.defpath,
            "BRAIN_WISDOMDB_PATH": str(self.archive_path),
        }
        self.script_path = Path(__file__).resolve().parent / "manage_archive.py"

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def _run_cli(
        self, *args: str, stdin_text: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(self.script_path), *args]
        return subprocess.run(
            cmd,
            env=self.env,
            input=stdin_text,
            capture_output=True,
            text=True,
        )

    def test_add_via_body_file_stdin_and_youtube_normalization(self) -> None:
        """Supports --body-file, stdin '-', and YouTube ID normalization in check."""
        # 1. Add via --body-file with special shell characters and newlines
        body_file = Path(self.test_dir.name) / "note.md"
        body_file.write_text('Line 1 with $VAR and "quotes"\nLine 2 `backticks`', encoding="utf-8")
        res_add = self._run_cli(
            "--action",
            "add",
            "--body-file",
            str(body_file),
            "--url",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
        )
        self.assertEqual(res_add.returncode, 0, res_add.stderr)

        # 2. Check equivalent youtu.be URL -> EXISTS
        res_check_short = self._run_cli(
            "--action", "check", "--url", "https://youtu.be/dQw4w9WgXcQ?si=abc123"
        )
        self.assertEqual(res_check_short.returncode, 0, res_check_short.stderr)
        self.assertEqual(res_check_short.stdout.strip(), "EXISTS")

        # 3. Check different video ID -> NOT_FOUND
        res_check_other = self._run_cli(
            "--action", "check", "--url", "https://youtu.be/aaaaaaaaaaa"
        )
        self.assertEqual(res_check_other.returncode, 0, res_check_other.stderr)
        self.assertEqual(res_check_other.stdout.strip(), "NOT_FOUND")

        # 4. Add via stdin ('--body-file -')
        res_stdin = self._run_cli(
            "--action",
            "add",
            "--body-file",
            "-",
            stdin_text="Multiline thought\nFrom stdin.",
        )
        self.assertEqual(res_stdin.returncode, 0, res_stdin.stderr)

        # 5. Random retrieval works
        res_rand = self._run_cli("--action", "random")
        self.assertEqual(res_rand.returncode, 0, res_rand.stderr)
        self.assertIn("Body:", res_rand.stdout)

    def test_corrupted_json_and_mutually_exclusive_body_flags(self) -> None:
        """Rejects both --body and --body-file together, and fails closed on corrupt JSON."""
        res_both = self._run_cli(
            "--action", "add", "--body", "hi", "--body-file", "-"
        )
        self.assertNotEqual(res_both.returncode, 0)
        self.assertIn("not both", res_both.stderr)

        self.archive_path.write_text("{broken", encoding="utf-8")
        res_corrupt = self._run_cli("--action", "random")
        self.assertNotEqual(res_corrupt.returncode, 0)
        self.assertIn("Malformed JSON", res_corrupt.stderr)


if __name__ == "__main__":
    unittest.main()

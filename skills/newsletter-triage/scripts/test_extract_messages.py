#!/usr/bin/env python3
"""Unit tests for newsletter-triage/scripts/extract_messages.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestExtractMessages(unittest.TestCase):
    """End-to-end CLI tests for email spillover JSON extraction."""

    test_dir: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    script_path: Path

    def setUp(self) -> None:
        # Create an isolated temporary directory for sample spillover files.
        self.test_dir = tempfile.TemporaryDirectory()
        # Use a minimal environment containing only os.defpath (no env copying).
        self.env = {"PATH": os.defpath}
        self.script_path = Path(__file__).resolve().parent / "extract_messages.py"

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def _write_file(self, filename: str, content: str) -> Path:
        """Write a fixture file inside the temporary test directory."""
        path = Path(self.test_dir.name) / filename
        path.write_text(content, encoding="utf-8")
        return path

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run extract_messages.py as a subprocess with a minimal environment."""
        cmd = [sys.executable, str(self.script_path), *args]
        return subprocess.run(cmd, env=self.env, capture_output=True, text=True)

    def test_mcp_result_string_wrapper_and_direct_json(self) -> None:
        """Unwraps both MCP stringified 'result' payloads and direct message JSON."""
        inner_msg = {
            "message_id": "msg_001",
            "thread_id": "thr_001",
            "subject": "Weekly AI Roundup",
            "from": "Jane Doe <jane@example.com>",
            "timestamp": "2026-12-20T09:15:00Z",
            "extractedText": "Topic A\nKey point 1\n\n\n\nKey point 2",
            "html": "<html><body><p>Huge HTML</p></body></html>",
        }
        wrapped_file = self._write_file(
            "call_wrapped.txt",
            json.dumps({"result": json.dumps(inner_msg)}),
        )

        direct_msg = {
            "messageId": "msg_002",
            "threadId": "thr_002",
            "subject": "Rassegna Tecnologica",
            "from": {"name": "Mario Rossi", "email": "mario@esempio.it"},
            "created_at": "2026-12-20T10:30:00+01:00",
            "text": "Novità principali della settimana.",
        }
        direct_file = self._write_file("call_direct.txt", json.dumps(direct_msg))

        result = self._run_cli(
            "--file",
            str(wrapped_file),
            "--file",
            str(direct_file),
            "--format",
            "json",
        )
        self.assertEqual(result.returncode, 0, msg=f"stderr: {result.stderr}")

        parsed_raw: object = json.loads(result.stdout)
        if not isinstance(parsed_raw, list):
            raise AssertionError(f"Expected JSON list, got {type(parsed_raw).__name__}")
        parsed: list[dict[str, object]] = [
            {str(k): v for k, v in item.items()}
            for item in parsed_raw
            if isinstance(item, dict)
        ]
        self.assertEqual(len(parsed), 2)

        first = parsed[0]
        self.assertEqual(first["subject"], "Weekly AI Roundup")
        self.assertEqual(first["sender"], "Jane Doe <jane@example.com>")
        self.assertEqual(first["timestamp"], "2026-12-20T09:15:00Z")
        self.assertEqual(first["body_source"], "extractedText")
        self.assertEqual(first["text"], "Topic A\nKey point 1\n\nKey point 2")

        second = parsed[1]
        self.assertEqual(second["subject"], "Rassegna Tecnologica")
        self.assertEqual(second["sender"], "Mario Rossi <mario@esempio.it>")
        self.assertEqual(second["timestamp"], "2026-12-20T10:30:00+01:00")
        self.assertEqual(second["body_source"], "text")

    def test_html_fallback_and_mcp_content_block(self) -> None:
        """Strips HTML cleanly when plain text is absent and supports MCP content blocks."""
        inner_msg = {
            "subject": "HTML Only Newsletter",
            "from": "news@example.org",
            "timestamp": "2026-12-19T18:00:00Z",
            "html": (
                "<html><head><style>body { color: red; }</style></head>"
                "<body><h1>Headline</h1><p>First &amp; main takeaway.</p>"
                "<script>console.log('ignore me');</script></body></html>"
            ),
        }
        mcp_payload = {
            "content": [
                {"type": "text", "text": json.dumps(inner_msg)},
            ]
        }
        html_file = self._write_file("call_html.txt", json.dumps(mcp_payload))

        result = self._run_cli("--file", str(html_file))
        self.assertEqual(result.returncode, 0, msg=f"stderr: {result.stderr}")
        self.assertIn("SUBJECT: HTML Only Newsletter", result.stdout)
        self.assertIn("BODY_SOURCE: html (stripped)", result.stdout)
        self.assertIn("Headline", result.stdout)
        self.assertIn("First & main takeaway.", result.stdout)
        self.assertNotIn("color: red", result.stdout)
        self.assertNotIn("ignore me", result.stdout)

    def test_max_chars_truncation(self) -> None:
        """Truncates body text deterministically when --max-chars is set."""
        msg_file = self._write_file(
            "call_long.txt",
            json.dumps(
                {
                    "subject": "Long Issue",
                    "from": "author@example.com",
                    "timestamp": "2026-12-20T08:00:00Z",
                    "text": "A" * 200,
                }
            ),
        )
        result = self._run_cli("--file", str(msg_file), "--max-chars", "50")
        self.assertEqual(result.returncode, 0, msg=f"stderr: {result.stderr}")
        self.assertIn("TEXT_LENGTH: 200", result.stdout)
        self.assertIn("TRUNCATED: yes", result.stdout)
        self.assertIn("[...TRUNCATED...]", result.stdout)

    def test_include_links_extracts_html_button_anchors(self) -> None:
        """Extracts and merges headline + button anchor labels and strips preheader spacers."""
        msg_file = self._write_file(
            "call_pavia.txt",
            json.dumps(
                {
                    "subject": "Notizie dal Comune di Pavia",
                    "from": "Comune di Pavia <newsletter@comune.pv.it>",
                    "timestamp": "2026-12-20T07:00:00+01:00",
                    "html": (
                        "<html><body>"
                        "<div>\u034f\u200c\u2007\u034f\u200c\u2007</div>"
                        "<h3><a href='https://www.comune.pavia.it/novita/notizie/pista-ciclabile'>Nuova pista ciclabile</a></h3>"
                        "<a href='https://www.comune.pavia.it/novita/notizie/pista-ciclabile'>Scopri di più</a>"
                        "<a href='mailto:info@comune.pv.it'>Scrivici</a>"
                        "<a href='https://www.comune.pavia.it/novita/avvisi/museo'><span>Scopri di più</span></a>"
                        "</body></html>"
                    ),
                }
            ),
        )
        result = self._run_cli("--file", str(msg_file), "--include-links")
        self.assertEqual(result.returncode, 0, msg=f"stderr: {result.stderr}")
        # Invisible Mailchimp preheader spacer characters must be stripped.
        self.assertNotIn("\u034f", result.stdout)
        self.assertNotIn("\u200c", result.stdout)
        self.assertIn("--- LINKS ---", result.stdout)
        # Shared URL across headline and button merges both labels so "Scopri di più" stays visible.
        self.assertIn(
            "- [Nuova pista ciclabile | Scopri di più] <https://www.comune.pavia.it/novita/notizie/pista-ciclabile>",
            result.stdout,
        )
        self.assertIn(
            "- [Scopri di più] <https://www.comune.pavia.it/novita/avvisi/museo>",
            result.stdout,
        )
        # Non-HTTP links like mailto: must be excluded.
        self.assertNotIn("mailto:info@comune.pv.it", result.stdout)

    def test_web_version_url_detected_without_include_links(self) -> None:
        """Detects Italian and English 'view in browser' web version links automatically."""
        it_file = self._write_file(
            "call_web_it.txt",
            json.dumps(
                {
                    "subject": "Notizie dal Comune di Pavia",
                    "from": "Comune di Pavia <newsletter@comune.pv.it>",
                    "timestamp": "2026-12-20T08:00:00+01:00",
                    "extractedText": "Testo breve",
                    "html": (
                        "<html><body>"
                        "<a href='https://mailchi.mp/comune.pv.it/sample-issue'>Vedi email nel browser</a>"
                        "<p>Testo breve</p>"
                        "</body></html>"
                    ),
                }
            ),
        )
        en_file = self._write_file(
            "call_web_en.txt",
            json.dumps(
                {
                    "subject": "Tech Dispatch",
                    "from": "editor@example.com",
                    "timestamp": "2026-12-20T09:00:00Z",
                    "html": (
                        "<html><body>"
                        "<a href='https://example.com/issues/42'>View this email in your browser</a>"
                        "<p>Article summary.</p>"
                        "</body></html>"
                    ),
                }
            ),
        )
        mailup_file = self._write_file(
            "call_web_mailup.txt",
            json.dumps(
                {
                    "subject": "Come mai le nuvole piangono?",
                    "from": "Metodo Daniele Novara <info@metododanielenovara.it>",
                    "timestamp": "2026-12-20T10:00:00+01:00",
                    "html": (
                        "<html><body>"
                        "<p>Se non visualizzi correttamente questa email "
                        "<a href='https://d2c1c.emailsp.com/f/rnl.aspx/?iee=abc'>clicca qui</a></p>"
                        "<p>Contenuto della newsletter.</p>"
                        "</body></html>"
                    ),
                }
            ),
        )
        # Run WITHOUT --include-links to verify WEB_VERSION_URL is always surfaced.
        result = self._run_cli(
            "--file", str(it_file), "--file", str(en_file), "--file", str(mailup_file)
        )
        self.assertEqual(result.returncode, 0, msg=f"stderr: {result.stderr}")
        self.assertIn(
            "WEB_VERSION_URL: https://mailchi.mp/comune.pv.it/sample-issue",
            result.stdout,
        )
        self.assertIn(
            "WEB_VERSION_URL: https://example.com/issues/42",
            result.stdout,
        )
        self.assertIn(
            "WEB_VERSION_URL: https://d2c1c.emailsp.com/f/rnl.aspx/?iee=abc",
            result.stdout,
        )
        self.assertNotIn("--- LINKS ---", result.stdout)

    def test_missing_or_malformed_file_reports_error_to_stderr(self) -> None:
        """Reports clear errors to stderr and exits non-zero on invalid inputs."""
        bad_file = self._write_file("call_bad.txt", "not valid json {{{")
        missing_path = Path(self.test_dir.name) / "does_not_exist.txt"

        result = self._run_cli(
            "--file",
            str(bad_file),
            "--file",
            str(missing_path),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not contain valid JSON", result.stderr)
        self.assertIn("Cannot read file", result.stderr)


if __name__ == "__main__":
    unittest.main()

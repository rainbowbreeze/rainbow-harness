"""Offline unit tests for skills/personalfinance-ingest/scripts/wiki_ops.py (DB-agnostic)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "wiki_ops.py"


def _run_cli(brain_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Invoke wiki_ops.py with a minimal explicit environment."""
    minimal_env: dict[str, str] = {
        "PATH": os.defpath,
        "BRAIN_PERSONALFINANCEKB_PATH": str(brain_root),
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        env=minimal_env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestWikiOps(unittest.TestCase):
    """Verify init, pending-raw, missing-episodes, rebuild-index, append-log, and lint."""

    def test_full_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain_root = Path(tmp)

            # 1. init
            res_init = _run_cli(brain_root, "init")
            self.assertEqual(res_init.returncode, 0, msg=res_init.stderr)
            self.assertTrue((brain_root / "SCHEMA.md").is_file())
            self.assertTrue((brain_root / "index.md").is_file())
            self.assertTrue((brain_root / "log.md").is_file())
            self.assertTrue((brain_root / "episodes").is_dir())
            self.assertTrue((brain_root / "transcripts").is_dir())

            # 2. pending-raw compares raw/<source>/ against transcripts/<source>/
            raw_ep = brain_root / "raw" / "the-bull" / "ep374.txt"
            raw_ep.parent.mkdir(parents=True, exist_ok=True)
            raw_ep.write_text(
                "** [20261126] 374. È il petrolio che muove i tuoi ETF **\n\nContenuto.",
                encoding="utf-8",
            )
            res_raw = _run_cli(brain_root, "pending-raw", "--source", "the-bull")
            self.assertEqual(res_raw.returncode, 0, msg=res_raw.stderr)
            raw_data = json.loads(res_raw.stdout)
            self.assertEqual(raw_data["pending_count"], 1)
            self.assertTrue(
                raw_data["files"][0]["transcript_file_path"].endswith(
                    "transcripts/the-bull/ep374.txt"
                )
            )

            # Populate two cleaned transcripts under transcripts/
            t1 = brain_root / "transcripts" / "the-bull" / "ep374.txt"
            t1.parent.mkdir(parents=True, exist_ok=True)
            t1.write_text(
                "** [20261126] 374. È il petrolio che muove i tuoi ETF **\n\nContenuto pulito.",
                encoding="utf-8",
            )
            t2 = brain_root / "transcripts" / "altro-podcast" / "ep10.txt"
            t2.parent.mkdir(parents=True, exist_ok=True)
            t2.write_text(
                "Titolo: BTP Valore conviene davvero?\nData: 2025-05-10\n\nAnalisi BTP.",
                encoding="utf-8",
            )

            # 3. missing-episodes compares transcripts/ against episodes/
            res_miss = _run_cli(brain_root, "missing-episodes", "--limit", "10")
            self.assertEqual(res_miss.returncode, 0, msg=res_miss.stderr)
            miss_data = json.loads(res_miss.stdout)
            self.assertEqual(miss_data["transcript_count"], 2)
            self.assertEqual(miss_data["missing_count"], 2)

            # Create card for episode 1
            ep1_card = Path(miss_data["episodes"][0]["expected_card_path"])
            ep1_card.parent.mkdir(parents=True, exist_ok=True)
            ep1_card.write_text(
                "---\n"
                "type: episode\n"
                "source: the-bull\n"
                "episode_date: 2026-11-26\n"
                'title: "374. È il petrolio che muove i tuoi ETF"\n'
                'transcript_file: "transcripts/the-bull/ep374.txt"\n'
                'summary: "Petrolio, inflazione e tassi reali."\n'
                "---\n\n# Contenuto\n",
                encoding="utf-8",
            )

            # Create a concept page with a broken link, unknown topic, and >200 lines
            concept_path = brain_root / "concepts" / "btp.md"
            long_body = "\n".join(f"- Riga {i}" for i in range(210))
            concept_path.write_text(
                "---\n"
                "type: concept\n"
                'title: "BTP"\n'
                "topics: [btp, topic-inventato]\n"
                'summary: "Analisi BTP."\n'
                "---\n\nVedi [link rotto](../episodes/missing.md).\n"
                f"{long_body}\n",
                encoding="utf-8",
            )

            # Create a source page so synthesis_pages >= 2 (triggers graph_orphan on btp.md)
            source_path = brain_root / "sources" / "the-bull.md"
            source_path.write_text(
                "---\n"
                "type: source\n"
                "source: the-bull\n"
                'title: "The Bull"\n'
                'summary: "Profilo The Bull."\n'
                "---\n\n# The Bull\n",
                encoding="utf-8",
            )

            # 4. missing-episodes now reports only 1 missing episode (altro-podcast)
            res_miss2 = _run_cli(brain_root, "missing-episodes", "--limit", "10")
            miss_data2 = json.loads(res_miss2.stdout)
            self.assertEqual(miss_data2["missing_count"], 1)
            self.assertEqual(miss_data2["episodes"][0]["source"], "altro-podcast")

            # 5. rebuild-index generates both lean index.md and episodes/INDEX.md
            res_idx = _run_cli(brain_root, "rebuild-index")
            self.assertEqual(res_idx.returncode, 0, msg=res_idx.stderr)
            idx_data = json.loads(res_idx.stdout)
            self.assertEqual(idx_data["total_pages"], 3)
            self.assertEqual(idx_data["episodes"], 1)
            self.assertEqual(idx_data["concepts"], 1)
            self.assertEqual(idx_data["sources"], 1)
            self.assertTrue((brain_root / "episodes" / "INDEX.md").is_file())
            root_index_text = (brain_root / "index.md").read_text(encoding="utf-8")
            self.assertIn("episodes/INDEX.md", root_index_text)
            self.assertIn("`the-bull`: 1 schede", root_index_text)

            # 6. append-log appends timestamped entry
            res_log = _run_cli(
                brain_root,
                "append-log",
                "--action",
                "backfill",
                "--summary",
                "Creata scheda ep 374",
            )
            self.assertEqual(res_log.returncode, 0, msg=res_log.stderr)
            self.assertIn(
                "[backfill] Creata scheda ep 374",
                (brain_root / "log.md").read_text(encoding="utf-8"),
            )

            # 7. lint catches broken_link, unknown_topic, page_too_long, graph_orphan, and 1 missing card
            res_lint = _run_cli(brain_root, "lint")
            self.assertEqual(res_lint.returncode, 0, msg=res_lint.stderr)
            lint_data = json.loads(res_lint.stdout)
            self.assertFalse(lint_data["ok"])
            self.assertEqual(lint_data["missing_episode_cards_count"], 1)
            issue_kinds = {i["kind"] for i in lint_data["issues"]}
            self.assertIn("broken_link", issue_kinds)
            self.assertIn("unknown_topic", issue_kinds)
            self.assertIn("page_too_long", issue_kinds)
            self.assertIn("graph_orphan", issue_kinds)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Unit tests for manage-projects/scripts/projects_manager.py."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def _parse_json_object(raw: str) -> dict[str, object]:
    loaded: object = json.loads(raw)
    if not isinstance(loaded, dict):
        raise AssertionError(f"Expected JSON object, got {type(loaded).__name__}")
    return {str(k): v for k, v in loaded.items()}


def _as_dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"Expected list, got {type(value).__name__}")
    result: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise AssertionError(f"Expected dict element, got {type(item).__name__}")
        result.append({str(k): v for k, v in item.items()})
    return result


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"Expected list, got {type(value).__name__}")
    return [str(v) for v in value]


class TestProjectsManager(unittest.TestCase):
    tmp: tempfile.TemporaryDirectory[str]
    root: Path
    env: dict[str, str]
    script: str
    today: str

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "projects"
        self.env = {
            "PATH": os.defpath,
            "BRAIN_PROJECTS_PATH": str(self.root),
        }
        self.script = str(Path(__file__).resolve().parent / "projects_manager.py")
        self.today = datetime.now().strftime("%Y-%m-%d")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(
        self,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, self.script, *args]
        return subprocess.run(
            cmd,
            env=env if env is not None else self.env,
            capture_output=True,
            text=True,
        )

    def test_missing_env_var_fails_gracefully(self) -> None:
        res = self.run_cli("init", env={"PATH": os.defpath})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("BRAIN_PROJECTS_PATH", res.stderr)

    def test_init_and_create_type_guard_and_reuse(self) -> None:
        res_init = self.run_cli("init")
        self.assertEqual(res_init.returncode, 0, res_init.stderr)
        self.assertTrue((self.root / "archive").is_dir())
        self.assertTrue((self.root / "projects.md").is_file())

        # Creating with a new type without --allow-new-type must fail
        res_block = self.run_cli(
            "create",
            "--name", "Città di Pavia Guide",
            "--description", "A detailed local guide. With extra details.",
            "--type", "blogpost",
            "--start-date", "2026-12-01",
            "--log", "Crea un nuovo progetto per la guida di Pavia",
        )
        self.assertNotEqual(res_block.returncode, 0)
        self.assertIn("--allow-new-type", res_block.stderr)

        # Creating with --allow-new-type succeeds
        res_ok = self.run_cli(
            "create",
            "--name", "Città di Pavia Guide",
            "--description", "A detailed local guide. With extra details.",
            "--type", "blogpost",
            "--start-date", "2026-12-01",
            "--target-date", "2027-01-15",
            "--log", "Crea un nuovo progetto per la guida di Pavia",
            "--allow-new-type",
        )
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        payload = _parse_json_object(res_ok.stdout)
        slug = str(payload["slug"])
        self.assertEqual(slug, "202612-citta-di-pavia-guide")
        self.assertIs(payload["type_added"], True)

        proj_dir = self.root / slug
        self.assertTrue((proj_dir / "README.md").is_file())
        # Must NOT pre-create empty subfolders
        self.assertFalse((proj_dir / "meetings").exists())
        self.assertFalse((proj_dir / "resources").exists())

        readme_text = (proj_dir / "README.md").read_text(encoding="utf-8")
        self.assertIn('project_type: "blogpost"', readme_text)
        self.assertIn("## Meetings", readme_text)
        self.assertIn(f"- **{self.today}**: Crea un nuovo progetto per la guida di Pavia", readme_text)

        index_text = (self.root / "projects.md").read_text(encoding="utf-8")
        self.assertIn(f"| [{slug}](./{slug}/) | active | A detailed local guide. | ./{slug}/ |", index_text)
        self.assertIn("## Project Types\n- blogpost\n", index_text)

        # Duplicate slug must fail
        res_dup = self.run_cli(
            "create",
            "--name", "Città di Pavia Guide",
            "--description", "Duplicate",
            "--type", "blogpost",
            "--start-date", "2026-12-01",
            "--log", "Duplicato",
        )
        self.assertNotEqual(res_dup.returncode, 0)
        self.assertIn("already exists", res_dup.stderr)

        # Reusing existing type works WITHOUT --allow-new-type
        res_reuse = self.run_cli(
            "create",
            "--name", "Second Post",
            "--description", "Another blogpost",
            "--type", "blogpost",
            "--start-date", "2026-12-10",
            "--log", "Add second post",
        )
        self.assertEqual(res_reuse.returncode, 0, res_reuse.stderr)
        reuse_payload = _parse_json_object(res_reuse.stdout)
        self.assertIs(reuse_payload["type_added"], False)
        index_text_after = (self.root / "projects.md").read_text(encoding="utf-8")
        self.assertEqual(index_text_after.count("- blogpost"), 1)

    def test_archive_reactivate_and_list_discrepancies(self) -> None:
        self.run_cli(
            "create",
            "--name", "Demo Talk",
            "--description", "Conference presentation",
            "--type", "public-speaking",
            "--start-date", "2026-11-05",
            "--log", "Create demo talk",
            "--allow-new-type",
        )
        slug = "202611-demo-talk"

        # Archive
        res_arch = self.run_cli("archive", "--slug", slug, "--log", "Archivia Demo Talk")
        self.assertEqual(res_arch.returncode, 0, res_arch.stderr)
        self.assertFalse((self.root / slug).exists())
        self.assertTrue((self.root / "archive" / slug / "README.md").is_file())

        archived_readme = (self.root / "archive" / slug / "README.md").read_text(encoding="utf-8")
        self.assertIn("project_status: archived", archived_readme)
        self.assertIn(f"- **{self.today}**: Archivia Demo Talk", archived_readme)

        index_text = (self.root / "projects.md").read_text(encoding="utf-8")
        self.assertIn(
            f"| [{slug}](./archive/{slug}/) | archived | Conference presentation | ./archive/{slug}/ |",
            index_text,
        )
        # Type must be preserved after archive
        self.assertIn("- public-speaking", index_text)

        # list without --include-archived excludes archived; with flag includes it
        res_list = self.run_cli("list")
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        list_data = _parse_json_object(res_list.stdout)
        self.assertEqual(len(_as_dict_list(list_data["projects"])), 0)
        self.assertEqual(_as_str_list(list_data["project_types"]), ["public-speaking"])

        res_list_all = self.run_cli("list", "--include-archived")
        all_data = _parse_json_object(res_list_all.stdout)
        all_projects = _as_dict_list(all_data["projects"])
        self.assertEqual(len(all_projects), 1)
        self.assertEqual(all_projects[0]["status"], "archived")

        # Reactivate
        res_react = self.run_cli("reactivate", "--slug", slug, "--log", "Riattiva Demo Talk")
        self.assertEqual(res_react.returncode, 0, res_react.stderr)
        self.assertTrue((self.root / slug / "README.md").is_file())
        self.assertFalse((self.root / "archive" / slug).exists())
        active_readme = (self.root / slug / "README.md").read_text(encoding="utf-8")
        self.assertIn("project_status: active", active_readme)
        self.assertIn(f"- **{self.today}**: Riattiva Demo Talk", active_readme)

        # Discrepancy detection: unindexed folder on disk
        (self.root / "202612-rogue-folder").mkdir()
        res_disc = self.run_cli("list")
        disc_data = _parse_json_object(res_disc.stdout)
        raw_discrepancies = disc_data["discrepancies"]
        if not isinstance(raw_discrepancies, dict):
            raise AssertionError(f"Expected dict for discrepancies, got {type(raw_discrepancies).__name__}")
        discrepancies: dict[str, object] = {str(k): v for k, v in raw_discrepancies.items()}
        self.assertIn("202612-rogue-folder", _as_str_list(discrepancies["missing_from_index"]))

    def test_save_resource_and_meeting_with_collisions_and_merge(self) -> None:
        self.run_cli(
            "create",
            "--name", "Alpha Project",
            "--description", "Core initiative",
            "--type", "engineering",
            "--start-date", "2026-12-01",
            "--log", "Start Alpha",
            "--allow-new-type",
        )
        slug = "202612-alpha-project"

        # Save resource twice on same date -> collision suffix -2, strips existing date prefix
        src_file = Path(self.tmp.name) / "20261215-Architecture Deck.pdf"
        src_file.write_bytes(b"%PDF-1.4 mock")

        res1 = self.run_cli(
            "save-resource",
            "--slug", slug,
            "--source", str(src_file),
            "--date", "2026-12-15",
            "--link-label", "Architecture Deck",
            "--log", "Salva PDF architettura",
        )
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertEqual(_parse_json_object(res1.stdout)["relative_path"], "resources/20261215-architecture-deck.pdf")

        res2 = self.run_cli(
            "save-resource",
            "--slug", slug,
            "--source", str(src_file),
            "--date", "2026-12-15",
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertEqual(_parse_json_object(res2.stdout)["relative_path"], "resources/20261215-architecture-deck-2.pdf")

        # Save meeting with raw transcript
        transcript = Path(self.tmp.name) / "raw.txt"
        transcript.write_text("Speaker 1: Let's ship Friday.", encoding="utf-8")
        body = "## Attendees\n- Me\n- Alice\n\n## What Was Discussed\n- Shipping timeline"

        m1 = self.run_cli(
            "save-meeting",
            "--slug", slug,
            "--title", "Kickoff Sync",
            "--date", "2026-12-15",
            "--attendee", "Me",
            "--attendee", "Alice",
            "--summary", "Aligned on Friday ship date.",
            "--body", body,
            "--transcript-file", str(transcript),
            "--log", "Processa trascrizione kickoff",
        )
        self.assertEqual(m1.returncode, 0, m1.stderr)
        m1_data = _parse_json_object(m1.stdout)
        self.assertEqual(m1_data["meeting_note"], "meetings/20261215-kickoff-sync.md")
        self.assertEqual(m1_data["transcript_archived"], "meetings/20261215-kickoff-sync.transcript.txt")
        self.assertTrue((self.root / slug / "meetings/20261215-kickoff-sync.transcript.txt").is_file())

        # Merge into existing meeting without re-uploading transcript -> preserves source_transcript & updates bullet
        m_merge = self.run_cli(
            "save-meeting",
            "--slug", slug,
            "--title", "Kickoff Sync",
            "--date", "2026-12-15",
            "--attendee", "Me",
            "--attendee", "Alice",
            "--attendee", "Bob",
            "--summary", "Updated after confirming Bob attended.",
            "--body", body + "\n- Bob joined late",
            "--merge-file", "meetings/20261215-kickoff-sync.md",
            "--log", "Aggiorna partecipanti kickoff",
        )
        self.assertEqual(m_merge.returncode, 0, m_merge.stderr)
        note_text = (self.root / slug / "meetings/20261215-kickoff-sync.md").read_text(encoding="utf-8")
        self.assertIn('source_transcript: "20261215-kickoff-sync.transcript.txt"', note_text)
        self.assertIn('- "Bob"', note_text)

        readme_text = (self.root / slug / "README.md").read_text(encoding="utf-8")
        self.assertEqual(readme_text.count("(meetings/20261215-kickoff-sync.md)"), 1)
        self.assertIn("Updated after confirming Bob attended.", readme_text)
        self.assertIn("(Meeting note: meetings/20261215-kickoff-sync.md)", readme_text)

    def test_backward_compat_seeds_project_types_from_existing_projects(self) -> None:
        self.root.mkdir(parents=True)
        (self.root / "archive").mkdir()
        # Legacy projects.md without ## Project Types
        (self.root / "projects.md").write_text(
            "# Projects Index\n\n"
            "| Project Slug | Status | Description | Project Folder |\n"
            "|---|---|---|---|\n"
            "| [202601-legacy](./202601-legacy/) | active | Old project | ./202601-legacy/ |\n",
            encoding="utf-8",
        )
        legacy_dir = self.root / "202601-legacy"
        legacy_dir.mkdir()
        (legacy_dir / "README.md").write_text(
            "---\n"
            'project_name: "Legacy"\n'
            'project_slug: "202601-legacy"\n'
            'project_description: "Old project"\n'
            "project_status: active\n"
            'project_type: "tutorial"\n'
            'project_start_date: "2026-01-10"\n'
            "---\n\n# Legacy\n\n## Logs\n- **2026-01-10**: Init\n",
            encoding="utf-8",
        )

        res = self.run_cli("list")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = _parse_json_object(res.stdout)
        self.assertEqual(_as_str_list(data["project_types"]), ["tutorial"])
        self.assertIn("## Project Types\n- tutorial\n", (self.root / "projects.md").read_text(encoding="utf-8"))

        # Saving a meeting into a legacy README without ## Meetings inserts ## Meetings above ## Logs
        m_res = self.run_cli(
            "save-meeting",
            "--slug", "202601-legacy",
            "--title", "Retro",
            "--date", "2026-12-15",
            "--attendee", "Me",
            "--summary", "Reviewed legacy notes.",
            "--body", "## Attendees\n- Me",
            "--log", "Aggiungi retro",
        )
        self.assertEqual(m_res.returncode, 0, m_res.stderr)
        updated_readme = (legacy_dir / "README.md").read_text(encoding="utf-8")
        self.assertLess(updated_readme.index("## Meetings"), updated_readme.index("## Logs"))

    def test_log_collision_and_input_validation(self) -> None:
        self.run_cli(
            "create",
            "--name", "Validation Test",
            "--description", "Check edge cases",
            "--type", "ops",
            "--start-date", "2026-12-01",
            "--log", "Init",
            "--allow-new-type",
        )
        slug = "202612-validation-test"

        # Standalone log is strictly append-only
        l1 = self.run_cli("log", "--slug", slug, "--entry", "Aggiungi task 1")
        self.assertEqual(l1.returncode, 0, l1.stderr)
        l2 = self.run_cli("log", "--slug", slug, "--entry", "Aggiungi task 2")
        self.assertEqual(l2.returncode, 0, l2.stderr)
        readme = (self.root / slug / "README.md").read_text(encoding="utf-8")
        self.assertLess(readme.index("Aggiungi task 1"), readme.index("Aggiungi task 2"))

        # Same-day separate meeting collision -> -2.md and matching -2.transcript.txt
        tf = Path(self.tmp.name) / "call.txt"
        tf.write_text("notes", encoding="utf-8")
        for _ in range(2):
            r = self.run_cli(
                "save-meeting",
                "--slug", slug,
                "--title", "Daily Sync",
                "--date", "2026-12-16",
                "--attendee", "Me",
                "--summary", "Synced.",
                "--body", "## Attendees\n- Me",
                "--transcript-file", str(tf),
                "--log", "Sync",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / slug / "meetings/20261216-daily-sync.md").is_file())
        self.assertTrue((self.root / slug / "meetings/20261216-daily-sync-2.md").is_file())
        self.assertTrue((self.root / slug / "meetings/20261216-daily-sync-2.transcript.txt").is_file())

        # Invalid date rejected
        bad_date = self.run_cli(
            "create",
            "--name", "Bad Date",
            "--description", "Test",
            "--type", "ops",
            "--start-date", "16-12-2026",
            "--log", "Bad",
        )
        self.assertNotEqual(bad_date.returncode, 0)
        self.assertIn("YYYY-MM-DD", bad_date.stderr)

        # Path traversal rejected
        bad_slug = self.run_cli("archive", "--slug", "../escape", "--log", "Nope")
        self.assertNotEqual(bad_slug.returncode, 0)
        self.assertIn("Invalid project slug", bad_slug.stderr)

        bad_merge = self.run_cli(
            "save-meeting",
            "--slug", slug,
            "--title", "Bad",
            "--date", "2026-12-16",
            "--attendee", "Me",
            "--summary", "Bad",
            "--body", "Bad",
            "--merge-file", "../README.md",
            "--log", "Nope",
        )
        self.assertNotEqual(bad_merge.returncode, 0)
        self.assertIn("Invalid --merge-file", bad_merge.stderr)


if __name__ == "__main__":
    unittest.main()

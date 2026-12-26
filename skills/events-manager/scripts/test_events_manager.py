#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest


def _parse_json_list(raw: str) -> list[dict[str, object]]:
    loaded: object = json.loads(raw)
    if not isinstance(loaded, list):
        raise AssertionError(f"Expected JSON list, got {type(loaded).__name__}")
    result: list[dict[str, object]] = []
    for item in loaded:
        if not isinstance(item, dict):
            raise AssertionError(f"Expected JSON object in list, got {type(item).__name__}")
        result.append({str(k): v for k, v in item.items()})
    return result


class TestEventsManager(unittest.TestCase):
    test_dir: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    script_path: str
    category: str
    db_path: str

    def setUp(self) -> None:
        # Create an isolated temporary directory for the event database
        self.test_dir = tempfile.TemporaryDirectory()
        self.env = {
            "PATH": os.defpath,
            "BRAIN_EVENTSDB_PATH": self.test_dir.name,
        }

        # Path to the target manager script
        self.script_path = os.path.join(os.path.dirname(__file__), "events_manager.py")
        self.category = "TEST_EVENTS"
        self.db_path = os.path.join(self.test_dir.name, "test_events", "events.json")

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def run_manager(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Helper to invoke the events_manager CLI."""
        cmd = [sys.executable, self.script_path, "--category", self.category, *args]
        return subprocess.run(cmd, env=self.env, capture_output=True, text=True)

    def test_add_remove_query_flow(self) -> None:
        # 1. ADD an event
        res_add = self.run_manager(
            "add",
            "--title", "Test Concert",
            "--start-date", "2026-10-01",
            "--end-date", "2026-10-02",
            "--description", "A great test concert",
            "--url", "https://example.com/test-concert",
            "--location", "Test Arena",
        )
        self.assertEqual(res_add.returncode, 0, f"Add failed: {res_add.stderr}")
        self.assertIn("Event was added successfully", res_add.stdout)

        # Verify JSON was written correctly and passed the linter
        self.assertTrue(os.path.exists(self.db_path))
        with open(self.db_path, "r", encoding="utf-8") as f:
            data = _parse_json_list(f.read())
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["titolo"], "Test Concert")
            self.assertEqual(data[0]["slug"], "20261001-test-concert")

        # 2. ADD duplicate event (should trigger linter / duplicate check and fail)
        res_add_dup = self.run_manager(
            "add",
            "--title", "Test Concert",
            "--start-date", "2026-10-01",
            "--end-date", "2026-10-02",
            "--description", "Duplicate Event",
            "--url", "https://example.com/test-concert-2",
            "--location", "Test Arena",
        )
        self.assertNotEqual(res_add_dup.returncode, 0, "Adding duplicate slug should fail")
        self.assertIn("already exists", res_add_dup.stderr)

        # 3. QUERY events (overlap matching)
        res_query = self.run_manager(
            "query",
            "--start-date", "2026-09-30",
            "--end-date", "2026-10-05",
        )
        self.assertEqual(res_query.returncode, 0, f"Query failed: {res_query.stderr}")
        query_data = _parse_json_list(res_query.stdout)
        self.assertEqual(len(query_data), 1)
        self.assertEqual(query_data[0]["slug"], "20261001-test-concert")

        # 4. QUERY outside range (should return empty list)
        res_query_out = self.run_manager(
            "query",
            "--start-date", "2026-11-01",
            "--end-date", "2026-11-05",
        )
        self.assertEqual(res_query_out.returncode, 0)
        query_data_out = _parse_json_list(res_query_out.stdout)
        self.assertEqual(len(query_data_out), 0)

        # 5. REMOVE the event by deriving the slug from title and date
        res_remove = self.run_manager(
            "remove",
            "--title", "Test Concert",
            "--start-date", "2026-10-01",
        )
        self.assertEqual(res_remove.returncode, 0, f"Remove failed: {res_remove.stderr}")
        self.assertIn("successfully removed", res_remove.stdout)

        # Verify JSON is empty
        with open(self.db_path, "r", encoding="utf-8") as f:
            data_empty = _parse_json_list(f.read())
            self.assertEqual(len(data_empty), 0)

        # 6. ARCHIVE events
        # First, add a past event and a future event
        self.run_manager(
            "add", "--title", "Past Event", "--start-date", "2025-01-01", "--end-date", "2025-01-02",
            "--url", "http://past", "--location", "Here", "--description", "Desc",
        )
        self.run_manager(
            "add", "--title", "Future Event", "--start-date", "2027-01-01", "--end-date", "2027-01-02",
            "--url", "http://future", "--location", "Here", "--description", "Desc",
        )

        res_archive = self.run_manager("archive", "--before-date", "2026-01-01")
        self.assertEqual(res_archive.returncode, 0, f"Archive failed: {res_archive.stderr}")
        self.assertIn("Archived 1 events", res_archive.stdout)

        # Verify active contains only future
        with open(self.db_path, "r", encoding="utf-8") as f:
            data_active = _parse_json_list(f.read())
            self.assertEqual(len(data_active), 1)
            self.assertEqual(data_active[0]["slug"], "20270101-future-event")

        # Verify archive contains only past
        archive_path = self.db_path.replace("events.json", "events_archive.json")
        with open(archive_path, "r", encoding="utf-8") as f:
            data_archive = _parse_json_list(f.read())
            self.assertEqual(len(data_archive), 1)
            self.assertEqual(data_archive[0]["slug"], "20250101-past-event")

        # 7. REMOVE non-existent event (should fail safely)
        res_remove_fail = self.run_manager(
            "remove",
            "--slug", "20261001-test-concert",
        )
        self.assertNotEqual(res_remove_fail.returncode, 0)
        self.assertIn("could not be found", res_remove_fail.stderr)

    def test_missing_parameters(self) -> None:
        # 1. ADD missing required parameter (e.g. --description)
        res_add_missing = self.run_manager(
            "add",
            "--title", "Test Concert",
            "--start-date", "2026-10-01",
            "--end-date", "2026-10-02",
            "--url", "https://example.com/test-concert",
            "--location", "Test Arena",
        )
        self.assertNotEqual(res_add_missing.returncode, 0, "Add should fail when missing required parameters")
        self.assertIn("the following arguments are required", res_add_missing.stderr)
        self.assertIn("--description", res_add_missing.stderr)

        # 2. REMOVE missing targeting parameters
        res_remove_missing = self.run_manager("remove")
        self.assertNotEqual(res_remove_missing.returncode, 0, "Remove should fail when targeting params are missing")
        self.assertIn("Must provide either --slug OR both --title and --start-date", res_remove_missing.stderr)

        # 3. QUERY missing required parameter
        res_query_missing = self.run_manager("query", "--start-date", "2026-10-01")
        self.assertNotEqual(res_query_missing.returncode, 0, "Query should fail when missing date boundaries")
        self.assertIn("the following arguments are required", res_query_missing.stderr)
        self.assertIn("--end-date", res_query_missing.stderr)

    def test_query_sort_order(self) -> None:
        # Add events out of chronological order
        self.run_manager(
            "add", "--title", "Middle Event", "--start-date", "2026-10-03", "--end-date", "2026-10-04",
            "--url", "http://mid", "--location", "Here", "--description", "Desc",
        )
        self.run_manager(
            "add", "--title", "Oldest Event", "--start-date", "2026-10-01", "--end-date", "2026-10-02",
            "--url", "http://old", "--location", "Here", "--description", "Desc",
        )
        self.run_manager(
            "add", "--title", "Newest Event", "--start-date", "2026-10-05", "--end-date", "2026-10-06",
            "--url", "http://new", "--location", "Here", "--description", "Desc",
        )

        # Query all of them
        res_query = self.run_manager("query", "--start-date", "2026-09-30", "--end-date", "2026-10-10")
        self.assertEqual(res_query.returncode, 0)

        query_data = _parse_json_list(res_query.stdout)
        self.assertEqual(len(query_data), 3)

        # Verify ascending order (soonest first, farthest in future last)
        self.assertEqual(query_data[0]["titolo"], "Oldest Event")
        self.assertEqual(query_data[1]["titolo"], "Middle Event")
        self.assertEqual(query_data[2]["titolo"], "Newest Event")

    def test_corrupted_json_fails_closed(self) -> None:
        """Corrupted events.json must abort with non-zero exit instead of wiping data."""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        with open(self.db_path, "w", encoding="utf-8") as f:
            f.write("{corrupted json")

        res = self.run_manager(
            "add",
            "--title", "Safe Event",
            "--start-date", "2026-10-01",
            "--end-date", "2026-10-02",
            "--url", "https://example.com/safe",
            "--location", "Here",
            "--description", "Desc",
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("invalid JSON", res.stderr)
        with open(self.db_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "{corrupted json")

    def test_archive_deduplicates_existing_archive_entries(self) -> None:
        """Archiving an event whose slug/URL is already in archive must succeed cleanly."""
        archive_path = os.path.join(os.path.dirname(self.db_path), "events_archive.json")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        existing_archived = [
            {
                "slug": "20250101-past-event",
                "titolo": "Past Event",
                "data_inizio": "2025-01-01",
                "data_fine": "2025-01-02",
                "luogo": "Here",
                "fonte_url": "http://past",
                "descrizione": "Desc",
            }
        ]
        with open(archive_path, "w", encoding="utf-8") as f:
            json.dump(existing_archived, f)

        self.run_manager(
            "add",
            "--title", "Past Event",
            "--start-date", "2025-01-01",
            "--end-date", "2025-01-02",
            "--url", "http://past",
            "--location", "Here",
            "--description", "Desc",
        )
        res_archive = self.run_manager("archive", "--before-date", "2026-01-01")
        self.assertEqual(res_archive.returncode, 0, f"Archive failed: {res_archive.stderr}")
        with open(archive_path, "r", encoding="utf-8") as f:
            archived = _parse_json_list(f.read())
            self.assertEqual(len(archived), 1)
        with open(self.db_path, "r", encoding="utf-8") as f:
            active = _parse_json_list(f.read())
            self.assertEqual(len(active), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

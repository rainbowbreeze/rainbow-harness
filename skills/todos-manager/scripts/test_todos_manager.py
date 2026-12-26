#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime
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


class TestTodosManager(unittest.TestCase):
    test_dir: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    script_path: str
    db_path: str

    def setUp(self) -> None:
        # Create an isolated temporary directory for the todo database
        self.test_dir = tempfile.TemporaryDirectory()
        self.env = {
            "PATH": os.defpath,
            "BRAIN_TODOSDB_PATH": self.test_dir.name,
        }

        # Path to the target manager script
        self.script_path = os.path.join(os.path.dirname(__file__), "todos_manager.py")
        self.db_path = os.path.join(self.test_dir.name, "todos.json")

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def run_manager(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Helper to invoke the todos_manager CLI."""
        cmd = [sys.executable, self.script_path, *args]
        return subprocess.run(cmd, env=self.env, capture_output=True, text=True)

    def test_add_remove_query_flow(self) -> None:
        # 1. ADD a todo
        res_add = self.run_manager(
            "add",
            "--title", "Test Todo",
            "--description", "A great test todo",
            "--source", "user-command",
            "--due-date", "2026-10-01",
        )
        self.assertEqual(res_add.returncode, 0, f"Add failed: {res_add.stderr}")
        self.assertIn("Todo was added successfully", res_add.stdout)

        # Extract slug
        today_date = datetime.now().strftime("%Y-%m-%d").replace("-", "")
        expected_slug = f"{today_date}-test-todo"

        # Verify JSON was written correctly and passed the linter
        self.assertTrue(os.path.exists(self.db_path))
        with open(self.db_path, "r", encoding="utf-8") as f:
            data = _parse_json_list(f.read())
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["title"], "Test Todo")
            self.assertEqual(data[0]["slug"], expected_slug)

        # 2. ADD duplicate todo (should trigger linter / duplicate check and fail)
        res_add_dup = self.run_manager(
            "add",
            "--title", "Test Todo",
            "--description", "Duplicate Todo",
            "--source", "user-command",
        )
        self.assertNotEqual(res_add_dup.returncode, 0, "Adding duplicate slug should fail")
        self.assertIn("already exists", res_add_dup.stderr)

        # 3. QUERY todos
        res_query = self.run_manager("query", "--source", "user-command")
        self.assertEqual(res_query.returncode, 0, f"Query failed: {res_query.stderr}")
        query_data = _parse_json_list(res_query.stdout)
        self.assertEqual(len(query_data), 1)
        self.assertEqual(query_data[0]["slug"], expected_slug)

        # 4. QUERY empty filter
        res_query_out = self.run_manager("query", "--source", "email")
        self.assertEqual(res_query_out.returncode, 0)
        query_data_out = _parse_json_list(res_query_out.stdout)
        self.assertEqual(len(query_data_out), 0)

        # 5. UPDATE the todo
        res_update = self.run_manager(
            "update",
            "--slug", expected_slug,
            "--title", "Updated Title",
        )
        self.assertEqual(res_update.returncode, 0, f"Update failed: {res_update.stderr}")
        self.assertIn("successfully updated", res_update.stdout)

        with open(self.db_path, "r", encoding="utf-8") as f:
            data_updated = _parse_json_list(f.read())
            self.assertEqual(data_updated[0]["title"], "Updated Title")

        # 6. REMOVE the todo by slug
        res_remove = self.run_manager(
            "remove",
            "--slug", expected_slug,
        )
        self.assertEqual(res_remove.returncode, 0, f"Remove failed: {res_remove.stderr}")
        self.assertIn("successfully removed", res_remove.stdout)

        # Verify JSON is empty
        with open(self.db_path, "r", encoding="utf-8") as f:
            data_empty = _parse_json_list(f.read())
            self.assertEqual(len(data_empty), 0)

    def test_italian_accented_slug_normalization(self) -> None:
        """Italian accented letters must be normalized to ASCII instead of stripped."""
        res = self.run_manager(
            "add",
            "--title", "Attività più caffè",
            "--description", "Test accenti",
            "--source", "user-command",
        )
        self.assertEqual(res.returncode, 0, f"Add failed: {res.stderr}")
        today_date = datetime.now().strftime("%Y%m%d")
        self.assertIn(f"{today_date}-attivita-piu-caffe", res.stdout)

    def test_corrupted_or_non_list_json_fails_closed(self) -> None:
        """Corrupted or non-list todos.json must abort with non-zero exit."""
        with open(self.db_path, "w", encoding="utf-8") as f:
            f.write("{bad json")
        res_bad = self.run_manager("query")
        self.assertNotEqual(res_bad.returncode, 0)
        self.assertIn("invalid JSON", res_bad.stderr)

        with open(self.db_path, "w", encoding="utf-8") as f:
            f.write('{"not": "a list"}')
        res_obj = self.run_manager("query")
        self.assertNotEqual(res_obj.returncode, 0)
        self.assertIn("Expected a JSON array", res_obj.stderr)

    def test_update_requires_at_least_one_field(self) -> None:
        """Calling update without any field flags must fail with an error on stderr."""
        res_add = self.run_manager(
            "add",
            "--title", "Check Update",
            "--description", "Desc",
            "--source", "user-command",
        )
        self.assertEqual(res_add.returncode, 0)
        today_date = datetime.now().strftime("%Y%m%d")
        res_upd = self.run_manager("update", "--slug", f"{today_date}-check-update")
        self.assertNotEqual(res_upd.returncode, 0)
        self.assertIn("At least one field", res_upd.stderr)


if __name__ == "__main__":
    unittest.main()

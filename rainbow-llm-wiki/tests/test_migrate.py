#!/usr/bin/env python3
"""Tests for BRAIN/.scripts/migrate.py and INSTALL_FOR_AGENTS.md Phase 1.2 fallback."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "BRAIN", ".scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from lint import run_lint  # noqa: E402
from migrate import (  # noqa: E402
    LEGACY_STATUS_MAP,
    MIGRATIONS,
    run_migrations,
    select_migrations,
)


def create_legacy_v13_wiki() -> str:
    directory = tempfile.mkdtemp(prefix="rainbow-wiki-migrate-")
    for sub in (
        "people",
        "companies",
        "schools",
        "projects",
        "concepts",
        "ideas",
        "meetings",
        "events",
        "deals",
        "writing",
        "sources",
        "inbox",
        "archive",
        ".custom",
    ):
        os.makedirs(os.path.join(directory, sub), exist_ok=True)

    with open(os.path.join(directory, ".version"), "w", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "version": "1.3.0",
                    "installed_at": "2026-08-15T00:00:00.000Z",
                    "upstream": "rainbowbreeze/rainbow-harness",
                    "ref": "v1.3.0",
                },
                indent=2,
            )
            + "\n"
        )

    with open(
        os.path.join(directory, "people", "jane-doe.md"), "w", encoding="utf-8"
    ) as fh:
        fh.write(
            """---
type: person
id: jane-doe
title: Jane Doe
aliases: ["J. Doe", "jane@example.com", "+1-555-0199", "@janedoe"]
role: CTO
company: Acme
emails: ["jane@example.com"]
phones: ["+1 555-0199"]
status: dormant
tags: [engineering]
relations:
  - target: "events/2026-10-12-summit"
    type: "speaker"
updated_at: "2026-08-15"
---

# Jane Doe

> Technical leader.

## See Also
- [Tech Summit 2026](../events/2026-10-12-summit.md)
- [Architecture Sync](../meetings/2026-08-13-sync.md)

---

## Timeline
- **2026-08-15** | [Init] — Created.
"""
        )

    with open(
        os.path.join(directory, "events", "2026-10-12-summit.md"),
        "w",
        encoding="utf-8",
    ) as fh:
        fh.write(
            """---
type: event
id: 2026-10-12-summit
title: Tech Summit 2026
aliases: ["Tech Summit"]
status: upcoming
tags: [conference]
relations:
  - target: "people/jane-doe"
    type: "speaker"
start_date: "2026-10-12"
end_date: "2026-10-14"
updated_at: "2026-08-14"
---

# Tech Summit 2026

> Annual summit.

## Speakers
- [Jane Doe](../people/jane-doe.md)

---

## Timeline
- **2026-08-14** | [Registration] — Registered.
"""
        )

    with open(
        os.path.join(directory, "ideas", "smart-cache.md"), "w", encoding="utf-8"
    ) as fh:
        fh.write(
            """---
type: idea
id: smart-cache
title: Smart Cache
status: raw
target_domain: DevTools
tags: [perf]
updated_at: "2026-08-13"
---

# Smart Cache

> Fast local caching layer.

---

## Timeline
- **2026-08-13** | [Inception] — Captured idea.
"""
        )

    with open(
        os.path.join(directory, "meetings", "2026-08-13-sync.md"),
        "w",
        encoding="utf-8",
    ) as fh:
        fh.write(
            """---
type: meeting
id: 2026-08-13-sync
title: Architecture Sync
date: "2026-08-13"
participants:
  - "people/jane-doe"
tags: [sync]
updated_at: "2026-08-13"
---

# Architecture Sync

> Reviewed roadmap.

---

## Full Transcript / Raw Notes
```text
Jane: Let's ship v2.
```
"""
        )

    with open(
        os.path.join(directory, "writing", "local-first-notes.md"),
        "w",
        encoding="utf-8",
    ) as fh:
        fh.write(
            """---
type: writing
id: local-first-notes
title: Local First Notes
status: published
tags: [essays]
updated_at: "2026-08-13"
---

# Local First Notes

> Why Markdown wins.

---

## Draft Content
Full essay prose preserved verbatim.
"""
        )

    with open(
        os.path.join(directory, "concepts", "second-brain.md"), "w", encoding="utf-8"
    ) as fh:
        fh.write(
            """---
type: concept
id: second-brain
title: Second Brain
aliases: ["PKM"]
domain: Knowledge Management
tags: [pkm]
updated_at: "2026-08-13"
---

# Second Brain

> Personal knowledge management methodology.
"""
        )

    with open(
        os.path.join(directory, "schools", "ic-cavour-pavia.md"),
        "w",
        encoding="utf-8",
    ) as fh:
        fh.write(
            """---
type: school
id: ic-cavour-pavia
title: IC Cavour Pavia
aliases: ["PVIC82600E"]
status: evaluating
tags: [school, pavia]
city: "Pavia"
addresses:
  - "Via Corso Cavour 25, Pavia"
principal: "people/jane-doe"
patti_digitali_pavesi: true
patti_digitali_subscribed_at: "2024-10-15"
relations:
  - target: "people/jane-doe"
    type: "principal"
updated_at: "2026-08-15"
---

# IC Cavour Pavia

> Comprehensive school in Pavia.

---

## Timeline
- **2026-08-15** | [Init] — Added school.
"""
        )

    with open(
        os.path.join(directory, "archive", "old-dup.md"), "w", encoding="utf-8"
    ) as fh:
        fh.write(
            """---
type: person
id: old-dup
title: Old Duplicate
aliases: []
status: former
tags: []
relations: []
updated_at: "2026-08-10"
---

# Old Duplicate

---

## Timeline
- **2026-08-10** | [Archive] — Archived.
"""
        )

    return directory


class TestMigrateScript(unittest.TestCase):
    def test_selects_migrations_strictly_between_versions_and_respects_applied(
        self,
    ) -> None:
        self.assertGreaterEqual(len(MIGRATIONS), 1)
        self.assertEqual(LEGACY_STATUS_MAP["upcoming"], "active")
        self.assertEqual(LEGACY_STATUS_MAP["completed"], "closed")
        self.assertEqual(LEGACY_STATUS_MAP["raw"], "draft")

        pending_from_13 = select_migrations(from_version="1.3.0", to_version="2.0.0")
        self.assertEqual(len(pending_from_13), 2)
        self.assertEqual(
            [m["id"] for m in pending_from_13],
            ["2.0.0-schema-hardening", "2.0.0-year-partition-meetings-events"],
        )

        pending_from_20 = select_migrations(from_version="2.0.0", to_version="3.0.0")
        self.assertEqual(len(pending_from_20), 0)

        skipped_applied = select_migrations(
            from_version="1.3.0",
            to_version="2.0.0",
            applied_migrations=[
                "2.0.0-schema-hardening",
                "2.0.0-year-partition-meetings-events",
            ],
        )
        self.assertEqual(len(skipped_applied), 0)

        forced_all = select_migrations(
            from_version="2.0.0",
            to_version="2.0.0",
            applied_migrations=[
                "2.0.0-schema-hardening",
                "2.0.0-year-partition-meetings-events",
            ],
            run_all=True,
        )
        self.assertEqual(len(forced_all), len(MIGRATIONS))

    def test_migrates_legacy_v13_wiki_cleanly_and_idempotently(self) -> None:
        directory = create_legacy_v13_wiki()
        try:
            pre_lint = run_lint(directory, silent=True)
            self.assertGreaterEqual(
                len(pre_lint["errors"]),
                10,
                f'Expected legacy lint errors, got {len(pre_lint["errors"])}',
            )

            meeting_flat = os.path.join(directory, "meetings", "2026-08-13-sync.md")
            with open(meeting_flat, "r", encoding="utf-8") as fh:
                before_meeting = fh.read()

            dry_report = run_migrations(
                directory,
                from_version="1.3.0",
                to_version="2.0.0",
                dry_run=True,
                silent=True,
            )
            self.assertEqual(len(dry_report["executed"]), 2)
            self.assertGreaterEqual(dry_report["totalFilesModified"], 10)
            self.assertTrue(os.path.exists(meeting_flat))
            self.assertFalse(
                os.path.exists(
                    os.path.join(directory, "meetings", "2026", "2026-08-13-sync.md")
                )
            )
            with open(meeting_flat, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), before_meeting)

            apply_report = run_migrations(
                directory,
                from_version="1.3.0",
                to_version="2.0.0",
                dry_run=False,
                silent=True,
            )
            self.assertEqual(len(apply_report["executed"]), 2)
            self.assertEqual(apply_report["manualReview"], [])

            self.assertFalse(os.path.exists(meeting_flat))
            migrated_meeting_path = os.path.join(
                directory, "meetings", "2026", "2026-08-13-sync.md"
            )
            migrated_event_path = os.path.join(
                directory, "events", "2026", "2026-10-12-summit.md"
            )
            self.assertTrue(os.path.exists(migrated_meeting_path))
            self.assertFalse(
                os.path.exists(os.path.join(directory, "events", "2026-10-12-summit.md"))
            )
            self.assertTrue(os.path.exists(migrated_event_path))

            with open(migrated_event_path, "r", encoding="utf-8") as fh:
                migrated_event = fh.read()
            self.assertIn("[Jane Doe](../../people/jane-doe.md)", migrated_event)

            with open(
                os.path.join(directory, "people", "jane-doe.md"), "r", encoding="utf-8"
            ) as fh:
                migrated_jane = fh.read()
            self.assertIn('target: "events/2026/2026-10-12-summit"', migrated_jane)
            self.assertIn(
                "[Tech Summit 2026](../events/2026/2026-10-12-summit.md)", migrated_jane
            )
            self.assertIn(
                "[Architecture Sync](../meetings/2026/2026-08-13-sync.md)", migrated_jane
            )

            with open(migrated_meeting_path, "r", encoding="utf-8") as fh:
                migrated_meeting = fh.read()
            self.assertIn("## Timeline", migrated_meeting)
            self.assertIn("Jane: Let's ship v2.", migrated_meeting)

            with open(
                os.path.join(directory, "writing", "local-first-notes.md"),
                "r",
                encoding="utf-8",
            ) as fh:
                migrated_writing = fh.read()
            self.assertIn("## Timeline", migrated_writing)
            self.assertIn("Full essay prose preserved verbatim.", migrated_writing)

            with open(
                os.path.join(directory, "schools", "ic-cavour-pavia.md"),
                "r",
                encoding="utf-8",
            ) as fh:
                migrated_school = fh.read()
            self.assertIn("patti_digitali_pavesi: true", migrated_school)
            self.assertIn("Via Corso Cavour 25, Pavia", migrated_school)
            self.assertIn("status: in-progress", migrated_school)
            self.assertIn("relations: []", migrated_school)

            with open(os.path.join(directory, ".version"), "r", encoding="utf-8") as fh:
                updated_meta = json.load(fh)
            self.assertEqual(updated_meta["schema_version"], "2.0.0")
            self.assertEqual(
                updated_meta["applied_migrations"],
                ["2.0.0-schema-hardening", "2.0.0-year-partition-meetings-events"],
            )

            with open(os.path.join(directory, "log.md"), "r", encoding="utf-8") as fh:
                log_content = fh.read()
            self.assertRegex(
                log_content,
                r"\*\*20\d\d-\d\d-\d\d\*\* \| `MIGRATE` \| `\.` — Applied migration\(s\) "
                r"\[2\.0\.0-schema-hardening, 2\.0\.0-year-partition-meetings-events\]",
            )

            post_lint = run_lint(directory, silent=True)
            self.assertEqual(post_lint["errors"], [])
            self.assertEqual(post_lint["warnings"], [])

            second_run = run_migrations(directory, to_version="2.0.0", silent=True)
            self.assertEqual(len(second_run["executed"]), 0)
            self.assertEqual(second_run["totalFilesModified"], 0)

            forced_idempotent = run_migrations(directory, run_all=True, silent=True)
            self.assertEqual(forced_idempotent["totalFilesModified"], 0)
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_install_guide_phase_1_2_comparator_falls_back_on_broken_or_missing_version_py(
        self,
    ) -> None:
        tmp = tempfile.mkdtemp(prefix="rainbow-wiki-oldver-")
        try:
            broken_version_py = os.path.join(tmp, "version.py")
            with open(broken_version_py, "w", encoding="utf-8") as fh:
                fh.write('raise RuntimeError("legacy script crash")\n')

            with open(
                os.path.join(REPO_ROOT, "INSTALL_FOR_AGENTS.md"), "r", encoding="utf-8"
            ) as fh:
                doc = fh.read()

            block_match = re.search(
                r'### 1\.2[\s\S]*?VERSION_CMP="\$\("\$PYTHON_BIN" -c \'([\s\S]*?)\' "\$\{UPSTREAM_VERSION\}"',
                doc,
            )
            self.assertIsNotNone(
                block_match,
                "Could not locate resilient Phase 1.2 comparator in INSTALL_FOR_AGENTS.md",
            )
            assert block_match is not None

            # Broken version.py falls back gracefully
            proc = subprocess.run(
                [sys.executable, "-c", block_match.group(1), "3.0.0", "2.0.0", broken_version_py],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), "1")

            # Missing version.py (e.g. upgrading from legacy JS v2.0.0 install) also falls back cleanly
            proc_missing = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    block_match.group(1),
                    "3.0.0",
                    "2.0.0",
                    os.path.join(tmp, "nonexistent.py"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_missing.returncode, 0, proc_missing.stderr)
            self.assertEqual(proc_missing.stdout.strip(), "1")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

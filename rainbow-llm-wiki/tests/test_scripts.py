#!/usr/bin/env python3
"""Unit and integration tests for lint.py, index.py, graph.py, stats.py, query.py, and version.py."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BRAIN_DIR = os.path.join(REPO_ROOT, "BRAIN")
SCRIPTS_DIR = os.path.join(BRAIN_DIR, ".scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from graph import build_graph  # noqa: E402
from index import build_index, derive_fallback_summary  # noqa: E402
from lint import run_lint  # noqa: E402
from query import run_query  # noqa: E402
from stats import run_stats  # noqa: E402
from version import compare_semver, inspect_version, resolve_check_ref  # noqa: E402


def create_wiki_fixture() -> str:
    directory = tempfile.mkdtemp(prefix="rainbow-wiki-test-")
    for sub in (
        "people",
        "people/.raw",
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
        json.dump(
            {
                "version": "1.3.0",
                "installed_at": "2026-08-15T00:00:00.000Z",
                "upstream": "rainbowbreeze/rainbow-harness",
                "ref": "v1.3.0",
                "update_channel": "main",
            },
            fh,
        )
    return directory


class TestLintScript(unittest.TestCase):
    def test_passes_with_zero_errors_on_repo_brain_fixtures(self) -> None:
        res = run_lint(BRAIN_DIR, silent=True)
        self.assertEqual(res["errors"], [])

    def test_enforces_mandatory_fields_status_type_dates_and_timeline(self) -> None:
        directory = create_wiki_fixture()
        try:
            with open(
                os.path.join(directory, "people", "bad-person.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: company\nid: Bad_Person\ntitle: Bad Person\n'
                    'status: upcoming\nupdated_at: "20260230"\n---\n# Bad\n---\n## Notes\n'
                )
            res = run_lint(directory, silent=True)
            joined = "\n".join(res["errors"])
            self.assertRegex(joined, r'"aliases" must be a YAML array')
            self.assertRegex(joined, r'"tags" must be a YAML array')
            self.assertRegex(joined, r'"relations" must be a YAML array')
            self.assertRegex(joined, r'Invalid status "upcoming"')
            self.assertRegex(joined, r'Type "company" does not match directory "people/"')
            self.assertRegex(joined, r"must be lowercase kebab-case")
            self.assertRegex(joined, r"does not match filename slug")
            self.assertRegex(joined, r"not a valid YYYYMMDD calendar date")
            self.assertRegex(joined, r'Missing "## Timeline" heading below')
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_enforces_strict_uniqueness_across_identifiers_and_phones(self) -> None:
        directory = create_wiki_fixture()
        try:
            with open(
                os.path.join(directory, "people", "alice-smith.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: alice-smith\ntitle: Alice Smith\n'
                    'aliases: ["Ally"]\nstatus: active\ntags: []\nrelations: []\n'
                    'emails: ["shared@example.com"]\nphones: ["+1-555-0199"]\n'
                    'updated_at: "20260815"\n---\n---\n## Timeline\n'
                    '- **20260815** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "people", "bob-jones.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: bob-jones\ntitle: Bob Jones\n'
                    'aliases: ["Alice Smith", "shared@example.com"]\nstatus: active\n'
                    'tags: []\nrelations: []\nemails: ["shared@example.com"]\n'
                    'phones: ["+1 (555) 0199"]\nupdated_at: "20260815"\n---\n---\n'
                    '## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            res = run_lint(directory, silent=True)
            err_text = "\n".join(res["errors"])
            self.assertRegex(err_text, r'Duplicate lookup identifier "Alice Smith"')
            self.assertRegex(err_text, r'Duplicate lookup identifier "shared@example\.com"')
            self.assertRegex(err_text, r'Duplicate lookup identifier "\+1 \(555\) 0199"')
            self.assertTrue(
                any(
                    "duplicates a value already listed in emails/phones" in w
                    for w in res["warnings"]
                )
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_detects_path_traversal_self_relations_root_md_and_raw_orphans(self) -> None:
        directory = create_wiki_fixture()
        try:
            with open(
                os.path.join(directory, "stray-note.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write("# Stray\n")
            with open(
                os.path.join(directory, "people", ".raw", "ghost-dump.json"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write("{}")
            with open(
                os.path.join(directory, "people", "alice.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: alice\ntitle: Alice\naliases: []\n'
                    'status: active\ntags: []\nrelations:\n'
                    '  - target: "people/alice"\n    type: "self"\n'
                    '  - target: "../../etc/passwd"\n    type: "escape"\n'
                    'updated_at: "20260815"\n---\n'
                    '[Escape](../../../etc/passwd)\n---\n## Timeline\n'
                    '- **20260815** | [Init] — Created.\n'
                )
            res = run_lint(directory, silent=True)
            err_text = "\n".join(res["errors"])
            self.assertRegex(err_text, r"Misplaced Markdown file in wiki root")
            self.assertRegex(err_text, r"Self-referencing relation target")
            self.assertRegex(
                err_text, r'Relation target "\.\./\.\./etc/passwd" escapes wiki directory'
            )
            self.assertRegex(
                err_text,
                r'Relative link "\.\./\.\./\.\./etc/passwd" escapes wiki directory',
            )
            self.assertTrue(
                any("Orphaned raw sidecar" in w for w in res["warnings"])
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_enforces_year_partitioning_and_validates_domain_relation_fields(
        self,
    ) -> None:
        directory = create_wiki_fixture()
        try:
            os.makedirs(os.path.join(directory, "events", "2025"), exist_ok=True)
            with open(
                os.path.join(directory, "people", "ada.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: ada\ntitle: Ada\naliases: []\n'
                    'status: active\ntags: []\nrelations: []\nupdated_at: "20260815"\n'
                    '---\n---\n## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "meetings", "20260813-flat.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: meeting\nid: 20260813-flat\ntitle: Flat Meeting\n'
                    'aliases: []\nstatus: closed\ntags: []\nrelations: []\n'
                    'date: "20260813"\nparticipants: ["people/ghost-person"]\n'
                    'updated_at: "20260813"\n---\n---\n## Timeline\n'
                    '- **20260813** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "events", "2025", "20261012-mismatch.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: event\nid: 20261012-mismatch\ntitle: Year Mismatch\n'
                    'aliases: []\nstatus: active\ntags: []\nrelations: []\n'
                    'start_date: "20261012"\nupdated_at: "20260815"\n---\n---\n'
                    '## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "projects", "dup-rel.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: project\nid: dup-rel\ntitle: Dup Rel\naliases: []\n'
                    'status: active\ntags: []\nowner: "people/ada"\nrelations:\n'
                    '  - target: "people/ada"\n    type: "lead"\n'
                    'updated_at: "20260815"\n---\n---\n## Timeline\n'
                    '- **20260815** | [Init] — Created.\n'
                )

            res = run_lint(directory, silent=True)
            err_text = "\n".join(res["errors"])
            warn_text = "\n".join(res["warnings"])
            self.assertRegex(
                err_text, r'requires year-partitioned path "meetings/YYYY/<slug>\.md"'
            )
            self.assertRegex(
                err_text, r'Unresolved target in field "participants": "people/ghost-person"'
            )
            self.assertRegex(
                warn_text, r'Folder year "2025" does not match entity date year "2026"'
            )
            self.assertRegex(
                warn_text, r"duplicates a target already declared in a domain field"
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_validates_year_partitioned_meeting_raw_sidecars(self) -> None:
        directory = create_wiki_fixture()
        try:
            os.makedirs(os.path.join(directory, "meetings", "2026"), exist_ok=True)
            os.makedirs(
                os.path.join(directory, "meetings", ".raw", "2026"), exist_ok=True
            )
            os.makedirs(
                os.path.join(directory, "meetings", ".raw", "2025"), exist_ok=True
            )
            os.makedirs(
                os.path.join(directory, "meetings", ".raw", "misc"), exist_ok=True
            )

            with open(
                os.path.join(directory, "meetings", ".raw", "2026", "20261118-sync.txt"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write("Speaker 1: Hello.\n")
            with open(
                os.path.join(directory, "meetings", "2026", "20261118-sync.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: meeting\nid: 20261118-sync\ntitle: Sync\n'
                    'aliases: []\nstatus: closed\ntags: []\nrelations: []\n'
                    'date: "20261118"\nparticipants: []\nupdated_at: "20261118"\n'
                    '---\n# Sync\n\n> Summary.\n\n---\n\n## Timeline\n'
                    '- **20261118** | [Meeting Record] — Captured.\n\n'
                    '## Full Transcript / Raw Notes\n'
                    '- [Full Transcript](../.raw/2026/20261118-sync.txt)\n'
                )

            clean_res = run_lint(directory, silent=True)
            # Only the misc/ subdir should fail so far
            self.assertTrue(
                any("Unexpected subdirectory" in e for e in clean_res["errors"])
            )
            self.assertEqual(clean_res["warnings"], [])

            # Add flat raw file, wrong-year raw file, and orphan raw file
            with open(
                os.path.join(directory, "meetings", ".raw", "20261118-sync-flat.txt"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write("flat")
            with open(
                os.path.join(directory, "meetings", ".raw", "2025", "20261118-sync.txt"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write("wrong year")
            with open(
                os.path.join(directory, "meetings", ".raw", "2026", "20261119-orphan.txt"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write("orphan")

            res = run_lint(directory, silent=True)
            err_text = "\n".join(res["errors"])
            warn_text = "\n".join(res["warnings"])
            self.assertRegex(
                err_text, r'must be placed inside "meetings/\.raw/YYYY/"'
            )
            self.assertRegex(
                warn_text, r'Raw sidecar year "2025" does not match entity year folder'
            )
            self.assertRegex(
                warn_text, r"Orphaned raw sidecar with no matching entity slug in meetings/2026/"
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_validates_ingested_image_raw_sidecars_across_domains(self) -> None:
        """Verifies lint acceptance of .raw/ images for events (year-partitioned) and non-chronological domains."""
        directory = create_wiki_fixture()
        try:
            # Create year-partitioned event and its archived poster image in events/.raw/YYYY/
            event_year_dir = os.path.join(directory, "events", "2026")
            event_raw_year_dir = os.path.join(directory, "events", ".raw", "2026")
            os.makedirs(event_year_dir, exist_ok=True)
            os.makedirs(event_raw_year_dir, exist_ok=True)

            # Write dummy binary bytes representing an ingested event poster image
            event_poster_path = os.path.join(
                event_raw_year_dir, "20261012-ai-summit-poster.jpg"
            )
            with open(event_poster_path, "wb") as fh:
                fh.write(b"\xff\xd8\xff\xe0dummy-jpeg")

            # Create the corresponding event Markdown page linking the poster below ## Timeline
            event_md_path = os.path.join(event_year_dir, "20261012-ai-summit.md")
            with open(event_md_path, "w", encoding="utf-8") as fh:
                fh.write(
                    '---\ntype: event\nid: 20261012-ai-summit\ntitle: AI Summit 2026\n'
                    'aliases: []\nstatus: active\ntags: [conference]\nrelations: []\n'
                    'start_date: "20261012"\nend_date: "20261012"\n'
                    'location: "Milan, IT"\nurl: "https://example.com/summit"\n'
                    'updated_at: "20261012"\n'
                    '---\n# AI Summit 2026\n\n> Summary.\n\n---\n\n## Timeline\n'
                    '- **20261012** | [Poster] — Ingested event poster.\n\n'
                    '## Attachments / Raw Sources\n'
                    '- ![Event Poster](../.raw/2026/20261012-ai-summit-poster.jpg)\n'
                )

            # Create a non-chronological person entity and its dated image sidecar in people/.raw/
            people_raw_dir = os.path.join(directory, "people", ".raw")
            os.makedirs(people_raw_dir, exist_ok=True)
            person_card_path = os.path.join(
                people_raw_dir, "ada-lovelace-20261012-card.png"
            )
            with open(person_card_path, "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\ndummy-png")

            person_md_path = os.path.join(directory, "people", "ada-lovelace.md")
            with open(person_md_path, "w", encoding="utf-8") as fh:
                fh.write(
                    '---\ntype: person\nid: ada-lovelace\ntitle: Ada Lovelace\n'
                    'aliases: []\nstatus: active\ntags: [computing]\nrelations: []\n'
                    'updated_at: "20261012"\n'
                    '---\n# Ada Lovelace\n\n> Pioneer.\n\n---\n\n## Timeline\n'
                    '- **20261012** | [Business Card] — Ingested card image.\n\n'
                    '## Attachments / Raw Sources\n'
                    '- ![Business Card](.raw/ada-lovelace-20261012-card.png)\n'
                )

            # Both properly partitioned/named image sidecars must lint with zero errors and warnings
            clean_res = run_lint(directory, silent=True)
            self.assertEqual(clean_res["errors"], [])
            self.assertEqual(clean_res["warnings"], [])

            # Placing an event image flat under events/.raw/ (missing YYYY/) must trigger a lint error
            flat_poster_path = os.path.join(
                directory, "events", ".raw", "20261012-ai-summit-flat.jpg"
            )
            with open(flat_poster_path, "wb") as fh:
                fh.write(b"\xff\xd8\xff\xe0flat-jpeg")

            bad_res = run_lint(directory, silent=True)
            err_text = "\n".join(bad_res["errors"])
            self.assertRegex(
                err_text, r'must be placed inside "events/\.raw/YYYY/"'
            )
        except OSError as exc:
            self.fail(f"Unexpected filesystem error during image sidecar test: {exc}")
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class TestIndexGraphStatsQueryScripts(unittest.TestCase):
    def test_generates_sorted_aliases_fallbacks_unified_edges_and_queries(self) -> None:
        directory = create_wiki_fixture()
        try:
            os.makedirs(
                os.path.join(directory, "long-custom-domain-name"), exist_ok=True
            )
            with open(
                os.path.join(directory, "people", "ada-lovelace.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: ada-lovelace\ntitle: "Ada [Lead] Lovelace"\n'
                    'aliases: ["__proto__", "Countess"]\nstatus: active\n'
                    'tags: [ai, computing]\nrelations:\n'
                    '  - target: "companies/acme"\n    type: "founder"\n'
                    'emails: ["ada@example.com"]\nphones: ["+44 20 7946 0991"]\n'
                    'updated_at: "20260815"\n---\n# Ada\n\n> Visionary architect.\n\n'
                    '## Notes\n- **20200101** | Not a timeline item\n\n'
                    '## Open Threads\n- Finish algorithm notes\n\n---\n\n'
                    '## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "companies", "acme.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: company\nid: acme\ntitle: Acme Corp\naliases: []\n'
                    'status: active\ntags: [ai]\nrelations: []\nstage: Series A\n'
                    'industry: DevTools\nupdated_at: "20260815"\n---\n# Acme\n---\n'
                    '## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            with open(
                os.path.join(directory, "long-custom-domain-name", "solo-item.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: custom\nid: solo-item\ntitle: Solo Item\naliases: []\n'
                    'status: draft\ntags: []\nrelations: []\nupdated_at: "20260815"\n'
                    '---\n# Solo\n---\n## Timeline\n- **20260815** | [Init] — Created.\n'
                )

            idx = build_index(directory, silent=True)
            self.assertEqual(idx["totalCount"], 3)
            self.assertEqual(idx["aliasesMap"]["__proto__"], "people/ada-lovelace.md")
            with open(os.path.join(directory, "index.md"), "r", encoding="utf-8") as fh:
                index_md = fh.read()
            self.assertIn("Ada \\[Lead\\] Lovelace", index_md)
            self.assertIn("Series A — DevTools", index_md)
            self.assertIn("*No archived entries.*", index_md)

            with open(
                os.path.join(directory, "aliases.json"), "r", encoding="utf-8"
            ) as fh:
                aliases_raw = fh.read()
            self.assertTrue(aliases_raw.endswith("\n"))
            keys = list(json.loads(aliases_raw).keys())
            self.assertEqual(keys, sorted(keys))

            graph = build_graph(directory, silent=True)
            stats = run_stats(directory, silent=True)
            self.assertEqual(stats["activeEntities"], len(graph["nodes"]))
            self.assertEqual(stats["uniqueEdges"], len(graph["edges"]))
            self.assertEqual(stats["typedEdges"], graph["typedEdgeCount"])
            self.assertEqual(stats["orphanCount"], len(graph["orphans"]))
            self.assertEqual(stats["orphanCount"], 1)
            self.assertEqual(stats["totalTimelineEntries"], 3)

            phone_lookup = run_query(directory, {"lookup": "+442079460991"})
            self.assertEqual(len(phone_lookup["results"]), 1)
            self.assertEqual(phone_lookup["results"][0]["path"], "people/ada-lovelace.md")

            backlinks = run_query(directory, {"backlinks": "acme"})
            self.assertTrue(backlinks["found"])
            self.assertEqual(len(backlinks["backlinks"]), 1)
            self.assertEqual(backlinks["backlinks"][0]["source"], "people/ada-lovelace.md")
            self.assertEqual(backlinks["backlinks"][0]["relTypes"], ["founder"])

            neighbors = run_query(directory, {"neighbors": "people/ada-lovelace"})
            self.assertEqual(len(neighbors["outbound"]), 1)
            self.assertEqual(neighbors["outbound"][0]["path"], "companies/acme.md")

            threads = run_query(directory, {"openThreads": True})
            self.assertEqual(len(threads["results"]), 1)
            self.assertEqual(threads["results"][0]["items"], ["Finish algorithm notes"])

            tagged = run_query(directory, {"tag": "AI"})
            self.assertEqual(len(tagged["results"]), 2)

            orphans = run_query(directory, {"orphans": True})
            self.assertEqual(len(orphans["results"]), 1)
            self.assertEqual(
                orphans["results"][0]["path"], "long-custom-domain-name/solo-item.md"
            )

            self.assertEqual(
                derive_fallback_summary(
                    {"type": "school", "city": "Pavia", "class_levels": ["elementary"]}
                ),
                "School in Pavia (elementary)",
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_graph_truncation_cache_reuse_truth_and_search_scopes(self) -> None:
        directory = create_wiki_fixture()
        try:
            with open(
                os.path.join(directory, "companies", "hub-corp.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: company\nid: hub-corp\ntitle: Hub Corp\naliases: []\n'
                    'status: active\ntags: [core]\nrelations: []\nupdated_at: "20260815"\n'
                    '---\n# Hub Corp\n\n> Central organization.\n\n---\n\n'
                    '## Timeline\n- **20260815** | [Init] — Created.\n'
                )
            for n in (1, 2, 3):
                with open(
                    os.path.join(directory, "people", f"member-{n}.md"),
                    "w",
                    encoding="utf-8",
                ) as fh:
                    fh.write(
                        f'---\ntype: person\nid: member-{n}\ntitle: Member {n}\n'
                        'aliases: []\nstatus: active\ntags: [team]\nrelations:\n'
                        '  - target: "companies/hub-corp"\n    type: "employee"\n'
                        f'updated_at: "20260815"\n---\n# Member {n}\n\n'
                        f'> Team member {n}.\n\n---\n\n## Timeline\n'
                        '- **20260815** | [Init] — Joined.\n'
                    )
            os.makedirs(os.path.join(directory, "meetings", "2026"), exist_ok=True)
            with open(
                os.path.join(directory, "meetings", "2026", "20260815-roadmap.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: meeting\nid: 20260815-roadmap\ntitle: Q3 Roadmap Sync\n'
                    'aliases: []\nstatus: closed\ntags: [roadmap, core]\nrelations:\n'
                    '  - target: "companies/hub-corp"\n    type: "review"\n'
                    'date: "20260815"\nparticipants:\n  - "people/member-1"\n'
                    'updated_at: "20260815"\n---\n# Q3 Roadmap Sync\n\n'
                    '> Agreed to ship local-first cache.\n\n## Decisions\n'
                    '- Ship graph cache in v2.\n\n---\n\n## Timeline\n'
                    '- **20260815** | [Meeting] — Recorded sync.\n'
                    '- **20260816** | [Follow-up] — Sent notes.\n\n'
                    '## Full Transcript / Raw Notes\n'
                    'Secret transcript keyword: quantum-banana-42.\n'
                )
            with open(
                os.path.join(directory, "archive", "old-roadmap.md"),
                "w",
                encoding="utf-8",
            ) as fh:
                fh.write(
                    '---\ntype: meeting\nid: old-roadmap\ntitle: Old Roadmap\n'
                    'aliases: []\nstatus: archived\ntags: [roadmap]\nrelations: []\n'
                    'updated_at: "20250101"\n---\n# Old Roadmap\n\n'
                    '> Ship graph cache old archived note.\n\n---\n\n'
                    '## Timeline\n- **20250101** | [Archive] — Archived.\n'
                )

            g = build_graph(directory, silent=True, max_nodes=3)
            self.assertTrue(g["isTruncated"])
            self.assertEqual(g["renderedNodes"], 3)
            self.assertEqual(g["graphJson"]["stats"]["nodes"], 5)
            self.assertEqual(g["graphJson"]["stats"]["edges"], 5)
            with open(os.path.join(directory, "graph.md"), "r", encoding="utf-8") as fh:
                graph_md = fh.read()
            self.assertRegex(
                graph_md, r"showing top 3 most connected hubs out of 5 linked entities"
            )
            self.assertRegex(graph_md, r'subgraph sg_companies\["Companies"\]')

            cached_backlinks = run_query(directory, {"backlinks": "companies/hub-corp"})
            self.assertTrue(cached_backlinks["fromCache"])
            self.assertEqual(len(cached_backlinks["backlinks"]), 4)

            member1_path = os.path.join(directory, "people", "member-1.md")
            prev_mtime = os.stat(member1_path).st_mtime
            os.utime(member1_path, (prev_mtime + 5, prev_mtime + 5))
            live_backlinks = run_query(directory, {"backlinks": "companies/hub-corp"})
            self.assertFalse(live_backlinks["fromCache"])
            self.assertEqual(len(live_backlinks["backlinks"]), 4)

            truth = run_query(directory, {"truth": "20260815-roadmap"})
            self.assertTrue(truth["found"])
            self.assertTrue(truth["truncatedBelowDivider"])
            self.assertEqual(truth["timelineEventCount"], 2)
            self.assertIn("Ship graph cache in v2.", truth["compiledTruth"])
            self.assertNotIn("quantum-banana-42", truth["compiledTruth"])
            self.assertNotIn("## Timeline", truth["compiledTruth"])

            truth_search = run_query(directory, {"search": "graph cache"})
            self.assertEqual(len(truth_search["results"]), 1)
            self.assertEqual(
                truth_search["results"][0]["path"],
                "meetings/2026/20260815-roadmap.md",
            )

            transcript_hidden = run_query(directory, {"search": "quantum-banana-42"})
            self.assertEqual(len(transcript_hidden["results"]), 0)

            transcript_found = run_query(
                directory,
                {
                    "search": "quantum-banana-42",
                    "scope": "all",
                    "domain": "meetings",
                    "tag": "roadmap",
                    "limit": 5,
                },
            )
            self.assertEqual(len(transcript_found["results"]), 1)
            self.assertIn("below-divider", transcript_found["results"][0]["matchedIn"])

            with open(
                os.path.join(directory, "graph.json"), "w", encoding="utf-8"
            ) as fh:
                fh.write("{ malformed json")
            lint_res = run_lint(directory, silent=True)
            self.assertTrue(
                any("[graph.json] Malformed JSON" in e for e in lint_res["errors"])
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class TestVersionScript(unittest.TestCase):
    def test_compares_semver_2_accurately_including_prereleases(self) -> None:
        self.assertEqual(compare_semver("1.4.0", "1.3.0"), 1)
        self.assertEqual(compare_semver("1.3.0", "1.3.0"), 0)
        self.assertEqual(compare_semver("1.2.9", "1.3.0"), -1)
        self.assertEqual(compare_semver("1.3.0", "1.3.0-beta.2"), 1)
        self.assertEqual(compare_semver("1.3.0-beta.10", "1.3.0-beta.2"), 1)

    def test_checks_update_channel_instead_of_pinned_installed_ref(self) -> None:
        directory = create_wiki_fixture()
        saved_env = os.environ.pop("WIKI_UPSTREAM_REF", None)
        try:
            queried_ref: list[str] = []

            def fake_fetcher(_repo: str, ref: str) -> dict[str, object]:
                queried_ref.append(ref)
                return {"success": True, "version": "1.4.0", "error": None}

            report = inspect_version(
                wiki_dir=directory, offline=False, fetcher=fake_fetcher
            )
            self.assertEqual(queried_ref, ["main"])
            self.assertEqual(report["installed"]["installedRef"], "v1.3.0")
            self.assertEqual(report["installed"]["updateChannel"], "main")
            self.assertEqual(report["comparison"], "UPDATE_AVAILABLE")
            self.assertEqual(report["upstream"]["ref"], "main")

            self.assertEqual(
                resolve_check_ref({"ref": "v1.3.0", "updateChannel": "main"}), "main"
            )
            self.assertEqual(
                resolve_check_ref({"ref": "v1.3.0", "updateChannel": "main"}, "v2.0.0"),
                "v2.0.0",
            )
        finally:
            if saved_env is not None:
                os.environ["WIKI_UPSTREAM_REF"] = saved_env
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

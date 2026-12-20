#!/usr/bin/env python3
"""Unit tests for BRAIN/.scripts/lib.py and resolve_brain.py."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "BRAIN", ".scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from lib import (  # noqa: E402
    build_graph_model,
    collect_entity_lookup_keys,
    escape_mermaid_label,
    extract_markdown_links,
    extract_open_threads,
    extract_timeline_section,
    get_entity_dirs,
    has_timeline_after_separator,
    has_two_layer_separator,
    is_kebab_case,
    is_valid_compact_date,
    is_valid_iso_date,
    is_valid_legacy_iso_date,
    normalize_phone,
    parse_frontmatter,
    resolve_relation_target,
    split_compiled_truth_and_below,
    strip_markdown_code,
    to_mermaid_node_id,
)


def make_temp_dir(prefix: str = "rainbow-wiki-lib-") -> str:
    return tempfile.mkdtemp(prefix=prefix)


class TestLibYamlFrontmatter(unittest.TestCase):
    def test_parses_utf8_bom_trailing_spaces_and_standard_fields(self) -> None:
        md = (
            '\ufeff---   \n'
            'type: person\n'
            'id: ada-lovelace\n'
            'title: "Ada Lovelace"\n'
            'aliases: ["Augusta Ada King", "@adalovelace"]\n'
            'status: active\n'
            'tags: [computing, ai]\n'
            'relations:\n'
            '  - target: "companies/acme"\n'
            '    type: "founder"\n'
            'updated_at: "2026-08-15"\n'
            '---  \n\n'
            '# Ada Lovelace\n\n'
            '> Executive summary line 1\n'
            '> and line 2.\n\n'
            '## State\n'
            '- Active\n'
        )
        parsed = parse_frontmatter(md)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["frontmatter"]["type"], "person")
        self.assertEqual(parsed["frontmatter"]["id"], "ada-lovelace")
        self.assertEqual(
            parsed["frontmatter"]["aliases"], ["Augusta Ada King", "@adalovelace"]
        )
        self.assertEqual(
            parsed["frontmatter"]["relations"],
            [{"target": "companies/acme", "type": "founder"}],
        )
        self.assertEqual(parsed["summary"], "Executive summary line 1 and line 2.")

    def test_parses_zero_indented_block_lists_under_mapping_keys(self) -> None:
        md = (
            '---\n'
            'type: concept\n'
            'id: test-concept\n'
            'title: Test\n'
            'aliases:\n'
            '- Alt One\n'
            '- Alt Two\n'
            'status: active\n'
            'tags:\n'
            '- alpha\n'
            '- beta\n'
            'relations: []\n'
            'updated_at: "2026-08-15"\n'
            '---\n'
        )
        parsed = parse_frontmatter(md)
        assert parsed is not None
        self.assertEqual(parsed["frontmatter"]["aliases"], ["Alt One", "Alt Two"])
        self.assertEqual(parsed["frontmatter"]["tags"], ["alpha", "beta"])

    def test_parses_inline_flow_arrays_of_objects_and_multiline_flow_arrays(self) -> None:
        md = (
            '---\n'
            'type: person\n'
            'id: jane-doe\n'
            'title: Jane Doe\n'
            'aliases: [\n'
            '  "J. Doe",\n'
            '  "@janedoe"\n'
            ']\n'
            'status: active\n'
            'tags: [founder, ai]\n'
            'relations: [{ target: "companies/acme", type: "founder" }, { target: "projects/alpha", type: "lead" }]\n'
            'updated_at: "2026-08-15"\n'
            '---\n'
        )
        parsed = parse_frontmatter(md)
        assert parsed is not None
        self.assertEqual(parsed["frontmatter"]["aliases"], ["J. Doe", "@janedoe"])
        self.assertEqual(
            parsed["frontmatter"]["relations"],
            [
                {"target": "companies/acme", "type": "founder"},
                {"target": "projects/alpha", "type": "lead"},
            ],
        )

    def test_returns_none_for_empty_mapping_keys(self) -> None:
        md = (
            '---\n'
            'type: idea\n'
            'id: empty-key\n'
            'title: Empty Key\n'
            'aliases:\n'
            'status: draft\n'
            'tags: []\n'
            'relations:\n'
            'updated_at: "2026-08-15"\n'
            '---\n'
        )
        parsed = parse_frontmatter(md)
        assert parsed is not None
        self.assertIsNone(parsed["frontmatter"]["aliases"])
        self.assertIsNone(parsed["frontmatter"]["relations"])

    def test_parses_block_scalars_and_arbitrary_nested_mappings(self) -> None:
        md = (
            '---\n'
            'type: concept\n'
            'id: block-scalar\n'
            'title: Block Scalar\n'
            'aliases: []\n'
            'status: active\n'
            'tags: []\n'
            'relations: []\n'
            'notes: |-\n'
            '  line one\n'
            '  line two\n'
            'folded: >-\n'
            '  hello\n'
            '  world\n'
            'meta:\n'
            '  nested:\n'
            '    level: deep\n'
            'updated_at: "2026-08-15"\n'
            '---\n'
        )
        parsed = parse_frontmatter(md)
        assert parsed is not None
        self.assertEqual(parsed["frontmatter"]["notes"], "line one\nline two")
        self.assertEqual(parsed["frontmatter"]["folded"], "hello world")
        self.assertEqual(
            parsed["frontmatter"]["meta"], {"nested": {"level": "deep"}}
        )

    def test_ignores_github_alert_blockquotes_and_quotes_below_first_h2(self) -> None:
        md = (
            '---\n'
            'type: concept\n'
            'id: s\n'
            'title: S\n'
            'aliases: []\n'
            'status: active\n'
            'tags: []\n'
            'relations: []\n'
            'updated_at: "2026-08-15"\n'
            '---\n\n'
            '# S\n\n'
            '> [!NOTE]\n'
            '> Alert text\n\n'
            '## Section\n\n'
            '> Deep quote should not be executive summary.\n'
        )
        parsed = parse_frontmatter(md)
        assert parsed is not None
        self.assertEqual(parsed["summary"], "")


class TestLibMarkdownAndLinks(unittest.TestCase):
    def test_strips_fenced_indented_and_multiline_inline_code_spans(self) -> None:
        md = "\n".join(
            [
                "Real [link](../people/ada.md).",
                "",
                '    const fake1 = "[indented](../people/fake1.md)";',
                "",
                "Inline `multiline\n[fake2](../people/fake2.md)` end.",
                "",
                "```markdown",
                "[fake3](../people/fake3.md)",
                "---",
                "```",
                "",
                "---",
                "## Timeline",
            ]
        )
        stripped = strip_markdown_code(md)
        self.assertNotIn("fake1", stripped)
        self.assertNotIn("fake2", stripped)
        self.assertNotIn("fake3", stripped)
        self.assertTrue(has_two_layer_separator(md))
        self.assertTrue(has_timeline_after_separator(md))

        links = extract_markdown_links(md)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["clean_path"], "../people/ada.md")

    def test_handles_balanced_parens_nested_brackets_urlencoded_images_and_refs(
        self,
    ) -> None:
        md = "\n".join(
            [
                "[Ada [Draft]](../people/ada_(2026).md)",
                "[Space File](../sources/my%20notes.md#sec)",
                "![Diagram](../assets/arch.png)",
                "[Wikipedia](https://en.wikipedia.org/wiki/Ada_(programming_language))",
                "[Ref Link][ada-ref]",
                "",
                "[ada-ref]: ../people/ada-lovelace.md",
            ]
        )
        links = extract_markdown_links(md)
        self.assertEqual(len(links), 5)
        self.assertEqual(links[0]["text"], "Ada [Draft]")
        self.assertEqual(links[0]["clean_path"], "../people/ada_(2026).md")
        self.assertEqual(links[1]["clean_path"], "../sources/my notes.md")
        self.assertTrue(links[2]["is_image"])
        self.assertTrue(links[3]["is_external"])
        self.assertEqual(
            links[3]["target"],
            "https://en.wikipedia.org/wiki/Ada_(programming_language)",
        )
        self.assertEqual(links[4]["clean_path"], "../people/ada-lovelace.md")

    def test_extracts_timeline_below_divider_and_open_threads_above(self) -> None:
        body = (
            "\n# Page\n\n"
            "## Notes\n"
            "- **2026-01-01** | Not a timeline item\n\n"
            "## Open Threads\n"
            "- Follow up with Ada\n"
            "- Verify docs\n\n"
            "---\n\n"
            "## Timeline\n"
            "- **2026-08-15** | [Note] — Real timeline item.\n\n"
            "## Full Transcript / Raw Notes\n"
            "- **2026-08-10** | Transcript bullet should not count.\n"
        )
        timeline = extract_timeline_section(body)
        assert timeline is not None
        self.assertIn("2026-08-15", timeline)
        self.assertNotIn("2026-01-01", timeline)
        self.assertNotIn("2026-08-10", timeline)
        self.assertEqual(
            extract_open_threads(body), ["Follow up with Ada", "Verify docs"]
        )

        fenced_divider_body = (
            "# Title\n\n```yaml\n---\nfoo: bar\n---\n```\n\n"
            "Compiled text.\n\n---\n\n## Timeline\n"
            "- **2026-08-15** | [Init] — Created.\n"
        )
        split = split_compiled_truth_and_below(fenced_divider_body)
        self.assertTrue(split["has_divider"])
        self.assertIn("Compiled text.", split["compiled_truth"])
        self.assertNotIn("## Timeline", split["compiled_truth"])
        self.assertIn("## Timeline", split["below_divider"])


class TestLibValidatorsAndGraph(unittest.TestCase):
    def test_validates_real_iso_calendar_dates_and_kebab_case_ids(self) -> None:
        self.assertTrue(is_valid_iso_date("20260815"))
        self.assertTrue(is_valid_iso_date("20240229"))
        self.assertTrue(is_valid_compact_date("20261118"))
        self.assertFalse(is_valid_iso_date("2026-08-15"))
        self.assertFalse(is_valid_iso_date("20260229"))
        self.assertFalse(is_valid_iso_date("20260230"))
        self.assertFalse(is_valid_iso_date("20269999"))
        self.assertFalse(is_valid_iso_date("2026/08/15"))
        self.assertFalse(is_valid_iso_date("20260815\n"))

        self.assertTrue(is_valid_legacy_iso_date("2026-08-15"))
        self.assertFalse(is_valid_legacy_iso_date("20260815"))
        self.assertFalse(is_valid_legacy_iso_date("2026-02-30"))

        self.assertTrue(is_kebab_case("ada-lovelace"))
        self.assertTrue(is_kebab_case("20261012-event"))
        self.assertFalse(is_kebab_case("Ada-Lovelace"))
        self.assertFalse(is_kebab_case("ada_lovelace"))
        self.assertFalse(is_kebab_case("ada lovelace"))
        self.assertFalse(is_kebab_case("ada-lovelace\n"))

    def test_normalizes_phone_formats_for_strict_lookup_and_dedup(self) -> None:
        self.assertEqual(normalize_phone("+1-555-0199"), "+15550199")
        self.assertEqual(normalize_phone("+1 (555) 0199"), "+15550199")
        self.assertEqual(normalize_phone("+44 20 7946 0991"), "+442079460991")

        keys = collect_entity_lookup_keys(
            {
                "id": "ada-lovelace",
                "title": "Ada Lovelace",
                "aliases": ["Countess"],
                "emails": ["ADA@example.com"],
                "phones": ["+44 20 7946 0991"],
            }
        )
        key_strings = [k["key"] for k in keys]
        self.assertIn("ada-lovelace", key_strings)
        self.assertIn("ada lovelace", key_strings)
        self.assertIn("countess", key_strings)
        self.assertIn("ada@example.com", key_strings)
        self.assertIn("+44 20 7946 0991", key_strings)
        self.assertIn("+442079460991", key_strings)

    def test_generates_collision_free_mermaid_node_ids_and_escapes_labels(self) -> None:
        ids = {
            to_mermaid_node_id("people/a-b.md"),
            to_mermaid_node_id("people/a_b.md"),
            to_mermaid_node_id("people/a/b.md"),
            to_mermaid_node_id("people_a/b.md"),
        }
        self.assertEqual(len(ids), 4)
        for node_id in ids:
            self.assertRegex(node_id, r"^n_[a-zA-Z0-9_]+_[0-9a-f]{8}$")
        # Exact FNV-1a parity with legacy JS implementation
        self.assertEqual(
            to_mermaid_node_id("people/ada-lovelace.md"),
            "n_people_ada_lovelace_a6b76526",
        )
        self.assertEqual(
            to_mermaid_node_id("companies/analytical-engine-corp.md"),
            "n_companies_analytical_engine_corp_44dbf882",
        )
        self.assertEqual(
            escape_mermaid_label('Foo "Bar" <script>|\\'), "Foo 'Bar' script//"
        )

    def test_blocks_path_traversal_in_resolve_relation_target(self) -> None:
        tmp = make_temp_dir()
        try:
            escaped = resolve_relation_target(tmp, "../../etc/passwd")
            assert escaped is not None
            self.assertFalse(escaped["is_inside_wiki"])
            self.assertFalse(escaped["exists"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_reads_custom_domains_config_without_listing_dot_custom(self) -> None:
        tmp = make_temp_dir()
        try:
            os.makedirs(os.path.join(tmp, ".custom"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "zebra-domain"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "alpha-domain"), exist_ok=True)
            with open(
                os.path.join(tmp, ".custom", "domains.json"), "w", encoding="utf-8"
            ) as fh:
                json.dump(
                    {
                        "domains": [
                            {
                                "dir": "zebra-domain",
                                "title": "Custom Zebra (`zebra-domain/`)",
                            }
                        ]
                    },
                    fh,
                )

            dirs = get_entity_dirs(tmp)
            custom_dirs = dirs[-2:]
            self.assertFalse(any(d["dir"] == ".custom" for d in dirs))
            self.assertEqual(
                custom_dirs,
                [
                    {
                        "dir": "zebra-domain",
                        "title": "Custom Zebra (`zebra-domain/`)",
                    },
                    {
                        "dir": "alpha-domain",
                        "title": "Alpha-domain (`alpha-domain/`)",
                    },
                ],
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_builds_single_source_of_truth_graph_from_frontmatter_only(self) -> None:
        tmp = make_temp_dir()
        try:
            os.makedirs(os.path.join(tmp, "people"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "companies"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "projects"), exist_ok=True)

            with open(
                os.path.join(tmp, "people", "ada.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: person\nid: ada\ntitle: Ada\naliases: []\n'
                    'status: active\ntags: []\ncompany: Acme Corp\nrelations:\n'
                    '  - target: "companies/acme"\n    type: "founder"\n'
                    'updated_at: "2026-08-15"\n---\n'
                    'Prose link to [Proj](../projects/proj.md) is for human reading only.\n'
                    '---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n'
                )
            with open(
                os.path.join(tmp, "companies", "acme.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: company\nid: acme\ntitle: Acme\naliases: []\n'
                    'status: active\ntags: []\nrelations: []\n'
                    'updated_at: "2026-08-15"\n---\n---\n## Timeline\n'
                    '- **2026-08-15** | [Init] — Created.\n'
                )
            with open(
                os.path.join(tmp, "projects", "proj.md"), "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    '---\ntype: project\nid: proj\ntitle: Proj\naliases: []\n'
                    'status: in-progress\ntags: []\nowner: "people/ada"\n'
                    'relations: []\nupdated_at: "2026-08-15"\n---\n---\n'
                    '## Timeline\n- **2026-08-15** | [Init] — Created.\n'
                )

            graph = build_graph_model(tmp)
            self.assertEqual(len(graph["nodes"]), 3)
            self.assertEqual(len(graph["edges"]), 2)
            self.assertEqual(graph["typedEdgeCount"], 2)
            self.assertEqual(len(graph["orphans"]), 0)
            self.assertNotIn("people/ada.md -> projects/proj.md", graph["edgeMap"])
            self.assertIn(
                "owner", graph["edgeMap"]["projects/proj.md -> people/ada.md"]["relTypes"]
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

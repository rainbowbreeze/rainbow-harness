#!/usr/bin/env python3
"""Repository-wide consistency and invariant checks for Rainbow LLM Wiki."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BRAIN_DIR = os.path.join(REPO_ROOT, "BRAIN")
SKILLS_DIR = os.path.join(REPO_ROOT, "skills")
SCRIPTS_DIR = os.path.join(BRAIN_DIR, ".scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from lib import (  # noqa: E402
    MECE_DIRS,
    UNIVERSAL_BASE_FIELDS,
    VALID_STATUSES,
    collect_entity_lookup_keys,
    get_all_markdown_files,
    get_entity_dirs,
    has_timeline_after_separator,
    has_two_layer_separator,
    parse_frontmatter,
    to_posix_relpath,
    yaml_value_to_str,
)


class TestRepositoryConsistency(unittest.TestCase):
    def test_skills_frontmatters_uniform_and_version_synced(self) -> None:
        with open(os.path.join(REPO_ROOT, "version.json"), "r", encoding="utf-8") as fh:
            expected_version = json.load(fh)["version"]
        self.assertTrue(expected_version)

        skill_folders = sorted(
            e.name
            for e in os.scandir(SKILLS_DIR)
            if e.is_dir() and e.name.startswith("rainbowllmwiki-")
        )
        self.assertGreaterEqual(
            len(skill_folders),
            7,
            "Expected all 7 rainbowllmwiki-* skills including correct",
        )

        for folder in skill_folders:
            skill_path = os.path.join(SKILLS_DIR, folder, "SKILL.md")
            with open(skill_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            parsed = parse_frontmatter(content)
            self.assertIsNotNone(parsed, f"Missing frontmatter in {folder}/SKILL.md")
            assert parsed is not None
            fm = parsed["frontmatter"]

            self.assertEqual(fm["name"], folder)
            self.assertEqual(
                fm["version"],
                expected_version,
                f"Version drift in {folder}/SKILL.md",
            )
            self.assertNotIn(
                "${RAINBOW_WIKI_PATH}",
                yaml_value_to_str(fm.get("description")),
                f"Literal env var in description of {folder}",
            )

            keys = list(fm.keys())
            self.assertEqual(
                keys[:4],
                ["name", "version", "description", "author"],
                f"Frontmatter key order mismatch in {folder}/SKILL.md",
            )

            self.assertIsInstance(fm.get("required_environment_variables"), list)
            self.assertEqual(
                fm["required_environment_variables"][0]["prompt"],
                "Where are the wiki files stored?",
                f"Inconsistent env var prompt in {folder}/SKILL.md",
            )

    def test_canonical_brain_readme_templates_satisfy_schema_invariants(self) -> None:
        for entry in MECE_DIRS:
            dir_name = entry["dir"]
            readme_path = os.path.join(BRAIN_DIR, dir_name, "README.md")
            with open(readme_path, "r", encoding="utf-8") as fh:
                content = fh.read()

            fence_match = re.search(
                r"^(`{3,})markdown\r?\n([\s\S]*?)\r?\n\1(?:\r?\n|\Z)",
                content,
                re.MULTILINE,
            )
            self.assertIsNotNone(
                fence_match, f"Missing markdown template fence in BRAIN/{dir_name}/README.md"
            )
            assert fence_match is not None

            template = fence_match.group(2)
            parsed = parse_frontmatter(template)
            self.assertIsNotNone(
                parsed,
                f"Invalid YAML frontmatter inside BRAIN/{dir_name}/README.md template",
            )
            assert parsed is not None

            for field in UNIVERSAL_BASE_FIELDS:
                self.assertIn(
                    field,
                    parsed["frontmatter"],
                    f'Missing mandatory field "{field}" in BRAIN/{dir_name}/README.md template',
                )
                self.assertIsNotNone(
                    parsed["frontmatter"][field],
                    f'Null mandatory field "{field}" in BRAIN/{dir_name}/README.md template',
                )

            self.assertIn(
                yaml_value_to_str(parsed["frontmatter"]["status"]),
                VALID_STATUSES,
                f'Non-binding status "{parsed["frontmatter"]["status"]}" in BRAIN/{dir_name}/README.md template',
            )
            self.assertTrue(
                has_two_layer_separator(parsed["body"]),
                f"Missing --- divider in BRAIN/{dir_name}/README.md template",
            )
            self.assertTrue(
                has_timeline_after_separator(parsed["body"]),
                f"Missing ## Timeline below --- in BRAIN/{dir_name}/README.md template",
            )

    def test_zero_legacy_brain_path_or_js_runtime_references(self) -> None:
        script_files = [
            os.path.join(SCRIPTS_DIR, f)
            for f in sorted(os.listdir(SCRIPTS_DIR))
            if f.endswith(".py")
        ]
        self.assertGreaterEqual(len(script_files), 9)
        self.assertEqual(
            [f for f in os.listdir(SCRIPTS_DIR) if f.endswith(".mjs")],
            [],
            "Legacy .mjs files must be removed from BRAIN/.scripts/",
        )
        self.assertFalse(
            os.path.exists(os.path.join(SCRIPTS_DIR, "__pycache__")),
            "BRAIN/.scripts/__pycache__ must not exist",
        )

        files_to_check = [
            os.path.join(REPO_ROOT, "AGENTS.md"),
            os.path.join(REPO_ROOT, "INSTALL_FOR_AGENTS.md"),
            os.path.join(SKILLS_DIR, "RESOLVER.md"),
            os.path.join(BRAIN_DIR, "RESOLVER.md"),
            os.path.join(BRAIN_DIR, "schema.md"),
            os.path.join(BRAIN_DIR, "inbox", "README.md"),
            os.path.join(BRAIN_DIR, "index.md"),
            *script_files,
            *[
                os.path.join(SKILLS_DIR, e.name, "SKILL.md")
                for e in os.scandir(SKILLS_DIR)
                if e.is_dir()
            ],
        ]

        for file_path in files_to_check:
            rel = os.path.relpath(file_path, REPO_ROOT)
            with open(file_path, "r", encoding="utf-8") as fh:
                text = fh.read()
            self.assertNotIn("BRAIN_PATH", text, f"Found legacy BRAIN_PATH in {rel}")
            self.assertNotIn("JS_RUNTIME", text, f"Found legacy JS_RUNTIME in {rel}")
            self.assertNotIn("bun ", text, f"Found legacy 'bun ' invocation in {rel}")

    def test_brain_aliases_json_sorted_newline_terminated_and_in_sync(self) -> None:
        with open(os.path.join(BRAIN_DIR, "aliases.json"), "r", encoding="utf-8") as fh:
            raw = fh.read()
        self.assertTrue(
            raw.endswith("\n"), "BRAIN/aliases.json must end with a trailing newline"
        )
        actual = json.loads(raw)
        keys = list(actual.keys())
        self.assertEqual(keys, sorted(keys))

        expected: dict[str, str] = {}
        for section in get_entity_dirs(BRAIN_DIR, include_archive=False):
            for file_path in get_all_markdown_files(
                os.path.join(BRAIN_DIR, section["dir"])
            ):
                rel_path = to_posix_relpath(BRAIN_DIR, file_path)
                with open(file_path, "r", encoding="utf-8") as fh:
                    parsed = parse_frontmatter(fh.read())
                fm = parsed["frontmatter"] if parsed else {}
                fallback_title = fm.get("title") or os.path.splitext(
                    os.path.basename(file_path)
                )[0]
                for entry in collect_entity_lookup_keys(
                    fm, yaml_value_to_str(fallback_title)
                ):
                    if entry["key"] not in expected:
                        expected[entry["key"]] = rel_path

        sorted_expected = {k: expected[k] for k in sorted(expected.keys())}
        self.assertEqual(actual, sorted_expected)

    def test_install_phase_1_1_bash_guard_fails_when_rainbow_wiki_path_unset(
        self,
    ) -> None:
        with open(
            os.path.join(REPO_ROOT, "INSTALL_FOR_AGENTS.md"), "r", encoding="utf-8"
        ) as fh:
            doc = fh.read()
        bash_match = re.search(
            r"### 1\.1[\s\S]*?```bash\r?\n([\s\S]*?)\r?\n```", doc
        )
        self.assertIsNotNone(
            bash_match, "Could not find Phase 1.1 bash block in INSTALL_FOR_AGENTS.md"
        )
        assert bash_match is not None

        env = dict(os.environ)
        env.pop("RAINBOW_WIKI_PATH", None)

        proc = subprocess.run(
            ["bash", "-c", bash_match.group(1)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertRegex(
            proc.stdout + proc.stderr,
            r"RAINBOW_WIKI_PATH environment variable is not set",
        )

    def test_install_phase_1_2_dynamic_import_of_version_py_compare_semver_works(
        self,
    ) -> None:
        version_script = os.path.join(SCRIPTS_DIR, "version.py")
        snippet = (
            "import importlib.util, sys; sys.dont_write_bytecode = True; "
            "spec = importlib.util.spec_from_file_location('rv', sys.argv[3]); "
            "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
            "print(mod.compare_semver(sys.argv[1], sys.argv[2]))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", snippet, "3.0.0", "2.0.0", version_script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "1")


if __name__ == "__main__":
    unittest.main()

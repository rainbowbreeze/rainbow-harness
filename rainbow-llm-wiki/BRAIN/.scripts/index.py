#!/usr/bin/env python3
"""Knowledge Base Index & Alias Map generator for Rainbow LLM Wiki."""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from typing import Any

sys.dont_write_bytecode = True

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lib import (  # noqa: E402
    collect_entity_lookup_keys,
    get_all_markdown_files,
    get_entity_dirs,
    parse_frontmatter,
    to_posix_relpath,
    yaml_value_to_str,
)
from resolve_brain import get_wiki_dir  # noqa: E402


def _escape_markdown_link_text(text: Any) -> str:
    s = re.sub(r"[\r\n]+", " ", yaml_value_to_str(text))
    s = re.sub(r"([\[\]])", r"\\\1", s)
    return s.strip()


def _sanitize_inline_summary(text: Any) -> str:
    return re.sub(r"[\r\n]+", " ", yaml_value_to_str(text)).strip()


def derive_fallback_summary(fm: dict[str, Any] | None = None) -> str:
    """Generates a domain-aware fallback summary when an entity has no executive summary."""
    data = fm if isinstance(fm, dict) else {}
    entity_type = yaml_value_to_str(data.get("type")).lower()

    if entity_type == "person" or data.get("role"):
        if data.get("role"):
            company = f' at {data["company"]}' if data.get("company") else ""
            return f'{data["role"]}{company}'
        if data.get("company"):
            return f'Affiliated with {data["company"]}'

    if entity_type == "company":
        parts = [p for p in (data.get("stage"), data.get("industry")) if p]
        if parts:
            return " — ".join(yaml_value_to_str(p) for p in parts)

    if entity_type == "school":
        class_levels = data.get("class_levels")
        levels = (
            f" ({', '.join(yaml_value_to_str(lv) for lv in class_levels)})"
            if isinstance(class_levels, list) and len(class_levels) > 0
            else ""
        )
        if data.get("city"):
            return f'School in {data["city"]}{levels}'

    if entity_type == "project":
        parts = []
        if data.get("status"):
            parts.append(f'Status: {data["status"]}')
        if data.get("owner"):
            parts.append(f'Owner: {data["owner"]}')
        if parts:
            return " | ".join(parts)

    if entity_type == "event":
        parts = [p for p in (data.get("start_date"), data.get("location")) if p]
        if parts:
            return " — ".join(yaml_value_to_str(p) for p in parts)

    if entity_type == "meeting" and data.get("date"):
        return f'Meeting on {data["date"]}'

    if entity_type == "deal":
        parts = [
            p
            for p in (data.get("stage"), data.get("amount"), data.get("company"))
            if p
        ]
        if parts:
            return " — ".join(yaml_value_to_str(p) for p in parts)

    if entity_type == "concept" and data.get("domain"):
        return f'Concept in {data["domain"]}'

    if entity_type == "idea" and data.get("target_domain"):
        return f'Idea for {data["target_domain"]}'

    return "No summary provided"


def build_index(wiki_dir: str, *, silent: bool = False) -> dict[str, Any]:
    """Rebuilds index.md and aliases.json inside wiki_dir."""

    def log(*args: Any) -> None:
        if not silent:
            print(*args)

    log(f"📚 Rebuilding Knowledge Base Index & Alias Map in: {wiki_dir}\n")

    aliases_map: dict[str, str] = {}
    alias_collisions: list[str] = []
    entity_dirs = get_entity_dirs(wiki_dir)

    def register_alias(key: str, rel_path: str) -> None:
        if not key:
            return
        if key in aliases_map:
            if aliases_map[key] != rel_path:
                alias_collisions.append(
                    f'Alias collision "{key}" kept for [{aliases_map[key]}], '
                    f"skipped for [{rel_path}]"
                )
            return
        aliases_map[key] = rel_path

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    chunks: list[str] = [
        "# Knowledge Base Index\n\n"
        "> Automatically generated via `python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py`.\n"
        f"> Last updated: {today}\n\n"
        "---\n\n"
    ]

    total_count = 0

    for section in entity_dirs:
        dir_path = os.path.join(wiki_dir, section["dir"])
        files = get_all_markdown_files(dir_path)
        is_archived = section["dir"] == "archive"
        chunks.append(f'## {section["title"]}\n')

        if not files:
            chunks.append(
                "*No archived entries.*\n\n" if is_archived else "*No active entries.*\n\n"
            )
            continue

        files.sort(key=lambda f: to_posix_relpath(wiki_dir, f))

        for file_path in files:
            total_count += 1
            rel_path = to_posix_relpath(wiki_dir, file_path)
            with open(file_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            parsed = parse_frontmatter(content)
            fm = parsed["frontmatter"] if parsed else {}

            raw_title = fm.get("title") or os.path.splitext(os.path.basename(file_path))[0]
            title = _escape_markdown_link_text(raw_title)
            summary_raw = (parsed["summary"] if parsed else "") or derive_fallback_summary(fm)
            summary = _sanitize_inline_summary(summary_raw)

            chunks.append(f"- [{title}]({rel_path}) — {summary}\n")

            if not is_archived:
                lookup_keys = collect_entity_lookup_keys(fm, yaml_value_to_str(raw_title))
                for entry in lookup_keys:
                    register_alias(entry["key"], rel_path)

        chunks.append("\n")

    if alias_collisions:
        log(f"⚠️  Alias Collisions ({len(alias_collisions)}):")
        for collision in alias_collisions:
            log(f"   - {collision}")
        log("")

    # Deterministic key ordering independent of OS locale
    sorted_aliases = {k: aliases_map[k] for k in sorted(aliases_map.keys())}

    index_content = "".join(chunks)
    with open(os.path.join(wiki_dir, "index.md"), "w", encoding="utf-8") as fh:
        fh.write(index_content)
    log(f"✅ Generated index.md with {total_count} indexed entities.")

    alias_count = len(sorted_aliases)
    with open(os.path.join(wiki_dir, "aliases.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(sorted_aliases, indent=2, ensure_ascii=False) + "\n")
    log(f"✅ Generated aliases.json with {alias_count} alias entries.")

    return {
        "totalCount": total_count,
        "aliasCount": alias_count,
        "aliasCollisions": alias_collisions,
        "aliasesMap": sorted_aliases,
    }


def main() -> int:
    try:
        wiki_dir = get_wiki_dir()
        build_index(wiki_dir)
        return 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

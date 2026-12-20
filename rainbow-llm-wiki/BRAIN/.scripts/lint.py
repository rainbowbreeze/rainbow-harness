#!/usr/bin/env python3
"""Knowledge Base Linter for Rainbow LLM Wiki."""

from __future__ import annotations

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
    ALLOWED_ROOT_MD_FILES,
    CANONICAL_DIR_TYPES,
    DOMAIN_RELATION_FIELDS,
    UNIVERSAL_BASE_FIELDS,
    VALID_STATUSES,
    YEAR_PARTITIONED_DIRS,
    collect_entity_lookup_keys,
    extract_markdown_links,
    get_all_markdown_files,
    get_entity_dirs,
    has_timeline_after_separator,
    has_two_layer_separator,
    is_inside_dir,
    is_kebab_case,
    is_valid_iso_date,
    normalize_phone,
    parse_frontmatter,
    resolve_relation_target,
    to_posix_relpath,
    yaml_value_to_str,
)
from resolve_brain import get_wiki_dir  # noqa: E402

DATE_FIELDS: tuple[str, ...] = (
    "updated_at",
    "date",
    "start_date",
    "end_date",
    "acquired_at",
    "patti_digitali_subscribed_at",
)
ARRAY_BASE_FIELDS: frozenset[str] = frozenset({"aliases", "tags", "relations"})
VALID_STATUS_LIST: tuple[str, ...] = (
    "active",
    "draft",
    "in-progress",
    "on-hold",
    "closed",
    "archived",
)
_YEAR_PARTITION_PATH_RE = re.compile(r"^(\d{4})/[^/]+\.md\Z")
_YEAR_DIR_RE = re.compile(r"^\d{4}\Z")
_FILENAME_YEAR_RE = re.compile(r"^(\d{4})(?:\d{4})?-")


def run_lint(wiki_dir: str, *, silent: bool = False) -> dict[str, Any]:
    """Validates all wiki entities, frontmatter schemas, uniqueness, links, and invariants."""

    def log(*args: Any) -> None:
        if not silent:
            print(*args)

    def err_log(*args: Any) -> None:
        if not silent:
            print(*args, file=sys.stderr)

    log(f"🔍 Running Knowledge Base Linter targeting: {wiki_dir}\n")
    errors: list[str] = []
    warnings: list[str] = []

    lookup_key_map: dict[str, dict[str, str]] = {}

    # 1. Validate ${RAINBOW_WIKI_PATH}/.version metadata file if present
    version_file_path = os.path.join(wiki_dir, ".version")
    if os.path.exists(version_file_path):
        try:
            with open(version_file_path, "r", encoding="utf-8") as fh:
                version_data = json.load(fh)
            if not isinstance(version_data, dict) or not version_data.get("version"):
                errors.append(
                    f'[.version] Missing mandatory field "version" in {version_file_path}'
                )
        except Exception as err:
            errors.append(f"[.version] Malformed JSON in {version_file_path}: {err}")
    else:
        warnings.append(
            f"[.version] Version file missing at {version_file_path}. "
            "Consider running a framework update."
        )

    # 1b. Validate ${RAINBOW_WIKI_PATH}/graph.json cache file if present
    graph_json_path = os.path.join(wiki_dir, "graph.json")
    if os.path.exists(graph_json_path):
        try:
            with open(graph_json_path, "r", encoding="utf-8") as fh:
                graph_data = json.load(fh)
            if (
                not isinstance(graph_data, dict)
                or not isinstance(graph_data.get("nodes"), dict)
                or not isinstance(graph_data.get("edges"), list)
            ):
                errors.append(
                    f"[graph.json] Invalid schema in {graph_json_path} (regenerate via graph.py)."
                )
        except Exception as err:
            errors.append(f"[graph.json] Malformed JSON in {graph_json_path}: {err}")

    # 2. Check for misplaced entity .md files directly in wikiDir root
    if os.path.exists(wiki_dir):
        with os.scandir(wiki_dir) as entries:
            for entry in entries:
                if (
                    entry.is_file(follow_symlinks=False)
                    and entry.name.endswith(".md")
                    and entry.name not in ALLOWED_ROOT_MD_FILES
                ):
                    errors.append(
                        f"[{entry.name}] Misplaced Markdown file in wiki root — "
                        "walk RESOLVER.md and move into a domain directory."
                    )

    entity_dirs = get_entity_dirs(wiki_dir)
    entity_count = 0

    # 3. Check inbox backlog (temporary staging invariant)
    inbox_files = get_all_markdown_files(os.path.join(wiki_dir, "inbox"))
    if inbox_files:
        warnings.append(
            f"[inbox] {len(inbox_files)} unclassified item(s) waiting in inbox/ — "
            "walk RESOLVER.md to refile."
        )

    for section in entity_dirs:
        dir_name = section["dir"]
        dir_path = os.path.join(wiki_dir, dir_name)
        files = get_all_markdown_files(dir_path)
        is_archived = dir_name == "archive"
        expected_type = CANONICAL_DIR_TYPES.get(dir_name)
        domain_ids: set[str] = set()
        domain_ids_by_year: dict[str, set[str]] = {}

        for file_path in files:
            entity_count += 1
            rel_path = to_posix_relpath(wiki_dir, file_path)
            with open(file_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            parsed = parse_frontmatter(content)

            if not parsed:
                errors.append(f"[{rel_path}] Missing or malformed YAML frontmatter.")
                continue

            frontmatter = parsed["frontmatter"]
            body = parsed["body"]

            # 4. Check ALL 8 Universal Base Schema Mandatory Fields
            for field in UNIVERSAL_BASE_FIELDS:
                value = frontmatter.get(field)
                if field in ARRAY_BASE_FIELDS:
                    if not isinstance(value, list):
                        errors.append(
                            f'[{rel_path}] Mandatory Universal Base field "{field}" '
                            "must be a YAML array (use [] if empty)."
                        )
                elif value is None or yaml_value_to_str(value).strip() == "":
                    errors.append(
                        f'[{rel_path}] Missing mandatory Universal Base field: "{field}"'
                    )

            # 5. Enforce binding status enum
            raw_status = frontmatter.get("status")
            if raw_status is not None and yaml_value_to_str(raw_status).strip() != "":
                status_str = yaml_value_to_str(raw_status).strip()
                if status_str not in VALID_STATUSES:
                    allowed = ", ".join(VALID_STATUS_LIST)
                    errors.append(
                        f'[{rel_path}] Invalid status "{status_str}". '
                        f"Allowed values: {allowed}."
                    )

            # 6. Enforce type <-> directory coherence for canonical permanent domains
            raw_type = frontmatter.get("type")
            if (
                expected_type
                and raw_type is not None
                and yaml_value_to_str(raw_type).strip() != ""
                and yaml_value_to_str(raw_type).strip() != expected_type
            ):
                errors.append(
                    f'[{rel_path}] Type "{raw_type}" does not match directory '
                    f'"{dir_name}/" (expected "{expected_type}").'
                )

            # 6b. Enforce YYYY/ year-partitioning for chronological domains (meetings/, events/)
            entity_folder_year: str | None = None
            if dir_name in YEAR_PARTITIONED_DIRS:
                rel_in_domain = to_posix_relpath(dir_path, file_path)
                year_match = _YEAR_PARTITION_PATH_RE.match(rel_in_domain)
                if not year_match:
                    basename = os.path.basename(file_path)
                    errors.append(
                        f'[{rel_path}] Chronological domain "{dir_name}/" requires '
                        f'year-partitioned path "{dir_name}/YYYY/<slug>.md" '
                        f'(e.g. "{dir_name}/2026/{basename}").'
                    )
                else:
                    folder_year = year_match.group(1)
                    entity_folder_year = folder_year
                    primary_date = (
                        frontmatter.get("date")
                        if dir_name == "meetings"
                        else frontmatter.get("start_date")
                    )
                    date_year_match: str | None = None
                    if isinstance(primary_date, str) and is_valid_iso_date(
                        primary_date.strip()
                    ):
                        date_year_match = primary_date.strip()[:4]
                    else:
                        stem = os.path.splitext(os.path.basename(file_path))[0]
                        fn_match = _FILENAME_YEAR_RE.match(stem)
                        if fn_match:
                            date_year_match = fn_match.group(1)
                    if date_year_match and date_year_match != folder_year:
                        warnings.append(
                            f'[{rel_path}] Folder year "{folder_year}" does not match '
                            f'entity date year "{date_year_match}".'
                        )

            # 7. Enforce kebab-case lowercase ID and filename match
            expected_id = os.path.splitext(os.path.basename(file_path))[0]
            raw_id = frontmatter.get("id")
            if raw_id is not None and yaml_value_to_str(raw_id).strip() != "":
                id_str = yaml_value_to_str(raw_id).strip()
                domain_ids.add(id_str)
                if entity_folder_year:
                    domain_ids_by_year.setdefault(entity_folder_year, set()).add(id_str)
                if not is_kebab_case(id_str):
                    errors.append(
                        f'[{rel_path}] ID "{id_str}" must be lowercase kebab-case '
                        "(matching /^[a-z0-9]+(?:-[a-z0-9]+)*$/)."
                    )
                if id_str != expected_id:
                    errors.append(
                        f'[{rel_path}] ID "{id_str}" does not match filename slug "{expected_id}".'
                    )

            # 8. Validate real calendar dates across date fields
            for date_field in DATE_FIELDS:
                raw_date = frontmatter.get(date_field)
                if raw_date is not None and yaml_value_to_str(raw_date).strip() != "":
                    date_str = yaml_value_to_str(raw_date).strip()
                    if not is_valid_iso_date(date_str):
                        errors.append(
                            f'[{rel_path}] Field "{date_field}" ("{date_str}") '
                            "is not a valid YYYYMMDD calendar date."
                        )

            start_date_raw = frontmatter.get("start_date")
            end_date_raw = frontmatter.get("end_date")
            if (
                start_date_raw is not None
                and end_date_raw is not None
                and is_valid_iso_date(yaml_value_to_str(start_date_raw).strip())
                and is_valid_iso_date(yaml_value_to_str(end_date_raw).strip())
                and yaml_value_to_str(end_date_raw).strip()
                < yaml_value_to_str(start_date_raw).strip()
            ):
                errors.append(
                    f'[{rel_path}] Field "end_date" ("{end_date_raw}") '
                    f'precedes "start_date" ("{start_date_raw}").'
                )

            # 9. Strict uniqueness across active entities for id, title, aliases, emails, phones
            if not is_archived:
                lookup_keys = collect_entity_lookup_keys(frontmatter, expected_id)
                for entry in lookup_keys:
                    key = entry["key"]
                    source = entry["source"]
                    raw_val = entry["raw"]
                    if key in lookup_key_map:
                        existing = lookup_key_map[key]
                        errors.append(
                            f'[{rel_path}] Duplicate lookup identifier "{raw_val}" ({source}) '
                            f'collides with [{existing["relPath"]}] ({existing["source"]}).'
                        )
                    else:
                        lookup_key_map[key] = {"relPath": rel_path, "source": source}

            # 10. Warn if emails/phones are duplicated inside aliases
            if isinstance(frontmatter.get("aliases"), list):
                contact_norms: set[str] = set()
                if isinstance(frontmatter.get("emails"), list):
                    for email in frontmatter["emails"]:
                        n = yaml_value_to_str(email).lower().strip()
                        if n:
                            contact_norms.add(n)
                if isinstance(frontmatter.get("phones"), list):
                    for phone in frontmatter["phones"]:
                        phone_s = yaml_value_to_str(phone)
                        n = phone_s.lower().strip()
                        np = normalize_phone(phone_s)
                        if n:
                            contact_norms.add(n)
                        if np:
                            contact_norms.add(np)
                for alias in frontmatter["aliases"]:
                    alias_s = yaml_value_to_str(alias)
                    norm_alias = alias_s.lower().strip()
                    norm_phone_alias = normalize_phone(alias_s)
                    if norm_alias in contact_norms or (
                        norm_phone_alias and norm_phone_alias in contact_norms
                    ):
                        warnings.append(
                            f'[{rel_path}] Alias "{alias}" duplicates a value already '
                            "listed in emails/phones (omit it from aliases)."
                        )

            # 11. Validate domain relation fields & explicit frontmatter relations
            domain_relation_targets: set[str] = set()
            for spec in DOMAIN_RELATION_FIELDS:
                field = spec["field"]
                require_slash = bool(spec.get("requireSlashPath", False))
                val = frontmatter.get(field)
                if val is None:
                    continue
                items = val if isinstance(val, list) else [val]
                for raw in items:
                    if not isinstance(raw, str):
                        continue
                    target_str = raw.strip()
                    if not target_str:
                        continue
                    if require_slash and "/" not in target_str:
                        continue

                    resolved = resolve_relation_target(wiki_dir, target_str)
                    if not resolved or not resolved["is_inside_wiki"]:
                        errors.append(
                            f'[{rel_path}] Field "{field}" target "{target_str}" '
                            "escapes wiki directory (path traversal blocked)."
                        )
                        continue
                    domain_relation_targets.add(resolved["rel_path"])
                    if resolved["rel_path"] == rel_path:
                        errors.append(
                            f'[{rel_path}] Self-referencing target in field "{field}": "{target_str}".'
                        )
                        continue
                    if not is_archived and resolved["rel_path"].startswith("archive/"):
                        warnings.append(
                            f'[{rel_path}] Active entity links via field "{field}" '
                            f'to archived target: "{target_str}".'
                        )
                    if not resolved["exists"]:
                        msg = f'[{rel_path}] Unresolved target in field "{field}": "{target_str}"'
                        if is_archived:
                            warnings.append(msg)
                        else:
                            errors.append(msg)

            if isinstance(frontmatter.get("relations"), list):
                seen_relations: set[str] = set()
                for rel in frontmatter["relations"]:
                    if (
                        not isinstance(rel, dict)
                        or not rel.get("target")
                        or not isinstance(rel.get("target"), str)
                    ):
                        errors.append(
                            f'[{rel_path}] Malformed entry in "relations" '
                            '(expected object with "target" and "type").'
                        )
                        continue
                    rel_target = rel["target"]
                    rel_type = rel.get("type")
                    if (
                        not rel_type
                        or not isinstance(rel_type, str)
                        or rel_type.strip() == ""
                    ):
                        errors.append(
                            f'[{rel_path}] Relation to "{rel_target}" is missing "type".'
                        )

                    resolved = resolve_relation_target(wiki_dir, rel_target)
                    if not resolved or not resolved["is_inside_wiki"]:
                        errors.append(
                            f'[{rel_path}] Relation target "{rel_target}" '
                            "escapes wiki directory (path traversal blocked)."
                        )
                        continue

                    if resolved["rel_path"] in domain_relation_targets:
                        warnings.append(
                            f'[{rel_path}] Relation to "{rel_target}" duplicates a target '
                            'already declared in a domain field (omit redundant entry from "relations").'
                        )

                    rel_type_str = yaml_value_to_str(rel_type).strip() if rel_type else ""
                    rel_sig = f'{resolved["rel_path"]}::{rel_type_str}'
                    if rel_sig in seen_relations:
                        warnings.append(
                            f'[{rel_path}] Duplicate relation entry to "{rel_target}" '
                            f'(type: "{rel_type or ""}").'
                        )
                    else:
                        seen_relations.add(rel_sig)

                    if resolved["rel_path"] == rel_path:
                        errors.append(
                            f'[{rel_path}] Self-referencing relation target: "{rel_target}".'
                        )
                        continue

                    if not is_archived and resolved["rel_path"].startswith("archive/"):
                        warnings.append(
                            f'[{rel_path}] Active entity links via relation to archived target: "{rel_target}".'
                        )

                    if not resolved["exists"]:
                        msg = f'[{rel_path}] Unresolved relation target: "{rel_target}"'
                        if is_archived:
                            warnings.append(msg)
                        else:
                            errors.append(msg)

            # 12. Two-Layer separator (---) AND ## Timeline section below it
            if not has_two_layer_separator(body):
                msg = (
                    f"[{rel_path}] Missing two-layer divider (---) "
                    "separating Compiled Truth from Timeline."
                )
                if is_archived:
                    warnings.append(msg)
                else:
                    errors.append(msg)
            elif not has_timeline_after_separator(body):
                msg = (
                    f'[{rel_path}] Missing "## Timeline" heading below '
                    "the two-layer divider (---)."
                )
                if is_archived:
                    warnings.append(msg)
                else:
                    errors.append(msg)

            # 13. Markdown Link Integrity (ignoring code blocks and inline code)
            links = extract_markdown_links(body)
            for link in links:
                if (
                    link["is_external"]
                    or link["is_anchor_only"]
                    or not link["clean_path"]
                ):
                    continue
                target_abs = os.path.abspath(
                    os.path.join(os.path.dirname(file_path), link["clean_path"])
                )

                if not is_inside_dir(wiki_dir, target_abs):
                    errors.append(
                        f'[{rel_path}] Relative link "{link["target"]}" '
                        "escapes wiki directory (path traversal blocked)."
                    )
                    continue

                if target_abs == os.path.abspath(file_path) and "#" not in link["target"]:
                    warnings.append(
                        f'[{rel_path}] Self-referencing Markdown link: "{link["target"]}".'
                    )

                if not os.path.exists(target_abs):
                    msg = f'[{rel_path}] Broken relative link: "{link["target"]}"'
                    if is_archived:
                        warnings.append(msg)
                    else:
                        errors.append(msg)

        # 14. Check for orphaned or mispartitioned .raw/ sidecars
        raw_dir = os.path.join(dir_path, ".raw")
        if os.path.isdir(raw_dir):
            if dir_name in YEAR_PARTITIONED_DIRS:
                with os.scandir(raw_dir) as raw_entries:
                    for raw_entry in raw_entries:
                        if raw_entry.name.startswith("."):
                            continue
                        if raw_entry.is_file(follow_symlinks=False):
                            errors.append(
                                f'[{dir_name}/.raw/{raw_entry.name}] Raw sidecar in chronological '
                                f'domain "{dir_name}/" must be placed inside "{dir_name}/.raw/YYYY/".'
                            )
                        elif raw_entry.is_dir(follow_symlinks=False):
                            if not _YEAR_DIR_RE.fullmatch(raw_entry.name):
                                errors.append(
                                    f'[{dir_name}/.raw/{raw_entry.name}/] Unexpected subdirectory '
                                    f'inside "{dir_name}/.raw/" (expected YYYY/ year folder).'
                                )
                                continue
                            raw_year = raw_entry.name
                            year_ids = domain_ids_by_year.get(raw_year, set())
                            with os.scandir(raw_entry.path) as year_entries:
                                for f_entry in year_entries:
                                    if (
                                        not f_entry.is_file(follow_symlinks=False)
                                        or f_entry.name.startswith(".")
                                    ):
                                        continue
                                    matches_year_entity = any(
                                        f_entry.name == eid
                                        or f_entry.name.startswith(f"{eid}-")
                                        or f_entry.name.startswith(f"{eid}.")
                                        for eid in year_ids
                                    )
                                    if not matches_year_entity:
                                        matches_other_year = any(
                                            f_entry.name == eid
                                            or f_entry.name.startswith(f"{eid}-")
                                            or f_entry.name.startswith(f"{eid}.")
                                            for eid in domain_ids
                                        )
                                        if matches_other_year:
                                            warnings.append(
                                                f"[{dir_name}/.raw/{raw_year}/{f_entry.name}] Raw sidecar "
                                                f'year "{raw_year}" does not match entity year folder '
                                                f"in {dir_name}/."
                                            )
                                        else:
                                            warnings.append(
                                                f"[{dir_name}/.raw/{raw_year}/{f_entry.name}] Orphaned raw "
                                                f"sidecar with no matching entity slug in "
                                                f"{dir_name}/{raw_year}/."
                                            )
            else:
                with os.scandir(raw_dir) as raw_entries:
                    for raw_entry in raw_entries:
                        if not raw_entry.is_file(follow_symlinks=False) or raw_entry.name.startswith("."):
                            continue
                        matches_entity = any(
                            raw_entry.name == eid
                            or raw_entry.name.startswith(f"{eid}-")
                            or raw_entry.name.startswith(f"{eid}.")
                            for eid in domain_ids
                        )
                        if not matches_entity:
                            warnings.append(
                                f"[{dir_name}/.raw/{raw_entry.name}] Orphaned raw sidecar "
                                f"with no matching entity slug in {dir_name}/."
                            )

    log(f"Scanned {entity_count} entity file(s) across {len(entity_dirs)} domain(s).")

    if warnings:
        log(f"\n⚠️  Warnings ({len(warnings)}):")
        for w in warnings:
            log(f"   - {w}")

    if errors:
        err_log(f"\n❌ Errors ({len(errors)}):")
        for e in errors:
            err_log(f"   - {e}")
        err_log("\n❌ Lint check failed.")
    else:
        log("\n✅ All lint checks passed successfully!")

    return {
        "errors": errors,
        "warnings": warnings,
        "entityCount": entity_count,
        "domainCount": len(entity_dirs),
    }


def main() -> int:
    try:
        wiki_dir = get_wiki_dir()
        result = run_lint(wiki_dir)
        return 1 if result["errors"] else 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

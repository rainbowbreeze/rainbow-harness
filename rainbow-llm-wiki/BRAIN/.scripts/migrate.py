#!/usr/bin/env python3
"""Extensible, versioned migration runner for Rainbow LLM Wiki.

Executes ordered SemVer-gated migration steps (`fromVersion < step.targetVersion <= toVersion`),
tracks applied migrations in `${RAINBOW_WIKI_PATH}/.version`, supports `--dry-run`, `--list`,
`--all`, `--from`, `--to`, and `--json`, and is designed to be idempotent.

Adding future migrations:
  Append a new entry to `MIGRATIONS` with a unique `id`, SemVer `targetVersion`, `description`,
  and an idempotent `run(wiki_dir, *, dry_run=False, from_version=None, to_version=None)` function.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from collections.abc import Callable
from typing import Any

sys.dont_write_bytecode = True

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lib import (  # noqa: E402
    CANONICAL_DIR_TYPES,
    DOMAIN_RELATION_FIELDS,
    VALID_STATUSES,
    YEAR_PARTITIONED_DIRS,
    get_all_markdown_files,
    get_entity_dirs,
    has_timeline_after_separator,
    has_two_layer_separator,
    is_inside_dir,
    is_valid_compact_date,
    is_valid_iso_date,
    is_valid_legacy_iso_date,
    normalize_phone,
    parse_frontmatter,
    resolve_relation_target,
    to_posix_relpath,
    yaml_value_to_str,
)
from resolve_brain import get_wiki_dir, get_workspace_root  # noqa: E402
from version import compare_semver, get_installed_version  # noqa: E402

LEGACY_STATUS_MAP: dict[str, str] = {
    # -> active
    "active": "active",
    "upcoming": "active",
    "attending": "active",
    "speaking": "active",
    "published": "active",
    "validated": "active",
    # -> draft
    "draft": "draft",
    "raw": "draft",
    "idea": "draft",
    "outline": "draft",
    "planning": "draft",
    # -> in-progress
    "in-progress": "in-progress",
    "evaluating": "in-progress",
    "term-sheet": "in-progress",
    # -> on-hold
    "on-hold": "on-hold",
    "dormant": "on-hold",
    "inactive": "on-hold",
    # -> closed
    "closed": "closed",
    "completed": "closed",
    "cancelled": "closed",
    "canceled": "closed",
    "passed": "closed",
    "discarded": "closed",
    "graduated": "closed",
    "former": "closed",
    "acquired": "closed",
    "dead": "closed",
    # -> archived
    "archived": "archived",
    "historical": "archived",
}

_RAW_FM_RE = re.compile(
    r"^(---[ \t]*\r?\n)([\s\S]*?)(\r?\n---[ \t]*(?:\r?\n|\Z))"
)
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_EXTERNAL_URL_RE = re.compile(
    r"^(https?:|mailto:|tel:|data:|javascript:|file:)", re.IGNORECASE
)
_H1_RE = re.compile(r"^#\s+(.+?)[ \t]*$", re.MULTILINE)
_LEGACY_DATE_TOKEN_RE = re.compile(r"(?<![/\w.-])(\d{4})-(\d{2})-(\d{2})(?![/\w.-])")
_LEGACY_DATE_IN_NAME_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_TRANSCRIPT_HEADING_RE = re.compile(
    r"^##\s+Full Transcript(?:\s*/\s*Raw Notes)?[ \t]*$", re.MULTILINE
)
_NEXT_H2_RE = re.compile(r"^##\s+", re.MULTILINE)
_MIGRATION_DATE_FIELDS: tuple[str, ...] = (
    "updated_at",
    "date",
    "start_date",
    "end_date",
    "acquired_at",
    "patti_digitali_subscribed_at",
)


def _is_any_valid_date(val: Any) -> bool:
    return is_valid_compact_date(val) or is_valid_legacy_iso_date(val)


def _today_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")


def _compact_legacy_dates_in_name(name: str) -> str:
    """Replaces valid calendar YYYY-MM-DD substrings inside a filename/slug with YYYYMMDD."""

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        if is_valid_legacy_iso_date(raw):
            return f"{match.group(1)}{match.group(2)}{match.group(3)}"
        return raw

    return _LEGACY_DATE_IN_NAME_RE.sub(_repl, name)


def _compact_legacy_dates_in_markdown_body(body: str) -> tuple[str, bool]:
    """Replaces standalone valid YYYY-MM-DD dates in non-code Markdown lines with YYYYMMDD."""
    lines = body.splitlines(keepends=True)
    in_fence = False
    fence_char = ""
    fence_len = 0
    changed = False
    out: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        nonlocal changed
        raw = match.group(0)
        if is_valid_legacy_iso_date(raw):
            changed = True
            return f"{match.group(1)}{match.group(2)}{match.group(3)}"
        return raw

    for line in lines:
        stripped_nl = line.rstrip("\r\n")
        if not in_fence:
            fm = _FENCE_OPEN_RE.match(stripped_nl)
            if fm:
                in_fence = True
                fence_char = fm.group(1)[0]
                fence_len = len(fm.group(1))
                out.append(line)
                continue
            out.append(_LEGACY_DATE_TOKEN_RE.sub(_repl, line))
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(stripped_nl):
                in_fence = False
            out.append(line)

    return "".join(out), changed


def _slug_to_title(slug: str) -> str:
    return " ".join(
        w[0].upper() + w[1:] for w in slug.split("-") if w
    )


def _format_yaml_inline_array(items: Any) -> str:
    if not isinstance(items, list) or len(items) == 0:
        return "[]"
    formatted = ", ".join(
        json.dumps(yaml_value_to_str(item), ensure_ascii=False) for item in items
    )
    return f"[{formatted}]"


def _format_yaml_relations_lines(relations: Any) -> list[str]:
    if not isinstance(relations, list) or len(relations) == 0:
        return ["relations: []"]
    lines = ["relations:"]
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        target_s = json.dumps(
            yaml_value_to_str(rel.get("target") or ""), ensure_ascii=False
        )
        type_s = json.dumps(
            yaml_value_to_str(rel.get("type") or ""), ensure_ascii=False
        )
        lines.append(f"  - target: {target_s}")
        lines.append(f"    type: {type_s}")
    return lines


def _split_raw_frontmatter(content: str) -> dict[str, Any] | None:
    """Splits a markdown file into raw frontmatter lines and body preserving BOM and EOL."""
    has_bom = content.startswith("\ufeff")
    text = content[1:] if has_bom else content
    match = _RAW_FM_RE.match(text)
    if not match:
        return None

    eol = "\r\n" if "\r\n" in match.group(1) else "\n"
    return {
        "bom": "\ufeff" if has_bom else "",
        "eol": eol,
        "open_fence": match.group(1),
        "yaml_lines": re.split(r"\r?\n", match.group(2)),
        "close_fence": match.group(3),
        "body": text[match.end() :],
    }


def _find_top_level_key_range(yaml_lines: list[str], key: str) -> tuple[int, int] | None:
    """Finds the (start, end) line range of a top-level YAML key (indent 0)."""
    key_re = re.compile(rf"^{re.escape(key)}\s*:(?:\s.*|\s*)\Z")
    start = -1
    for i, line in enumerate(yaml_lines):
        if key_re.match(line):
            start = i
            break
    if start == -1:
        return None

    end = start + 1
    while end < len(yaml_lines):
        line = yaml_lines[end]
        if line.strip() == "" or line.lstrip().startswith("#"):
            peek = end + 1
            while peek < len(yaml_lines) and (
                yaml_lines[peek].strip() == ""
                or yaml_lines[peek].lstrip().startswith("#")
            ):
                peek += 1
            if peek < len(yaml_lines) and (
                re.match(r"^\s+", yaml_lines[peek])
                or re.match(r"^-(?:\s|\Z)", yaml_lines[peek])
            ):
                end += 1
                continue
            break
        if re.match(r"^\s+", line) or re.match(r"^-(?:\s|\Z)", line):
            end += 1
            continue
        break

    return start, end


def _replace_or_insert_yaml_field(
    yaml_lines: list[str],
    key: str,
    replacement_lines: str | list[str],
    insert_before_key: str | None = "updated_at",
) -> None:
    lines_to_insert = (
        replacement_lines
        if isinstance(replacement_lines, list)
        else [replacement_lines]
    )
    key_range = _find_top_level_key_range(yaml_lines, key)
    if key_range is not None:
        start, end = key_range
        yaml_lines[start:end] = lines_to_insert
        return
    if insert_before_key:
        anchor = _find_top_level_key_range(yaml_lines, insert_before_key)
        if anchor is not None:
            yaml_lines[anchor[0] : anchor[0]] = lines_to_insert
            return
    yaml_lines.extend(lines_to_insert)


def _find_first_body_divider_line(body_lines: list[str]) -> int:
    """Finds the line index of the first genuine `---` rule outside fenced code blocks."""
    in_fence = False
    fence_char = ""
    fence_len = 0

    for i, line in enumerate(body_lines):
        if not in_fence:
            fence_match = _FENCE_OPEN_RE.match(line)
            if fence_match:
                in_fence = True
                fence_char = fence_match.group(1)[0]
                fence_len = len(fence_match.group(1))
                continue
            if re.match(r"^\s*---\s*\Z", line):
                return i
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(line):
                in_fence = False
                fence_char = ""
                fence_len = 0
    return -1


def _rewrite_markdown_links_in_body(
    body: str, transform_target: Callable[[str], str | None]
) -> dict[str, Any]:
    """Rewrites inline Markdown link destinations outside fenced code and inline code spans."""
    lines = re.split(r"\r?\n", body)
    eol = "\r\n" if "\r\n" in body else "\n"
    in_fence = False
    fence_char = ""
    fence_len = 0
    changed = False

    def rewrite_line(line: str) -> str:
        nonlocal changed
        out: list[str] = []
        i = 0
        length = len(line)
        while i < length:
            # Skip inline code spans
            if line[i] == "`":
                tick_len = 0
                while i + tick_len < length and line[i + tick_len] == "`":
                    tick_len += 1
                j = i + tick_len
                closed_at = -1
                while j < length:
                    if line[j] == "`":
                        close_len = 0
                        while j + close_len < length and line[j + close_len] == "`":
                            close_len += 1
                        if close_len == tick_len:
                            closed_at = j + close_len
                            break
                        j += close_len
                    else:
                        j += 1
                if closed_at != -1:
                    out.append(line[i:closed_at])
                    i = closed_at
                    continue
                out.append(line[i : i + tick_len])
                i += tick_len
                continue

            if line[i] == "[" and (i == 0 or line[i - 1] != "\\"):
                depth = 0
                j = i
                while j < length:
                    if line[j] == "\\":
                        j += 2
                        continue
                    if line[j] == "[":
                        depth += 1
                    elif line[j] == "]":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                if depth == 0 and j + 1 < length and line[j + 1] == "(":
                    p = j + 2
                    paren_depth = 1
                    in_angle = False
                    in_quote = ""
                    while p < length and paren_depth > 0:
                        ch = line[p]
                        if ch == "\\":
                            p += 2
                            continue
                        if in_quote:
                            if ch == in_quote:
                                in_quote = ""
                        elif in_angle:
                            if ch == ">":
                                in_angle = False
                        else:
                            if ch == "<":
                                in_angle = True
                            elif ch in ('"', "'"):
                                in_quote = ch
                            elif ch == "(":
                                paren_depth += 1
                            elif ch == ")":
                                paren_depth -= 1
                        p += 1
                    if paren_depth == 0:
                        inner = line[j + 2 : p - 1]
                        trimmed = inner.strip()
                        is_external = bool(_EXTERNAL_URL_RE.match(trimmed))
                        if trimmed and not is_external and not trimmed.startswith("#"):
                            ws_match = re.match(r"^(\S+)([\s\S]*)\Z", trimmed)
                            url_token = ws_match.group(1) if ws_match else trimmed
                            suffix_title = ws_match.group(2) if ws_match else ""
                            hash_idx = url_token.find("#")
                            query_idx = url_token.find("?")
                            if hash_idx == -1:
                                split_idx = query_idx
                            elif query_idx == -1:
                                split_idx = hash_idx
                            else:
                                split_idx = min(hash_idx, query_idx)
                            clean_path = (
                                url_token if split_idx == -1 else url_token[:split_idx]
                            )
                            url_suffix = (
                                "" if split_idx == -1 else url_token[split_idx:]
                            )
                            updated = transform_target(clean_path)
                            if updated and updated != clean_path:
                                changed = True
                                out.append(
                                    f"{line[i : j + 2]}{updated}{url_suffix}{suffix_title})"
                                )
                                i = p
                                continue
                        out.append(line[i:p])
                        i = p
                        continue

            out.append(line[i])
            i += 1
        return "".join(out)

    out_lines: list[str] = []
    for line in lines:
        if not in_fence:
            fence_match = _FENCE_OPEN_RE.match(line)
            if fence_match:
                in_fence = True
                fence_char = fence_match.group(1)[0]
                fence_len = len(fence_match.group(1))
                out_lines.append(line)
                continue
            out_lines.append(rewrite_line(line))
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(line):
                in_fence = False
                fence_char = ""
                fence_len = 0
            out_lines.append(line)

    return {"body": eol.join(out_lines), "changed": changed}


def _migrate_to_2_0_0_schema_hardening(
    wiki_dir: str,
    *,
    dry_run: bool = False,
    from_version: str | None = None,
    to_version: str | None = None,
) -> dict[str, Any]:
    """Migration 2.0.0 (Step 1): aligns v1.x entity files with v2.0.0 schema invariants."""
    del from_version, to_version
    modified_files: list[dict[str, Any]] = []
    manual_review: list[str] = []
    entity_dirs = get_entity_dirs(wiki_dir)
    date_now = _today_iso()

    for section in entity_dirs:
        dir_name = section["dir"]
        dir_path = os.path.join(wiki_dir, dir_name)
        files = get_all_markdown_files(dir_path)
        is_archived = dir_name == "archive"

        for file_path in files:
            rel_path = to_posix_relpath(wiki_dir, file_path)
            with open(file_path, "r", encoding="utf-8") as fh:
                original_content = fh.read()
            parsed = parse_frontmatter(original_content)
            split = _split_raw_frontmatter(original_content)

            if not parsed or not split:
                manual_review.append(
                    f"[{rel_path}] Missing or unparseable YAML frontmatter — fix manually."
                )
                continue

            fm = parsed["frontmatter"]
            yaml_lines = list(split["yaml_lines"])
            body = split["body"]
            changes: list[str] = []
            filename_slug = os.path.splitext(os.path.basename(file_path))[0]

            # 1. Ensure mandatory scalar fields: type, id, title
            raw_type = fm.get("type")
            if raw_type is None or yaml_value_to_str(raw_type).strip() == "":
                inferred_type = CANONICAL_DIR_TYPES.get(
                    dir_name, "inbox" if dir_name == "inbox" else "note"
                )
                _replace_or_insert_yaml_field(
                    yaml_lines, "type", f"type: {inferred_type}", "id"
                )
                changes.append(f"added missing type: {inferred_type}")
            elif (
                dir_name in CANONICAL_DIR_TYPES
                and yaml_value_to_str(raw_type).strip() != CANONICAL_DIR_TYPES[dir_name]
            ):
                manual_review.append(
                    f'[{rel_path}] Type "{raw_type}" does not match directory "{dir_name}/" '
                    f'(expected "{CANONICAL_DIR_TYPES[dir_name]}") — move file or update type manually.'
                )

            raw_id = fm.get("id")
            if raw_id is None or yaml_value_to_str(raw_id).strip() == "":
                inferred_id = re.sub(
                    r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", filename_slug.lower())
                )
                _replace_or_insert_yaml_field(
                    yaml_lines, "id", f"id: {inferred_id}", "title"
                )
                changes.append(f"added missing id: {inferred_id}")

            raw_title = fm.get("title")
            if raw_title is None or yaml_value_to_str(raw_title).strip() == "":
                h1_match = _H1_RE.search(body)
                inferred_title = (
                    h1_match.group(1).strip()
                    if h1_match
                    else _slug_to_title(filename_slug)
                )
                _replace_or_insert_yaml_field(
                    yaml_lines,
                    "title",
                    f"title: {json.dumps(inferred_title, ensure_ascii=False)}",
                    "aliases",
                )
                changes.append(f"added missing title: {inferred_title}")

            # 2. Ensure mandatory aliases array & remove duplicated emails/phones
            if not isinstance(fm.get("aliases"), list):
                _replace_or_insert_yaml_field(
                    yaml_lines, "aliases", "aliases: []", "status"
                )
                changes.append("initialized mandatory aliases: []")
            else:
                contact_set: set[str] = set()
                if isinstance(fm.get("emails"), list):
                    for email in fm["emails"]:
                        n = yaml_value_to_str(email).lower().strip()
                        if n:
                            contact_set.add(n)
                if isinstance(fm.get("phones"), list):
                    for phone in fm["phones"]:
                        phone_s = yaml_value_to_str(phone)
                        n = phone_s.lower().strip()
                        np = normalize_phone(phone_s)
                        if n:
                            contact_set.add(n)
                        if np:
                            contact_set.add(np)
                if contact_set:
                    deduped_aliases = [
                        alias
                        for alias in fm["aliases"]
                        if yaml_value_to_str(alias).lower().strip() not in contact_set
                        and not (
                            normalize_phone(yaml_value_to_str(alias))
                            and normalize_phone(yaml_value_to_str(alias)) in contact_set
                        )
                    ]
                    if len(deduped_aliases) != len(fm["aliases"]):
                        removed_count = len(fm["aliases"]) - len(deduped_aliases)
                        _replace_or_insert_yaml_field(
                            yaml_lines,
                            "aliases",
                            f"aliases: {_format_yaml_inline_array(deduped_aliases)}",
                        )
                        changes.append(
                            f"removed {removed_count} duplicated email/phone entry(ies) from aliases"
                        )

            # 3. Enforce binding status enum
            raw_status = (
                yaml_value_to_str(fm.get("status")).strip()
                if fm.get("status") is not None
                else ""
            )
            if is_archived:
                if raw_status != "archived":
                    _replace_or_insert_yaml_field(
                        yaml_lines, "status", "status: archived", "tags"
                    )
                    changes.append(f'status {raw_status or "<missing>"} -> archived')
            elif not raw_status:
                if dir_name in ("inbox", "ideas", "writing"):
                    default_status = "draft"
                elif dir_name == "meetings":
                    default_status = "closed"
                else:
                    default_status = "active"
                _replace_or_insert_yaml_field(
                    yaml_lines, "status", f"status: {default_status}", "tags"
                )
                changes.append(f"added missing status: {default_status}")
            elif raw_status not in VALID_STATUSES:
                mapped = LEGACY_STATUS_MAP.get(raw_status.lower(), "active")
                _replace_or_insert_yaml_field(
                    yaml_lines, "status", f"status: {mapped}", "tags"
                )
                changes.append(f'mapped legacy status "{raw_status}" -> "{mapped}"')

            if not isinstance(fm.get("tags"), list):
                _replace_or_insert_yaml_field(
                    yaml_lines, "tags", "tags: []", "relations"
                )
                changes.append("initialized mandatory tags: []")

            # 4. Ensure mandatory relations array & deduplicate entries declared in domain fields
            if not isinstance(fm.get("relations"), list):
                _replace_or_insert_yaml_field(
                    yaml_lines, "relations", "relations: []", "updated_at"
                )
                changes.append("initialized mandatory relations: []")
            elif len(fm["relations"]) > 0:
                domain_targets: set[str] = set()
                for spec in DOMAIN_RELATION_FIELDS:
                    field = spec["field"]
                    require_slash = bool(spec.get("requireSlashPath", False))
                    val = fm.get(field)
                    if val is None:
                        continue
                    items = val if isinstance(val, list) else [val]
                    for raw in items:
                        if not isinstance(raw, str):
                            continue
                        t = raw.strip()
                        if not t or (require_slash and "/" not in t):
                            continue
                        res = resolve_relation_target(wiki_dir, t)
                        if res and res["is_inside_wiki"]:
                            domain_targets.add(res["rel_path"])
                if domain_targets:
                    filtered: list[Any] = []
                    for rel in fm["relations"]:
                        if not isinstance(rel, dict) or not isinstance(
                            rel.get("target"), str
                        ):
                            filtered.append(rel)
                            continue
                        res = resolve_relation_target(wiki_dir, rel["target"])
                        if not (
                            res
                            and res["is_inside_wiki"]
                            and res["rel_path"] in domain_targets
                        ):
                            filtered.append(rel)
                    if len(filtered) != len(fm["relations"]):
                        removed_count = len(fm["relations"]) - len(filtered)
                        _replace_or_insert_yaml_field(
                            yaml_lines,
                            "relations",
                            _format_yaml_relations_lines(filtered),
                        )
                        changes.append(
                            f"removed {removed_count} redundant relation(s) "
                            "already declared in domain fields"
                        )

            # 5. Ensure valid updated_at
            effective_date = date_now
            raw_updated_at = fm.get("updated_at")
            if raw_updated_at is not None and _is_any_valid_date(
                yaml_value_to_str(raw_updated_at).strip()
            ):
                effective_date = yaml_value_to_str(raw_updated_at).strip()
            elif (
                raw_updated_at is None
                or yaml_value_to_str(raw_updated_at).strip() == ""
            ):
                candidate_date = next(
                    (
                        yaml_value_to_str(d).strip()
                        for d in (fm.get("date"), fm.get("start_date"))
                        if d is not None
                        and _is_any_valid_date(yaml_value_to_str(d).strip())
                    ),
                    None,
                )
                effective_date = candidate_date or date_now
                _replace_or_insert_yaml_field(
                    yaml_lines,
                    "updated_at",
                    f'updated_at: "{effective_date}"',
                    None,
                )
                changes.append(f'added missing updated_at: "{effective_date}"')
            else:
                manual_review.append(
                    f'[{rel_path}] Invalid calendar date in updated_at ("{raw_updated_at}") — fix manually.'
                )

            # 6. Ensure --- two-layer divider AND ## Timeline below ---
            eol = split["eol"]
            if not has_two_layer_separator(body):
                trimmed_body = body.rstrip()
                body = (
                    f"{trimmed_body}{eol}{eol}---{eol}{eol}## Timeline{eol}"
                    f"- **{effective_date}** | [Migration: 2.0.0] — "
                    f"Added two-layer divider and Timeline section.{eol}"
                )
                changes.append("added missing --- divider and ## Timeline section")
            elif not has_timeline_after_separator(body):
                body_lines = re.split(r"\r?\n", body)
                div_idx = _find_first_body_divider_line(body_lines)
                if div_idx != -1:
                    insertion = [
                        "",
                        "## Timeline",
                        f"- **{effective_date}** | [Migration: 2.0.0] — "
                        "Added Timeline section for v2.0.0 schema compliance.",
                    ]
                    body_lines[div_idx + 1 : div_idx + 1] = insertion
                    body = eol.join(body_lines)
                    changes.append("inserted ## Timeline section below --- divider")

            if changes:
                updated_content = (
                    f'{split["bom"]}{split["open_fence"]}'
                    f'{eol.join(yaml_lines)}{split["close_fence"]}{body}'
                )
                if not dry_run:
                    with open(file_path, "w", encoding="utf-8") as fh:
                        fh.write(updated_content)
                modified_files.append({"path": rel_path, "changes": changes})

    return {"modifiedFiles": modified_files, "manualReview": manual_review}


def _infer_entity_year(
    dir_name: str, file_path: str, fm: dict[str, Any] | None
) -> str:
    data = fm if isinstance(fm, dict) else {}
    candidates = (
        (data.get("date"), data.get("updated_at"))
        if dir_name == "meetings"
        else (data.get("start_date"), data.get("date"), data.get("updated_at"))
    )
    for val in candidates:
        if isinstance(val, str) and _is_any_valid_date(val.strip()):
            return val.strip()[:4]
    slug = os.path.splitext(os.path.basename(file_path))[0]
    slug_match = re.match(r"^(\d{4})(?:\d{4})?-", slug)
    if slug_match:
        return slug_match.group(1)
    return str(datetime.datetime.now(datetime.timezone.utc).year)


def _migrate_to_2_0_0_year_partition(
    wiki_dir: str,
    *,
    dry_run: bool = False,
    from_version: str | None = None,
    to_version: str | None = None,
) -> dict[str, Any]:
    """Migration 2.0.0 (Step 2): partitions flat meetings/ and events/ files into YYYY/."""
    del from_version, to_version
    modified_files: list[dict[str, Any]] = []
    manual_review: list[str] = []
    moves: list[dict[str, str]] = []
    moved_abs_map: dict[str, str] = {}
    moved_slug_map: dict[str, str] = {}

    # 1. Discover flat .md files directly inside meetings/ and events/
    for dir_name in sorted(YEAR_PARTITIONED_DIRS):
        dir_path = os.path.join(wiki_dir, dir_name)
        if not os.path.exists(dir_path):
            continue

        with os.scandir(dir_path) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if (
                    not entry.is_file(follow_symlinks=False)
                    or not entry.name.endswith(".md")
                    or entry.name == "README.md"
                ):
                    continue
                old_abs = os.path.abspath(os.path.join(dir_path, entry.name))
                with open(old_abs, "r", encoding="utf-8") as fh:
                    content = fh.read()
                parsed = parse_frontmatter(content)
                year = _infer_entity_year(
                    dir_name, old_abs, parsed["frontmatter"] if parsed else {}
                )
                new_abs = os.path.abspath(os.path.join(dir_path, year, entry.name))
                old_rel = to_posix_relpath(wiki_dir, old_abs)
                new_rel = to_posix_relpath(wiki_dir, new_abs)

                if os.path.exists(new_abs):
                    manual_review.append(
                        f"[{old_rel}] Cannot move to [{new_rel}] because target "
                        "already exists — resolve manually."
                    )
                    continue

                moves.append(
                    {
                        "dirName": dir_name,
                        "year": year,
                        "oldAbs": old_abs,
                        "newAbs": new_abs,
                        "oldRel": old_rel,
                        "newRel": new_rel,
                    }
                )
                moved_abs_map[old_abs] = new_abs
                moved_slug_map[re.sub(r"\.md\Z", "", old_rel)] = re.sub(
                    r"\.md\Z", "", new_rel
                )

    if not moves:
        return {"modifiedFiles": modified_files, "manualReview": manual_review}

    def rewrite_frontmatter_targets(yaml_text: str) -> str:
        updated = yaml_text
        for old_slug, new_slug in moved_slug_map.items():
            pattern = re.compile(
                rf'(["\'\s]|^)({re.escape(old_slug)}(?:\.md)?)(?=["\'\s,#]|\Z)'
            )

            def _repl(match: re.Match[str], ns: str = new_slug) -> str:
                prefix = match.group(1)
                matched = match.group(2)
                had_ext = matched.endswith(".md")
                return f'{prefix}{f"{ns}.md" if had_ext else ns}'

            updated = pattern.sub(_repl, updated)
        return updated

    # 2. Process all wiki entity files (both moved and unmoved)
    entity_dirs = get_entity_dirs(wiki_dir)
    all_files: list[str] = []
    for section in entity_dirs:
        all_files.extend(get_all_markdown_files(os.path.join(wiki_dir, section["dir"])))

    for file_path in all_files:
        abs_file = os.path.abspath(file_path)
        is_moved = abs_file in moved_abs_map
        target_file_path = moved_abs_map[abs_file] if is_moved else abs_file
        old_dir = os.path.dirname(abs_file)
        new_dir = os.path.dirname(target_file_path)
        old_rel = to_posix_relpath(wiki_dir, abs_file)
        new_rel = to_posix_relpath(wiki_dir, target_file_path)

        with open(abs_file, "r", encoding="utf-8") as fh:
            original_content = fh.read()
        split = _split_raw_frontmatter(original_content)
        changes: list[str] = []

        yaml_text = split["eol"].join(split["yaml_lines"]) if split else ""
        body_text = split["body"] if split else original_content

        if split:
            next_yaml = rewrite_frontmatter_targets(yaml_text)
            if next_yaml != yaml_text:
                yaml_text = next_yaml
                changes.append(
                    "updated frontmatter references to year-partitioned paths"
                )

        def _transform_link(
            clean_path: str,
            _old_dir: str = old_dir,
            _new_dir: str = new_dir,
            _is_moved: bool = is_moved,
        ) -> str | None:
            resolved_old_target = os.path.abspath(os.path.join(_old_dir, clean_path))
            if not is_inside_dir(wiki_dir, resolved_old_target):
                return None
            final_target_abs = moved_abs_map.get(
                resolved_old_target, resolved_old_target
            )
            if not _is_moved and resolved_old_target not in moved_abs_map:
                return None
            return to_posix_relpath(_new_dir, final_target_abs)

        link_result = _rewrite_markdown_links_in_body(body_text, _transform_link)
        if link_result["changed"]:
            body_text = link_result["body"]
            changes.append(
                "adjusted relative Markdown links for YYYY/ subfolder depth"
                if is_moved
                else "rewrote inbound Markdown links to year-partitioned path"
            )

        if is_moved:
            changes.insert(0, f"moved {old_rel} -> {new_rel}")

        if changes:
            final_content = (
                f'{split["bom"]}{split["open_fence"]}{yaml_text}'
                f'{split["close_fence"]}{body_text}'
                if split
                else body_text
            )
            if not dry_run:
                if is_moved:
                    os.makedirs(new_dir, exist_ok=True)
                    with open(target_file_path, "w", encoding="utf-8") as fh:
                        fh.write(final_content)
                    os.unlink(abs_file)
                else:
                    with open(abs_file, "w", encoding="utf-8") as fh:
                        fh.write(final_content)
            modified_files.append(
                {"path": new_rel if is_moved else old_rel, "changes": changes}
            )

    return {"modifiedFiles": modified_files, "manualReview": manual_review}


def _migrate_to_4_0_0_compact_dates(
    wiki_dir: str,
    *,
    dry_run: bool = False,
    from_version: str | None = None,
    to_version: str | None = None,
) -> dict[str, Any]:
    """Migration 4.0.0 (Step 1): converts YYYY-MM-DD dates everywhere to compact YYYYMMDD."""
    del from_version, to_version
    modified_files: list[dict[str, Any]] = []
    manual_review: list[str] = []
    moved_abs_map: dict[str, str] = {}
    moved_slug_map: dict[str, str] = {}
    raw_renames: list[tuple[str, str]] = []

    entity_dirs = get_entity_dirs(wiki_dir)
    all_entity_files: list[str] = []
    for section in entity_dirs:
        dir_name = section["dir"]
        dir_path = os.path.join(wiki_dir, dir_name)
        md_files = get_all_markdown_files(dir_path)
        all_entity_files.extend(md_files)

        # 1a. Discover entity files whose filenames contain legacy YYYY-MM-DD dates
        for file_path in md_files:
            old_abs = os.path.abspath(file_path)
            parent = os.path.dirname(old_abs)
            basename = os.path.basename(old_abs)
            stem, ext = os.path.splitext(basename)
            new_stem = _compact_legacy_dates_in_name(stem)
            if new_stem != stem:
                new_abs = os.path.abspath(os.path.join(parent, f"{new_stem}{ext}"))
                old_rel = to_posix_relpath(wiki_dir, old_abs)
                new_rel = to_posix_relpath(wiki_dir, new_abs)
                if os.path.exists(new_abs) and new_abs != old_abs:
                    manual_review.append(
                        f"[{old_rel}] Cannot rename to [{new_rel}] because target "
                        "already exists — resolve manually."
                    )
                    continue
                moved_abs_map[old_abs] = new_abs
                moved_slug_map[re.sub(r"\.md\Z", "", old_rel)] = re.sub(
                    r"\.md\Z", "", new_rel
                )

        # 1b. Discover .raw/ sidecars (flat or YYYY/ partitioned) containing YYYY-MM-DD
        raw_dir = os.path.join(dir_path, ".raw")
        if os.path.isdir(raw_dir):
            for walk_root, _, filenames in os.walk(raw_dir):
                for fname in sorted(filenames):
                    if fname.startswith("."):
                        continue
                    new_fname = _compact_legacy_dates_in_name(fname)
                    if new_fname != fname:
                        old_raw = os.path.abspath(os.path.join(walk_root, fname))
                        new_raw = os.path.abspath(os.path.join(walk_root, new_fname))
                        old_rel = to_posix_relpath(wiki_dir, old_raw)
                        new_rel = to_posix_relpath(wiki_dir, new_raw)
                        if os.path.exists(new_raw) and new_raw != old_raw:
                            manual_review.append(
                                f"[{old_rel}] Cannot rename raw sidecar to [{new_rel}] "
                                "because target already exists — resolve manually."
                            )
                            continue
                        moved_abs_map[old_raw] = new_raw
                        raw_renames.append((old_raw, new_raw))

    def rewrite_frontmatter_targets(yaml_text: str) -> str:
        updated = yaml_text
        for old_slug, new_slug in moved_slug_map.items():
            pattern = re.compile(
                rf'(["\'\s]|^)({re.escape(old_slug)}(?:\.md)?)(?=["\'\s,#]|\Z)'
            )

            def _repl(match: re.Match[str], ns: str = new_slug) -> str:
                prefix = match.group(1)
                matched = match.group(2)
                had_ext = matched.endswith(".md")
                return f'{prefix}{f"{ns}.md" if had_ext else ns}'

            updated = pattern.sub(_repl, updated)
        return updated

    # 2. Rename .raw/ sidecars first
    for old_raw, new_raw in raw_renames:
        old_rel = to_posix_relpath(wiki_dir, old_raw)
        new_rel = to_posix_relpath(wiki_dir, new_raw)
        if not dry_run:
            os.makedirs(os.path.dirname(new_raw), exist_ok=True)
            os.replace(old_raw, new_raw)
        modified_files.append(
            {"path": new_rel, "changes": [f"renamed raw sidecar {old_rel} -> {new_rel}"]}
        )

    # 3. Rewrite all entity files (dates, IDs, frontmatter targets, body links)
    for file_path in all_entity_files:
        abs_file = os.path.abspath(file_path)
        is_moved = abs_file in moved_abs_map
        target_abs = moved_abs_map[abs_file] if is_moved else abs_file
        old_dir = os.path.dirname(abs_file)
        new_dir = os.path.dirname(target_abs)
        old_rel = to_posix_relpath(wiki_dir, abs_file)
        new_rel = to_posix_relpath(wiki_dir, target_abs)

        with open(abs_file, "r", encoding="utf-8") as fh:
            original_content = fh.read()
        split = _split_raw_frontmatter(original_content)
        parsed = parse_frontmatter(original_content)
        changes: list[str] = []

        if split and parsed:
            yaml_lines = list(split["yaml_lines"])
            fm = parsed["frontmatter"]
            eol = split["eol"]

            if is_moved:
                new_stem = os.path.splitext(os.path.basename(target_abs))[0]
                if yaml_value_to_str(fm.get("id")).strip() != new_stem:
                    _replace_or_insert_yaml_field(yaml_lines, "id", f"id: {new_stem}")
                    changes.append(f"updated id to {new_stem}")

            for date_field in _MIGRATION_DATE_FIELDS:
                raw_val = fm.get(date_field)
                if raw_val is None:
                    continue
                val_str = yaml_value_to_str(raw_val).strip()
                if is_valid_legacy_iso_date(val_str):
                    compact = val_str.replace("-", "")
                    _replace_or_insert_yaml_field(
                        yaml_lines, date_field, f'{date_field}: "{compact}"'
                    )
                    changes.append(f'converted {date_field} "{val_str}" -> "{compact}"')

            yaml_text = eol.join(yaml_lines)
            if moved_slug_map:
                next_yaml = rewrite_frontmatter_targets(yaml_text)
                if next_yaml != yaml_text:
                    yaml_text = next_yaml
                    changes.append("updated frontmatter references to YYYYMMDD slugs")
            body_text = split["body"]
        else:
            yaml_text = ""
            body_text = original_content

        if moved_abs_map:
            def _transform_link(
                clean_path: str,
                _old_dir: str = old_dir,
                _new_dir: str = new_dir,
                _is_moved: bool = is_moved,
            ) -> str | None:
                resolved_old = os.path.abspath(os.path.join(_old_dir, clean_path))
                if not is_inside_dir(wiki_dir, resolved_old):
                    return None
                final_abs = moved_abs_map.get(resolved_old, resolved_old)
                if not _is_moved and resolved_old not in moved_abs_map:
                    return None
                return to_posix_relpath(_new_dir, final_abs)

            link_result = _rewrite_markdown_links_in_body(body_text, _transform_link)
            if link_result["changed"]:
                body_text = link_result["body"]
                changes.append("rewrote Markdown links to YYYYMMDD filenames")

        next_body, body_dates_changed = _compact_legacy_dates_in_markdown_body(body_text)
        if body_dates_changed:
            body_text = next_body
            changes.append("converted body/Timeline dates to YYYYMMDD")

        if is_moved:
            changes.insert(0, f"renamed {old_rel} -> {new_rel}")

        if changes:
            final_content = (
                f'{split["bom"]}{split["open_fence"]}{yaml_text}'
                f'{split["close_fence"]}{body_text}'
                if split and parsed
                else body_text
            )
            if not dry_run:
                if is_moved:
                    os.makedirs(new_dir, exist_ok=True)
                    with open(target_abs, "w", encoding="utf-8") as fh:
                        fh.write(final_content)
                    os.unlink(abs_file)
                else:
                    with open(abs_file, "w", encoding="utf-8") as fh:
                        fh.write(final_content)
            modified_files.append(
                {"path": new_rel if is_moved else old_rel, "changes": changes}
            )

    # 4. Update log.md dates
    log_path = os.path.join(wiki_dir, "log.md")
    if os.path.isfile(log_path):
        with open(log_path, "r", encoding="utf-8") as fh:
            log_content = fh.read()
        next_log, log_changed = _compact_legacy_dates_in_markdown_body(log_content)
        if log_changed:
            if not dry_run:
                with open(log_path, "w", encoding="utf-8") as fh:
                    fh.write(next_log)
            modified_files.append(
                {"path": "log.md", "changes": ["converted log.md entry dates to YYYYMMDD"]}
            )

    return {"modifiedFiles": modified_files, "manualReview": manual_review}


def _extract_inline_transcript_fenced_block(
    body: str,
) -> tuple[str, str] | None:
    """Finds a non-placeholder fenced code block under `## Full Transcript / Raw Notes`.

    Returns `(transcript_text, updated_body_placeholder_marker)` or None.
    """
    m = _TRANSCRIPT_HEADING_RE.search(body)
    if not m:
        return None
    section_start = m.end()
    next_h2 = _NEXT_H2_RE.search(body, section_start)
    section_end = next_h2.start() if next_h2 else len(body)
    section = body[section_start:section_end]

    lines = section.splitlines(keepends=True)
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_open_idx = -1
    fence_close_idx = -1
    inner_lines: list[str] = []

    for idx, line in enumerate(lines):
        stripped_nl = line.rstrip("\r\n")
        if not in_fence:
            fm = _FENCE_OPEN_RE.match(stripped_nl)
            if fm:
                in_fence = True
                fence_char = fm.group(1)[0]
                fence_len = len(fm.group(1))
                fence_open_idx = idx
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(stripped_nl):
                fence_close_idx = idx
                break
            inner_lines.append(line)

    if fence_open_idx == -1 or fence_close_idx == -1:
        return None

    transcript_text = "".join(inner_lines)
    stripped_transcript = transcript_text.strip()
    if not stripped_transcript or stripped_transcript.startswith("[Paste transcript"):
        return None

    return transcript_text, f"{section_start}:{section_end}:{fence_open_idx}:{fence_close_idx}"


def _migrate_to_4_0_0_meetings_raw_year_partition(
    wiki_dir: str,
    *,
    dry_run: bool = False,
    from_version: str | None = None,
    to_version: str | None = None,
) -> dict[str, Any]:
    """Migration 4.0.0 (Step 2): year-partitions chronological .raw/ sidecars and extracts inline transcripts."""
    del from_version, to_version
    modified_files: list[dict[str, Any]] = []
    manual_review: list[str] = []
    moved_raw_map: dict[str, str] = {}

    # 1. Partition any flat .raw/ sidecars in meetings/ and events/ into .raw/YYYY/
    for dir_name in sorted(YEAR_PARTITIONED_DIRS):
        dir_path = os.path.join(wiki_dir, dir_name)
        raw_dir = os.path.join(dir_path, ".raw")
        if not os.path.isdir(raw_dir):
            continue

        # Map entity slug -> year folder
        slug_to_year: dict[str, str] = {}
        for md_file in get_all_markdown_files(dir_path):
            rel_in_domain = to_posix_relpath(dir_path, md_file)
            ym = re.match(r"^(\d{4})/([^/]+)\.md\Z", rel_in_domain)
            if ym:
                slug_to_year[ym.group(2)] = ym.group(1)

        with os.scandir(raw_dir) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if not entry.is_file(follow_symlinks=False) or entry.name.startswith("."):
                    continue
                old_abs = os.path.abspath(entry.path)
                inferred_year: str | None = None
                for slug, yr in slug_to_year.items():
                    if (
                        entry.name == slug
                        or entry.name.startswith(f"{slug}-")
                        or entry.name.startswith(f"{slug}.")
                    ):
                        inferred_year = yr
                        break
                if not inferred_year:
                    yr_match = re.match(r"^(\d{4})", entry.name)
                    if yr_match:
                        inferred_year = yr_match.group(1)
                if not inferred_year:
                    manual_review.append(
                        f"[{dir_name}/.raw/{entry.name}] Could not infer YYYY/ folder "
                        "for flat raw sidecar — move manually."
                    )
                    continue

                new_abs = os.path.abspath(os.path.join(raw_dir, inferred_year, entry.name))
                old_rel = to_posix_relpath(wiki_dir, old_abs)
                new_rel = to_posix_relpath(wiki_dir, new_abs)
                if os.path.exists(new_abs):
                    manual_review.append(
                        f"[{old_rel}] Cannot move raw sidecar to [{new_rel}] because target "
                        "already exists — resolve manually."
                    )
                    continue

                if not dry_run:
                    os.makedirs(os.path.dirname(new_abs), exist_ok=True)
                    os.replace(old_abs, new_abs)
                moved_raw_map[old_abs] = new_abs
                modified_files.append(
                    {"path": new_rel, "changes": [f"moved flat sidecar {old_rel} -> {new_rel}"]}
                )

    # Rewrite links pointing to any moved flat .raw/ sidecars across the wiki
    if moved_raw_map:
        for section in get_entity_dirs(wiki_dir):
            for file_path in get_all_markdown_files(os.path.join(wiki_dir, section["dir"])):
                abs_file = os.path.abspath(file_path)
                rel_path = to_posix_relpath(wiki_dir, abs_file)
                file_dir = os.path.dirname(abs_file)
                with open(abs_file, "r", encoding="utf-8") as fh:
                    original_content = fh.read()
                split = _split_raw_frontmatter(original_content)
                body_text = split["body"] if split else original_content

                def _transform_raw_link(
                    clean_path: str, _file_dir: str = file_dir
                ) -> str | None:
                    resolved = os.path.abspath(os.path.join(_file_dir, clean_path))
                    if resolved not in moved_raw_map:
                        return None
                    return to_posix_relpath(_file_dir, moved_raw_map[resolved])

                res = _rewrite_markdown_links_in_body(body_text, _transform_raw_link)
                if res["changed"]:
                    final_content = (
                        f'{split["bom"]}{split["open_fence"]}'
                        f'{split["eol"].join(split["yaml_lines"])}'
                        f'{split["close_fence"]}{res["body"]}'
                        if split
                        else res["body"]
                    )
                    if not dry_run:
                        with open(abs_file, "w", encoding="utf-8") as fh:
                            fh.write(final_content)
                    modified_files.append(
                        {
                            "path": rel_path,
                            "changes": ["updated Markdown links to year-partitioned .raw/YYYY/ sidecar"],
                        }
                    )

    # 2. Extract inline fenced transcripts from meetings/YYYY/*.md into meetings/.raw/YYYY/<id>.txt
    meetings_dir = os.path.join(wiki_dir, "meetings")
    if os.path.isdir(meetings_dir):
        for file_path in get_all_markdown_files(meetings_dir):
            rel_in_meetings = to_posix_relpath(meetings_dir, file_path)
            ym = re.match(r"^(\d{4})/([^/]+)\.md\Z", rel_in_meetings)
            if not ym:
                continue
            year_folder, meeting_id = ym.group(1), ym.group(2)
            rel_path = to_posix_relpath(wiki_dir, file_path)

            with open(file_path, "r", encoding="utf-8") as fh:
                original_content = fh.read()
            split = _split_raw_frontmatter(original_content)
            body_text = split["body"] if split else original_content
            eol = split["eol"] if split else "\n"

            extracted = _extract_inline_transcript_fenced_block(body_text)
            if not extracted:
                continue

            transcript_text, span_meta = extracted
            s_start, s_end, f_open, f_close = (int(x) for x in span_meta.split(":"))
            sidecar_abs = os.path.abspath(
                os.path.join(meetings_dir, ".raw", year_folder, f"{meeting_id}.txt")
            )
            sidecar_rel = to_posix_relpath(wiki_dir, sidecar_abs)

            if os.path.exists(sidecar_abs):
                manual_review.append(
                    f"[{rel_path}] Inline transcript found, but [{sidecar_rel}] "
                    "already exists — reconcile manually."
                )
                continue

            section = body_text[s_start:s_end]
            lines = section.splitlines(keepends=True)
            rel_link = f"../.raw/{year_folder}/{meeting_id}.txt"
            replacement_line = f"- [Full Transcript]({rel_link}){eol}"
            new_lines = lines[:f_open] + [replacement_line] + lines[f_close + 1 :]
            new_body = body_text[:s_start] + "".join(new_lines) + body_text[s_end:]

            final_content = (
                f'{split["bom"]}{split["open_fence"]}'
                f'{eol.join(split["yaml_lines"])}'
                f'{split["close_fence"]}{new_body}'
                if split
                else new_body
            )
            if not dry_run:
                os.makedirs(os.path.dirname(sidecar_abs), exist_ok=True)
                with open(sidecar_abs, "w", encoding="utf-8") as fh:
                    fh.write(transcript_text)
                with open(file_path, "w", encoding="utf-8") as fh:
                    fh.write(final_content)

            modified_files.append(
                {
                    "path": rel_path,
                    "changes": [
                        f"extracted inline transcript to {sidecar_rel} and linked sidecar"
                    ],
                }
            )

    return {"modifiedFiles": modified_files, "manualReview": manual_review}


MIGRATIONS: list[dict[str, Any]] = [
    {
        "id": "2.0.0-schema-hardening",
        "targetVersion": "2.0.0",
        "description": (
            "Enforce 8 Universal Base fields, map legacy status values to binding 6-value enum, "
            "remove duplicated emails/phones from aliases, deduplicate domain relations, "
            "and ensure ## Timeline below ---."
        ),
        "run": _migrate_to_2_0_0_schema_hardening,
    },
    {
        "id": "2.0.0-year-partition-meetings-events",
        "targetVersion": "2.0.0",
        "description": (
            "Partition flat meetings/ and events/ files into YYYY/ subfolders and rewrite "
            "outbound/inbound relative links and frontmatter references."
        ),
        "run": _migrate_to_2_0_0_year_partition,
    },
    {
        "id": "4.0.0-compact-dates-yyyymmdd",
        "targetVersion": "4.0.0",
        "description": (
            "Convert all dates (frontmatter fields, Timeline entries, epistemic citations, "
            "log.md, entity filenames/slugs, and .raw/ sidecars) from YYYY-MM-DD to YYYYMMDD."
        ),
        "run": _migrate_to_4_0_0_compact_dates,
    },
    {
        "id": "4.0.0-meetings-raw-year-partition",
        "targetVersion": "4.0.0",
        "description": (
            "Partition chronological .raw/ sidecars into .raw/YYYY/ and extract inline "
            "meeting transcripts into meetings/.raw/YYYY/<meeting-id>.txt sidecars."
        ),
        "run": _migrate_to_4_0_0_meetings_raw_year_partition,
    },
]


def _read_version_metadata(wiki_dir: str) -> dict[str, Any] | None:
    version_path = os.path.join(wiki_dir, ".version")
    if not os.path.exists(version_path):
        return None
    try:
        with open(version_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _resolve_default_target_version(wiki_dir: str) -> str:
    try:
        workspace_root = get_workspace_root(wiki_dir)
        version_json_path = os.path.join(workspace_root, "version.json")
        if os.path.exists(version_json_path):
            with open(version_json_path, "r", encoding="utf-8") as fh:
                parsed = json.load(fh)
            if isinstance(parsed, dict) and parsed.get("version"):
                return str(parsed["version"])
    except Exception:
        pass
    return MIGRATIONS[-1]["targetVersion"] if MIGRATIONS else "0.0.0"


def select_migrations(
    *,
    from_version: str = "0.0.0",
    to_version: str | None = None,
    applied_migrations: list[str] | None = None,
    run_all: bool = False,
) -> list[dict[str, Any]]:
    """Selects migrations applicable for transitioning from from_version to to_version."""
    applied_set = set(applied_migrations) if isinstance(applied_migrations, list) else set()
    selected: list[dict[str, Any]] = []
    for m in MIGRATIONS:
        if run_all:
            selected.append(m)
            continue
        if m["id"] in applied_set:
            continue
        above_from = compare_semver(m["targetVersion"], from_version) > 0
        within_to = not to_version or compare_semver(m["targetVersion"], to_version) <= 0
        if above_from and within_to:
            selected.append(m)
    return selected


def run_migrations(
    wiki_dir: str,
    *,
    from_version: str | None = None,
    to_version: str | None = None,
    dry_run: bool = False,
    run_all: bool = False,
    silent: bool = False,
) -> dict[str, Any]:
    """Executes pending versioned migrations against wiki_dir."""

    def log(*args: Any) -> None:
        if not silent:
            print(*args)

    meta = _read_version_metadata(wiki_dir)
    installed = get_installed_version(wiki_dir)
    effective_from = (
        from_version
        or (meta.get("schema_version") if meta else None)
        or (meta.get("version") if meta else None)
        or "0.0.0"
    )
    effective_to = to_version or _resolve_default_target_version(wiki_dir)
    previously_applied = (
        list(meta["applied_migrations"])
        if meta and isinstance(meta.get("applied_migrations"), list)
        else []
    )

    pending = select_migrations(
        from_version=effective_from,
        to_version=effective_to,
        applied_migrations=previously_applied,
        run_all=run_all,
    )

    mode_label = "DRY RUN" if dry_run else "APPLY"
    log(f"🔄 Rainbow LLM Wiki Migration Runner ({mode_label}) — {wiki_dir}")
    log(
        f"   From: v{effective_from} -> To: v{effective_to} | "
        f"Pending migrations: {len(pending)}\n"
    )

    executed: list[dict[str, Any]] = []
    all_manual_review: list[str] = []
    total_files_modified = 0

    for migration in pending:
        log(
            f'▶ Running [{migration["id"]}] (target v{migration["targetVersion"]}): '
            f'{migration["description"]}'
        )
        outcome = migration["run"](
            wiki_dir,
            dry_run=dry_run,
            from_version=effective_from,
            to_version=effective_to,
        )
        total_files_modified += len(outcome["modifiedFiles"])
        all_manual_review.extend(outcome["manualReview"])

        for file_entry in outcome["modifiedFiles"]:
            verb = "[would update]" if dry_run else "[updated]"
            log(f'   - {verb} {file_entry["path"]}: {"; ".join(file_entry["changes"])}')
        if not outcome["modifiedFiles"]:
            log("   - No entity files required modification.")

        executed.append(
            {
                "id": migration["id"],
                "targetVersion": migration["targetVersion"],
                "modifiedCount": len(outcome["modifiedFiles"]),
                "modifiedFiles": outcome["modifiedFiles"],
                "manualReview": outcome["manualReview"],
            }
        )

    # Persist migration state into .version and append log.md when applying
    if not dry_run and pending:
        if meta is not None:
            merged_applied = list(
                dict.fromkeys(previously_applied + [m["id"] for m in pending])
            )
            updated_meta = {
                **meta,
                "schema_version": effective_to,
                "applied_migrations": merged_applied,
            }
            with open(os.path.join(wiki_dir, ".version"), "w", encoding="utf-8") as fh:
                fh.write(json.dumps(updated_meta, indent=2, ensure_ascii=False) + "\n")

        if total_files_modified > 0:
            log_path = os.path.join(wiki_dir, "log.md")
            if not os.path.exists(log_path):
                with open(log_path, "w", encoding="utf-8") as fh:
                    fh.write("# Knowledge Base Event Log\n\n")
            ids = ", ".join(m["id"] for m in pending)
            log_entry = (
                f"- **{_today_iso()}** | `MIGRATE` | `.` — "
                f"Applied migration(s) [{ids}]: updated {total_files_modified} file(s).\n"
            )
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(log_entry)

    if all_manual_review:
        log(f"\n⚠️  Items requiring manual review ({len(all_manual_review)}):")
        for item in all_manual_review:
            log(f"   - {item}")

    action_label = "dry-run" if dry_run else "run"
    verb_phrase = "would be updated" if dry_run else "updated"
    log(
        f"\n✅ Migration {action_label} complete ({len(executed)} migration(s), "
        f"{total_files_modified} file(s) {verb_phrase})."
    )

    return {
        "wikiDir": wiki_dir,
        "dryRun": dry_run,
        "fromVersion": effective_from,
        "toVersion": effective_to,
        "installedVersion": installed["version"],
        "executed": executed,
        "totalFilesModified": total_files_modified,
        "manualReview": all_manual_review,
    }


def _parse_cli_args(argv: list[str]) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "dryRun": False,
        "runAll": False,
        "list": False,
        "json": False,
        "help": False,
    }
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--dry-run":
            opts["dryRun"] = True
        elif arg == "--all":
            opts["runAll"] = True
        elif arg == "--list":
            opts["list"] = True
        elif arg == "--json":
            opts["json"] = True
        elif arg in ("--help", "-h"):
            opts["help"] = True
        elif arg == "--from" and i + 1 < len(argv):
            i += 1
            opts["fromVersion"] = argv[i]
        elif arg == "--to" and i + 1 < len(argv):
            i += 1
            opts["toVersion"] = argv[i]
        i += 1
    return opts


def _print_usage() -> None:
    print(
        """🔄 Rainbow LLM Wiki Versioned Migration Runner

Usage:
  python3 ${RAINBOW_WIKI_PATH}/.scripts/migrate.py [options]

Options:
  --from <ver>   Source schema version (default: .version schema_version/version or 0.0.0)
  --to <ver>     Target schema version (default: workspace version.json or latest migration)
  --dry-run      Preview all changes without modifying any files
  --all          Run all registered migrations idempotently regardless of .version
  --list         List all registered migrations and their applied status
  --json         Output machine-readable JSON
  -h, --help     Show this help message"""
    )


def main(argv: list[str] | None = None) -> int:
    try:
        opts = _parse_cli_args(sys.argv[1:] if argv is None else argv)
        if opts["help"]:
            _print_usage()
            return 0

        wiki_dir = get_wiki_dir()

        if opts["list"]:
            meta = _read_version_metadata(wiki_dir)
            applied_set = set(
                meta["applied_migrations"]
                if meta and isinstance(meta.get("applied_migrations"), list)
                else []
            )
            rows = [
                {
                    "id": m["id"],
                    "targetVersion": m["targetVersion"],
                    "applied": m["id"] in applied_set,
                    "description": m["description"],
                }
                for m in MIGRATIONS
            ]
            if opts["json"]:
                print(
                    json.dumps(
                        {"wikiDir": wiki_dir, "migrations": rows},
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            else:
                print(f"📋 Registered Migrations ({len(rows)}):")
                for r in rows:
                    state = "applied" if r["applied"] else "pending"
                    print(
                        f'  - [{state}] {r["id"]} (v{r["targetVersion"]}) — {r["description"]}'
                    )
            return 0

        report = run_migrations(
            wiki_dir,
            from_version=opts.get("fromVersion"),
            to_version=opts.get("toVersion"),
            dry_run=opts["dryRun"],
            run_all=opts["runAll"],
            silent=opts["json"],
        )

        if opts["json"]:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

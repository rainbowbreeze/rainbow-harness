#!/usr/bin/env python3
"""Shared zero-dependency utilities for Rainbow LLM Wiki scripts.

Provides MECE & custom domain discovery, markdown scanning, indentation-aware
YAML frontmatter parsing, code-aware link extraction, relation target resolution,
lookup key normalization, Mermaid ID generation, and unified knowledge graph
construction with mtime-verified caching.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from typing import Any
from urllib.parse import unquote

sys.dont_write_bytecode = True

MECE_DIRS: tuple[dict[str, str], ...] = (
    {"dir": "people", "title": "People (`people/`)"},
    {"dir": "companies", "title": "Companies (`companies/`)"},
    {"dir": "schools", "title": "Schools (`schools/`)"},
    {"dir": "projects", "title": "Projects (`projects/`)"},
    {"dir": "concepts", "title": "Concepts (`concepts/`)"},
    {"dir": "ideas", "title": "Ideas (`ideas/`)"},
    {"dir": "meetings", "title": "Meetings (`meetings/`)"},
    {"dir": "events", "title": "Events (`events/`)"},
    {"dir": "deals", "title": "Deals (`deals/`)"},
    {"dir": "writing", "title": "Writing (`writing/`)"},
    {"dir": "sources", "title": "Sources (`sources/`)"},
    {"dir": "inbox", "title": "Inbox (`inbox/`)"},
    {"dir": "archive", "title": "Archive (`archive/`)"},
)

CANONICAL_DIR_TYPES: dict[str, str] = {
    "people": "person",
    "companies": "company",
    "schools": "school",
    "projects": "project",
    "concepts": "concept",
    "ideas": "idea",
    "meetings": "meeting",
    "events": "event",
    "deals": "deal",
    "writing": "writing",
    "sources": "source",
}

YEAR_PARTITIONED_DIRS: frozenset[str] = frozenset({"meetings", "events"})

DOMAIN_RELATION_FIELDS: tuple[dict[str, Any], ...] = (
    {"field": "owner", "relType": "owner"},
    {"field": "principal", "relType": "principal"},
    {"field": "digital_animator", "relType": "digital-animator"},
    {"field": "contacts", "relType": "contact"},
    {"field": "participants", "relType": "participant"},
    {"field": "company", "relType": "company", "requireSlashPath": True},
    {"field": "lead_investor", "relType": "lead-investor"},
)

UNIVERSAL_BASE_FIELDS: tuple[str, ...] = (
    "type",
    "id",
    "title",
    "aliases",
    "status",
    "tags",
    "relations",
    "updated_at",
)

VALID_STATUSES: frozenset[str] = frozenset(
    {
        "active",
        "draft",
        "in-progress",
        "on-hold",
        "closed",
        "archived",
    }
)

IGNORED_DIRS: frozenset[str] = frozenset(
    {".raw", ".scripts", ".custom", ".git", "node_modules", "__pycache__", ".venv"}
)

ALLOWED_ROOT_MD_FILES: frozenset[str] = frozenset(
    {
        "RESOLVER.md",
        "schema.md",
        "index.md",
        "log.md",
        "graph.md",
        "README.md",
    }
)

_FRONTMATTER_RE = re.compile(
    r"^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|\Z)"
)
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_BLANK_LINE_RE = re.compile(r"^[ \t]*\Z")
_INDENTED4_RE = re.compile(r"^(?: {4}|\t)")
_INDENTED_LIST_RE = re.compile(r"^(?: {4}|\t)(?:[-*+]|\d+\.)\s")
_DOUBLE_QUOTE_ESCAPE_RE = re.compile(r'\\(["\\/ntr])')
_REF_DEF_RE = re.compile(
    r'^[ ]{0,3}\[([^\]]+)\]:[ \t]*(?:<([^>]+)>|(\S+))(?:[ \t]+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?[ \t]*\Z'
)
_EXTERNAL_URL_RE = re.compile(
    r"^(https?:|mailto:|tel:|data:|javascript:|file:)", re.IGNORECASE
)
_DIVIDER_LINE_RE = re.compile(r"^[ \t]*---[ \t]*$", re.MULTILINE)
_TIMELINE_HEADING_RE = re.compile(r"^##\s+Timeline[ \t]*$", re.MULTILINE)
_OPEN_THREADS_HEADING_RE = re.compile(r"^##\s+Open Threads[ \t]*$", re.MULTILINE)
_NEXT_H2_RE = re.compile(r"^##\s+", re.MULTILINE)
_COMPACT_DATE_RE = re.compile(r"(\d{4})(\d{2})(\d{2})")
_LEGACY_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_KEBAB_CASE_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PHONE_LIKE_RE = re.compile(r"[+\d(][\d\s().-]{6,}")
_KV_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|\s*)\Z")
_BLOCK_SCALAR_RE = re.compile(r"^([|>])([-+])?\Z")
_DASH_PREFIX_RE = re.compile(r"^(-\s*)(.*)\Z")


def to_posix_relpath(base_dir: str, target_path: str) -> str:
    """Computes a POSIX-normalized relative path from base_dir to target_path."""
    return os.path.relpath(target_path, base_dir).replace(os.sep, "/")


def yaml_value_to_str(val: Any) -> str:
    """Converts a parsed frontmatter scalar to string matching JS String() semantics."""
    if isinstance(val, bool):
        return "true" if val else "false"
    if val is None:
        return ""
    return str(val)


def load_custom_domains_config(wiki_dir: str) -> list[dict[str, str]]:
    """Reads optional user-owned custom domain metadata from ${wikiDir}/.custom/domains.json."""
    config_path = os.path.join(wiki_dir, ".custom", "domains.json")
    if not os.path.exists(config_path):
        return []

    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            parsed = json.load(fh)
        if isinstance(parsed, list):
            raw_list = parsed
        elif isinstance(parsed, dict) and isinstance(parsed.get("domains"), list):
            raw_list = parsed["domains"]
        else:
            raw_list = []

        out: list[dict[str, str]] = []
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            raw_dir = entry.get("dir")
            if not isinstance(raw_dir, str) or raw_dir.strip() == "":
                continue
            dir_name = raw_dir.strip()
            label = dir_name[0].upper() + dir_name[1:]
            raw_title = entry.get("title")
            title = (
                raw_title.strip()
                if isinstance(raw_title, str) and raw_title.strip() != ""
                else f"{label} (`{dir_name}/`)"
            )
            out.append({"dir": dir_name, "title": title})
        return out
    except (OSError, ValueError, TypeError):
        return []


def get_entity_dirs(
    wiki_dir: str, *, include_archive: bool = True
) -> list[dict[str, str]]:
    """Returns canonical MECE directories plus any custom non-hidden domain directories."""
    known = {d["dir"] for d in MECE_DIRS}
    result = [dict(d) for d in MECE_DIRS if include_archive or d["dir"] != "archive"]

    if not os.path.exists(wiki_dir):
        return result

    discovered_dirs: set[str] = set()
    try:
        with os.scandir(wiki_dir) as entries:
            for entry in entries:
                if (
                    entry.is_dir(follow_symlinks=False)
                    and not entry.name.startswith(".")
                    and entry.name not in IGNORED_DIRS
                    and entry.name not in known
                ):
                    discovered_dirs.add(entry.name)
    except OSError:
        return result

    custom_config = load_custom_domains_config(wiki_dir)
    configured_extras: list[dict[str, str]] = []
    configured_set: set[str] = set()

    for cfg in custom_config:
        dir_name = cfg["dir"]
        if (
            dir_name not in known
            and dir_name in discovered_dirs
            and dir_name not in configured_set
        ):
            configured_extras.append(cfg)
            configured_set.add(dir_name)

    remaining_extras: list[dict[str, str]] = []
    for dir_name in sorted(d for d in discovered_dirs if d not in configured_set):
        label = dir_name[0].upper() + dir_name[1:]
        remaining_extras.append({"dir": dir_name, "title": f"{label} (`{dir_name}/`)"})

    return result + configured_extras + remaining_extras


def get_all_markdown_files(
    directory: str, *, include_readme: bool = False
) -> list[str]:
    """Recursively collects markdown files inside directory, skipping hidden/ignored dirs."""
    files: list[str] = []
    if not os.path.exists(directory):
        return files

    with os.scandir(directory) as entries:
        for entry in entries:
            full_path = os.path.join(directory, entry.name)
            if entry.is_dir(follow_symlinks=False):
                if not entry.name.startswith(".") and entry.name not in IGNORED_DIRS:
                    files.extend(
                        get_all_markdown_files(full_path, include_readme=include_readme)
                    )
            elif entry.is_file(follow_symlinks=False) and entry.name.endswith(".md"):
                if include_readme or entry.name != "README.md":
                    files.append(full_path)

    files.sort()
    return files


def is_inside_dir(parent_dir: str, target_path: str) -> bool:
    """Returns True iff target_path resolves strictly inside parent_dir (prevents traversal)."""
    norm_parent = os.path.abspath(parent_dir)
    norm_target = os.path.abspath(target_path)
    try:
        rel = os.path.relpath(norm_target, norm_parent)
    except ValueError:
        return False
    return (
        rel not in ("", ".")
        and rel != ".."
        and not rel.startswith(".." + os.sep)
        and not os.path.isabs(rel)
    )


def strip_inline_yaml_comment(raw: str) -> str:
    """Strips YAML inline comments (`# ...`) outside quotes when preceded by whitespace or at col 0."""
    in_single = False
    in_double = False
    i = 0
    length = len(raw)

    while i < length:
        ch = raw[i]
        if ch == "\\" and in_double:
            i += 2
            continue
        if ch == "'" and not in_double:
            if in_single and i + 1 < length and raw[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or raw[i - 1].isspace():
                return raw[:i].strip()
        i += 1

    return raw.strip()


def _unquote_yaml_string(val: str) -> str:
    if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
        def _replace(match: re.Match[str]) -> str:
            c = match.group(1)
            if c == "n":
                return "\n"
            if c == "t":
                return "\t"
            if c == "r":
                return "\r"
            return c

        return _DOUBLE_QUOTE_ESCAPE_RE.sub(_replace, val[1:-1])
    if len(val) >= 2 and val.startswith("'") and val.endswith("'"):
        return val[1:-1].replace("''", "'")
    return val


def _split_flow_top_level(inner: str) -> list[str]:
    """Splits a flow collection body on top-level commas (respecting quotes and nested []/{})."""
    parts: list[str] = []
    current: list[str] = []
    in_single = False
    in_double = False
    bracket_depth = 0
    brace_depth = 0
    i = 0
    length = len(inner)

    while i < length:
        ch = inner[i]
        if ch == "\\" and in_double and i + 1 < length:
            current.append(ch)
            current.append(inner[i + 1])
            i += 2
            continue
        if ch == "'" and not in_double:
            if in_single and i + 1 < length and inner[i + 1] == "'":
                current.append("''")
                i += 2
                continue
            in_single = not in_single
            current.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            current.append(ch)
        elif not in_single and not in_double:
            if ch == "[":
                bracket_depth += 1
                current.append(ch)
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
                current.append(ch)
            elif ch == "{":
                brace_depth += 1
                current.append(ch)
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
                current.append(ch)
            elif ch == "," and bracket_depth == 0 and brace_depth == 0:
                parts.append("".join(current))
                current = []
            else:
                current.append(ch)
        else:
            current.append(ch)
        i += 1

    tail = "".join(current)
    if tail.strip() != "":
        parts.append(tail)

    return parts


def _find_top_level_colon(entry: str) -> int:
    """Finds the first top-level colon separating key and value inside a flow object entry."""
    in_single = False
    in_double = False
    bracket_depth = 0
    brace_depth = 0
    i = 0
    length = len(entry)

    while i < length:
        ch = entry[i]
        if ch == "\\" and in_double:
            i += 2
            continue
        if ch == "'" and not in_double:
            if in_single and i + 1 < length and entry[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch == ":" and bracket_depth == 0 and brace_depth == 0:
                if i + 1 >= length or entry[i + 1].isspace():
                    return i
        i += 1

    return -1


def _parse_inline_array(raw: str) -> list[Any]:
    inner = raw[1:-1].strip()
    if inner == "":
        return []
    return [
        parse_yaml_scalar(item, strip_comment=False)
        for item in _split_flow_top_level(inner)
    ]


def _parse_inline_object(raw: str) -> dict[str, Any]:
    inner = raw[1:-1].strip()
    obj: dict[str, Any] = {}
    if inner == "":
        return obj

    for part in _split_flow_top_level(inner):
        trimmed = part.strip()
        if not trimmed:
            continue
        colon_idx = _find_top_level_colon(trimmed)
        if colon_idx == -1:
            continue
        raw_key = trimmed[:colon_idx].strip()
        raw_val = trimmed[colon_idx + 1 :].strip()
        key = _unquote_yaml_string(raw_key)
        obj[key] = (
            None
            if raw_val == ""
            else parse_yaml_scalar(raw_val, strip_comment=False)
        )
    return obj


def _has_unclosed_flow_delimiter(text: str) -> bool:
    """Checks whether a flow value starting with '[' or '{' has unclosed brackets/braces."""
    trimmed = text.strip()
    if not trimmed.startswith("[") and not trimmed.startswith("{"):
        return False
    in_single = False
    in_double = False
    bracket_depth = 0
    brace_depth = 0
    i = 0
    length = len(trimmed)

    while i < length:
        ch = trimmed[i]
        if ch == "\\" and in_double:
            i += 2
            continue
        if ch == "'" and not in_double:
            if in_single and i + 1 < length and trimmed[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth -= 1
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
        i += 1

    return bracket_depth > 0 or brace_depth > 0


def parse_yaml_scalar(raw: str, *, strip_comment: bool = True) -> Any:
    """Parses a YAML scalar or inline flow collection (`[...]` / `{...}`)."""
    cleaned = strip_inline_yaml_comment(raw) if strip_comment else raw.strip()
    if cleaned == "":
        return None
    if cleaned.startswith("[") and cleaned.endswith("]"):
        return _parse_inline_array(cleaned)
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return _parse_inline_object(cleaned)
    if (cleaned.startswith('"') and cleaned.endswith('"')) or (
        cleaned.startswith("'") and cleaned.endswith("'")
    ):
        return _unquote_yaml_string(cleaned)
    if cleaned == "true":
        return True
    if cleaned == "false":
        return False
    if cleaned in ("null", "~"):
        return None
    return cleaned


def strip_markdown_code(markdown: str) -> str:
    """Strips fenced code blocks, 4-space indented code blocks, and inline code spans."""
    lines = re.split(r"\r?\n", markdown)
    pass1: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    prev_was_blank = True
    in_indented_code = False

    for line in lines:
        if not in_fence:
            fence_match = _FENCE_OPEN_RE.match(line)
            if fence_match:
                in_fence = True
                fence_char = fence_match.group(1)[0]
                fence_len = len(fence_match.group(1))
                in_indented_code = False
                prev_was_blank = False
                pass1.append("")
                continue

            if _BLANK_LINE_RE.match(line):
                prev_was_blank = True
                pass1.append("")
                continue

            is_indented4 = bool(_INDENTED4_RE.match(line))
            is_indented_list = bool(_INDENTED_LIST_RE.match(line))

            if is_indented4 and (
                in_indented_code or (prev_was_blank and not is_indented_list)
            ):
                in_indented_code = True
                prev_was_blank = False
                pass1.append("")
                continue

            in_indented_code = False
            prev_was_blank = False
            pass1.append(line)
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(line):
                in_fence = False
                fence_char = ""
                fence_len = 0
                prev_was_blank = False
            pass1.append("")

    # Pass 2: character-by-character inline code span stripper (supports multiline spans)
    text = "\n".join(pass1)
    out: list[str] = []
    i = 0
    length = len(text)
    while i < length:
        if text[i] == "`":
            tick_len = 0
            while i + tick_len < length and text[i + tick_len] == "`":
                tick_len += 1
            j = i + tick_len
            closed_at = -1
            while j < length:
                if text[j] == "`":
                    close_len = 0
                    while j + close_len < length and text[j + close_len] == "`":
                        close_len += 1
                    if close_len == tick_len:
                        closed_at = j + close_len
                        break
                    j += close_len
                else:
                    j += 1
            if closed_at != -1:
                for k in range(i, closed_at):
                    out.append("\n" if text[k] == "\n" else " ")
                i = closed_at
            else:
                out.append(text[i : i + tick_len])
                i += tick_len
        else:
            out.append(text[i])
            i += 1

    return "".join(out)


def _consume_block_scalar(
    lines: list[str], start_idx: int, parent_indent: int, style: str, chomp: str
) -> tuple[str, int]:
    """Parses a YAML block scalar starting at start_idx for a key at parent_indent."""
    block_lines: list[str] = []
    min_indent: int | None = None
    i = start_idx

    while i < len(lines):
        raw = lines[i]
        if _BLANK_LINE_RE.match(raw):
            block_lines.append("")
            i += 1
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        if indent <= parent_indent:
            break
        min_indent = indent if min_indent is None else min(min_indent, indent)
        block_lines.append(raw)
        i += 1

    trailing_empty = 0
    while block_lines and block_lines[-1] == "":
        block_lines.pop()
        trailing_empty += 1

    effective_indent = min_indent or 0
    dedented = [
        "" if line == "" else line[effective_indent:] for line in block_lines
    ]

    if style == ">":
        paragraphs: list[str] = []
        buf: list[str] = []
        for line in dedented:
            if line == "":
                if buf:
                    paragraphs.append(" ".join(buf))
                    buf = []
                paragraphs.append("")
            else:
                buf.append(line)
        if buf:
            paragraphs.append(" ".join(buf))
        text = "\n".join(paragraphs)
    else:
        text = "\n".join(dedented)

    if chomp == "-":
        pass
    elif chomp == "+":
        text += "\n" * (1 + trailing_empty)
    elif len(text) > 0:
        text += "\n"

    return text, i


def _extract_executive_summary(body: str) -> str:
    """Extracts the executive summary blockquote appearing above the first H2 heading."""
    body_no_code = strip_markdown_code(body)
    lines = re.split(r"\r?\n", body_no_code)
    summary_lines: list[str] = []
    collecting = False
    in_alert_block = False

    for line in lines:
        if not collecting and (
            re.match(r"^##\s+", line) or re.match(r"^\s*---\s*\Z", line)
        ):
            break
        quote_match = re.match(r"^>\s?(.*)\Z", line)
        if quote_match:
            text = quote_match.group(1).strip()
            if not collecting and re.match(r"^\[![A-Z]+\]", text):
                in_alert_block = True
                continue
            if in_alert_block:
                continue
            if text == "":
                if collecting:
                    break
                continue
            collecting = True
            summary_lines.append(text)
        else:
            in_alert_block = False
            if collecting:
                break

    return " ".join(summary_lines).strip()


def parse_frontmatter(content: str) -> dict[str, Any] | None:
    """Parses YAML frontmatter supporting scalars, flow collections, block lists/maps,
    indent-0 lists under mapping keys, block scalars (`|`/`>`), UTF-8 BOM, and comments.
    """
    if not isinstance(content, str):
        return None
    normalized = content[1:] if content.startswith("\ufeff") else content

    match = _FRONTMATTER_RE.match(normalized)
    if not match:
        return None

    yaml_block = match.group(1)
    root: dict[str, Any] = {}
    lines = re.split(r"\r?\n", yaml_block)

    stack: list[dict[str, Any]] = [{"type": "map", "indent": 0, "container": root}]
    pending_key: dict[str, Any] | None = None

    i = 0
    while i < len(lines):
        raw_line = lines[i]
        if raw_line.strip() == "" or raw_line.lstrip().startswith("#"):
            i += 1
            continue

        trimmed = raw_line.lstrip(" \t")
        indent = len(raw_line) - len(trimmed)
        is_list_line = bool(re.match(r"^-(?:\s|\Z)", trimmed))

        # Resolve pending_key if the current line nests under it
        if pending_key is not None:
            if is_list_line and indent >= pending_key["indent"]:
                arr: list[Any] = []
                pending_key["container"][pending_key["key"]] = arr
                stack.append({"type": "seq", "indent": indent, "container": arr})
                pending_key = None
            elif not is_list_line and indent > pending_key["indent"]:
                obj: dict[str, Any] = {}
                pending_key["container"][pending_key["key"]] = obj
                stack.append({"type": "map", "indent": indent, "container": obj})
                pending_key = None
            else:
                pending_key = None

        # Pop stack frames deeper than current indent
        while len(stack) > 1:
            top = stack[-1]
            if indent < top["indent"]:
                stack.pop()
            elif indent == top["indent"] and top["type"] == "seq" and not is_list_line:
                stack.pop()
            elif indent == top["indent"] and top["type"] == "map" and is_list_line:
                stack.pop()
            else:
                break

        top = stack[-1]

        if is_list_line and top["type"] == "seq":
            dash_match = _DASH_PREFIX_RE.match(trimmed)
            assert dash_match is not None
            dash_prefix_len = len(dash_match.group(1))
            rest = strip_inline_yaml_comment(dash_match.group(2))

            if rest == "":
                item_obj: dict[str, Any] = {}
                top["container"].append(item_obj)
                stack.append(
                    {"type": "map", "indent": indent + 2, "container": item_obj}
                )
                i += 1
                continue

            while _has_unclosed_flow_delimiter(rest) and i + 1 < len(lines):
                i += 1
                next_part = strip_inline_yaml_comment(lines[i])
                if next_part:
                    rest += " " + next_part

            obj_kv_match = (
                _KV_RE.match(rest)
                if not rest.startswith(('"', "'", "[", "{"))
                else None
            )

            if obj_kv_match:
                k = obj_kv_match.group(1).strip()
                v_raw = strip_inline_yaml_comment(obj_kv_match.group(2) or "")
                item_obj = {}
                item_indent = indent + dash_prefix_len
                top["container"].append(item_obj)
                stack.append(
                    {"type": "map", "indent": item_indent, "container": item_obj}
                )

                block_match = _BLOCK_SCALAR_RE.match(v_raw)
                if block_match:
                    val, next_idx = _consume_block_scalar(
                        lines,
                        i + 1,
                        item_indent,
                        block_match.group(1),
                        block_match.group(2) or "",
                    )
                    item_obj[k] = val
                    i = next_idx
                    continue
                if v_raw == "":
                    item_obj[k] = None
                    pending_key = {
                        "container": item_obj,
                        "key": k,
                        "indent": item_indent,
                    }
                else:
                    while _has_unclosed_flow_delimiter(v_raw) and i + 1 < len(lines):
                        i += 1
                        next_part = strip_inline_yaml_comment(lines[i])
                        if next_part:
                            v_raw += " " + next_part
                    item_obj[k] = parse_yaml_scalar(v_raw, strip_comment=False)
            else:
                top["container"].append(parse_yaml_scalar(rest, strip_comment=False))
            i += 1
            continue

        # Mapping entry
        if top["type"] == "map":
            kv_match = _KV_RE.match(trimmed)
            if not kv_match:
                i += 1
                continue

            key = kv_match.group(1).strip()
            raw_val = strip_inline_yaml_comment(kv_match.group(2) or "")

            block_match = _BLOCK_SCALAR_RE.match(raw_val)
            if block_match:
                val, next_idx = _consume_block_scalar(
                    lines,
                    i + 1,
                    indent,
                    block_match.group(1),
                    block_match.group(2) or "",
                )
                top["container"][key] = val
                i = next_idx
                continue

            if raw_val == "":
                top["container"][key] = None
                pending_key = {
                    "container": top["container"],
                    "key": key,
                    "indent": indent,
                }
            else:
                while _has_unclosed_flow_delimiter(raw_val) and i + 1 < len(lines):
                    i += 1
                    next_part = strip_inline_yaml_comment(lines[i])
                    if next_part:
                        raw_val += " " + next_part
                top["container"][key] = parse_yaml_scalar(raw_val, strip_comment=False)

        i += 1

    body = normalized[match.end() :]
    summary = _extract_executive_summary(body)

    return {
        "frontmatter": root,
        "raw_yaml": yaml_block,
        "body": body,
        "summary": summary,
    }


def extract_markdown_links(markdown: str) -> list[dict[str, Any]]:
    """Extracts Markdown links & images outside code blocks and inline code spans."""
    cleaned = strip_markdown_code(markdown)
    links: list[dict[str, Any]] = []

    # 1. Collect reference link definitions: [label]: url "optional title"
    ref_defs: dict[str, str] = {}
    body_lines: list[str] = []
    for line in cleaned.split("\n"):
        def_match = _REF_DEF_RE.match(line)
        if def_match:
            label = re.sub(r"\s+", " ", def_match.group(1).strip()).lower()
            dest = (def_match.group(2) or def_match.group(3) or "").strip()
            if label and dest and label not in ref_defs:
                ref_defs[label] = dest
            body_lines.append("")
        else:
            body_lines.append(line)

    text = "\n".join(body_lines)

    def push_link(label_text: str, raw_target: str, is_image: bool) -> None:
        trimmed_target = raw_target.strip()
        if not trimmed_target:
            return

        if trimmed_target.startswith("<") and ">" in trimmed_target:
            target = trimmed_target[1 : trimmed_target.index(">")]
        else:
            target = trimmed_target.split()[0]

        is_external = bool(_EXTERNAL_URL_RE.match(target))
        is_anchor_only = target.startswith("#")
        clean_path = target.split("#", 1)[0].split("?", 1)[0]
        if not is_external and not is_anchor_only and clean_path:
            clean_path = unquote(clean_path)

        links.append(
            {
                "text": label_text,
                "target": target,
                "clean_path": clean_path,
                "is_image": is_image,
                "is_external": is_external,
                "is_anchor_only": is_anchor_only,
            }
        )

    # 2. Scan inline and reference links/images with balanced [] and ()
    i = 0
    length = len(text)
    while i < length:
        is_image = text[i] == "!" and i + 1 < length and text[i + 1] == "["
        if not is_image and text[i] != "[":
            i += 1
            continue
        if i > 0 and text[i - 1] == "\\":
            i += 1
            continue

        open_bracket = i + 1 if is_image else i
        depth = 0
        j = open_bracket
        while j < length:
            if text[j] == "\\":
                j += 2
                continue
            if text[j] == "[":
                depth += 1
            elif text[j] == "]":
                depth -= 1
                if depth == 0:
                    break
            j += 1

        if depth != 0 or j >= length:
            i += 1
            continue

        label_text = text[open_bracket + 1 : j]
        after_close = j + 1

        # Inline destination: (...)
        if after_close < length and text[after_close] == "(":
            p = after_close + 1
            paren_depth = 1
            in_angle = False
            in_quote = ""

            while p < length and paren_depth > 0:
                ch = text[p]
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
                dest = text[after_close + 1 : p - 1]
                push_link(label_text, dest, is_image)
                i = p
                continue

        # Reference-style link: [text][ref] or [text][]
        if after_close < length and text[after_close] == "[":
            ref_end = text.find("]", after_close + 1)
            if ref_end != -1 and "\n" not in text[after_close + 1 : ref_end]:
                ref_raw = text[after_close + 1 : ref_end].strip()
                ref_key = re.sub(r"\s+", " ", (ref_raw or label_text).strip()).lower()
                if ref_key in ref_defs:
                    push_link(label_text, ref_defs[ref_key], is_image)
                    i = ref_end + 1
                    continue

        i += 1

    return links


def split_compiled_truth_and_below(body: str) -> dict[str, Any]:
    """Splits a Markdown body at the first genuine `---` outside fenced code blocks."""
    text = body if isinstance(body, str) else ""
    lines = re.split(r"\r?\n", text)
    eol = "\r\n" if "\r\n" in text else "\n"
    in_fence = False
    fence_char = ""
    fence_len = 0

    for idx, line in enumerate(lines):
        if not in_fence:
            fence_match = _FENCE_OPEN_RE.match(line)
            if fence_match:
                in_fence = True
                fence_char = fence_match.group(1)[0]
                fence_len = len(fence_match.group(1))
                continue
            if re.match(r"^\s*---\s*\Z", line):
                return {
                    "has_divider": True,
                    "compiled_truth": eol.join(lines[:idx]).strip(),
                    "below_divider": eol.join(lines[idx + 1 :]).strip(),
                }
        else:
            close_re = re.compile(
                rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*\Z"
            )
            if close_re.match(line):
                in_fence = False
                fence_char = ""
                fence_len = 0

    return {"has_divider": False, "compiled_truth": text.strip(), "below_divider": ""}


def has_two_layer_separator(body: str) -> bool:
    """Checks whether a Markdown body contains a genuine `---` divider outside code blocks."""
    cleaned = strip_markdown_code(body)
    return bool(_DIVIDER_LINE_RE.search(cleaned))


def extract_timeline_section(body: str) -> str | None:
    """Extracts the text under `## Timeline` strictly below the `---` divider."""
    cleaned = strip_markdown_code(body)
    sep_match = _DIVIDER_LINE_RE.search(cleaned)
    if not sep_match:
        return None

    below_divider = cleaned[sep_match.end() :]
    heading_match = _TIMELINE_HEADING_RE.search(below_divider)
    if not heading_match:
        return None

    after_heading = below_divider[heading_match.end() :]
    next_h2 = _NEXT_H2_RE.search(after_heading)
    section = after_heading[: next_h2.start()] if next_h2 else after_heading
    return section.strip()


def has_timeline_after_separator(body: str) -> bool:
    """Checks whether a genuine `## Timeline` heading exists below the `---` divider."""
    return extract_timeline_section(body) is not None


def extract_open_threads(body: str) -> list[str]:
    """Extracts active bullet items under `## Open Threads` (above the `---` divider)."""
    cleaned = strip_markdown_code(body)
    sep_match = _DIVIDER_LINE_RE.search(cleaned)
    above_divider = cleaned[: sep_match.start()] if sep_match else cleaned

    heading_match = _OPEN_THREADS_HEADING_RE.search(above_divider)
    if not heading_match:
        return []

    after_heading = above_divider[heading_match.end() :]
    next_h2 = _NEXT_H2_RE.search(after_heading)
    section = after_heading[: next_h2.start()] if next_h2 else after_heading

    items: list[str] = []
    for line in section.split("\n"):
        bullet = re.match(r"^\s*[-*]\s+(.*)\Z", line)
        if bullet and bullet.group(1).strip() != "":
            items.append(bullet.group(1).strip())
    return items


def is_valid_compact_date(val: Any) -> bool:
    """Validates that a string is a real calendar date in compact YYYYMMDD format."""
    if not isinstance(val, str):
        return False
    match = _COMPACT_DATE_RE.fullmatch(val)
    if not match:
        return False
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def is_valid_legacy_iso_date(val: Any) -> bool:
    """Validates a real calendar date in legacy hyphenated YYYY-MM-DD format (used by migrations)."""
    if not isinstance(val, str):
        return False
    match = _LEGACY_ISO_DATE_RE.fullmatch(val)
    if not match:
        return False
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def is_valid_iso_date(val: Any) -> bool:
    """Validates that a string is a real calendar date in canonical YYYYMMDD format (ISO 8601 basic)."""
    return is_valid_compact_date(val)


def is_kebab_case(val: Any) -> bool:
    """Validates lowercase kebab-case identifier format."""
    return isinstance(val, str) and bool(_KEBAB_CASE_RE.fullmatch(val))


def is_phone_like(val: Any) -> bool:
    """Returns True if a string looks like a phone number (digits + common formatting)."""
    if not isinstance(val, str):
        return False
    trimmed = val.strip()
    if not _PHONE_LIKE_RE.fullmatch(trimmed):
        return False
    digits = re.sub(r"\D", "", trimmed)
    return 7 <= len(digits) <= 15


def normalize_phone(raw: Any) -> str:
    """Normalizes a phone number preserving optional leading '+' and stripping non-digits."""
    if not isinstance(raw, str):
        return ""
    trimmed = raw.strip()
    has_plus = trimmed.startswith("+")
    digits = re.sub(r"\D", "", trimmed)
    if not digits:
        return ""
    return f"+{digits}" if has_plus else digits


def collect_entity_lookup_keys(
    frontmatter: dict[str, Any] | None, fallback_title: str = ""
) -> list[dict[str, str]]:
    """Collects all normalized lookup keys for an entity (id, title, aliases, emails, phones)."""
    fm = frontmatter if isinstance(frontmatter, dict) else {}
    seen: set[str] = set()
    entries: list[dict[str, str]] = []

    def add_key(raw_val: Any, source: str) -> None:
        if raw_val is None:
            return
        raw_str = yaml_value_to_str(raw_val).strip()
        if not raw_str:
            return
        norm = raw_str.lower()
        if norm not in seen:
            seen.add(norm)
            entries.append({"key": norm, "source": source, "raw": raw_str})
        if source == "phone" or is_phone_like(raw_str):
            compact_phone = normalize_phone(raw_str)
            if compact_phone and compact_phone not in seen:
                seen.add(compact_phone)
                entries.append(
                    {"key": compact_phone, "source": source, "raw": raw_str}
                )

    add_key(fm.get("title") or fallback_title, "title")
    add_key(fm.get("id"), "id")
    aliases = fm.get("aliases")
    if isinstance(aliases, list):
        for alias in aliases:
            add_key(alias, "alias")
    emails = fm.get("emails")
    if isinstance(emails, list):
        for email in emails:
            add_key(email, "email")
    phones = fm.get("phones")
    if isinstance(phones, list):
        for phone in phones:
            add_key(phone, "phone")

    return entries


def resolve_relation_target(wiki_dir: str, target: Any) -> dict[str, Any] | None:
    """Resolves a frontmatter `relations[].target` slug against wiki_dir with containment check."""
    if not target or not isinstance(target, str):
        return None
    normalized = re.sub(r"^\./", "", target.strip())
    if not normalized:
        return None
    with_ext = normalized if normalized.endswith(".md") else f"{normalized}.md"
    abs_path = os.path.abspath(os.path.join(wiki_dir, with_ext))
    inside_wiki = is_inside_dir(wiki_dir, abs_path)
    rel_path = to_posix_relpath(wiki_dir, abs_path)
    return {
        "abs_path": abs_path,
        "rel_path": rel_path,
        "exists": inside_wiki and os.path.exists(abs_path),
        "is_inside_wiki": inside_wiki,
    }


def fnv1a_hex(text: str) -> str:
    """Computes 32-bit FNV-1a hex digest over UTF-16 code units (matches JS charCodeAt)."""
    h = 0x811C9DC5
    encoded = text.encode("utf-16-le")
    for idx in range(0, len(encoded), 2):
        code_unit = encoded[idx] | (encoded[idx + 1] << 8)
        h ^= code_unit
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def to_mermaid_node_id(rel_path: str) -> str:
    """Converts a relative entity path into a collision-free Mermaid node ID."""
    without_ext = re.sub(r"\.md\Z", "", rel_path, flags=re.IGNORECASE)
    readable = re.sub(r"[^a-zA-Z0-9]", "_", without_ext)
    return f"n_{readable}_{fnv1a_hex(rel_path)}"


def escape_mermaid_label(label: Any) -> str:
    """Escapes special characters for safe use inside Mermaid quoted node and edge labels."""
    text = yaml_value_to_str(label)
    text = text.replace("\\", "/")
    text = text.replace('"', "'")
    text = re.sub(r"[`<>]", "", text)
    text = text.replace("|", "/")
    text = re.sub(r"\r?\n", " ", text)
    return text.strip()


def extract_entity_relations(
    frontmatter: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Extracts all structured relations from frontmatter (Single Source of Truth)."""
    fm = frontmatter if isinstance(frontmatter, dict) else {}
    results: list[dict[str, Any]] = []

    for spec in DOMAIN_RELATION_FIELDS:
        field = spec["field"]
        rel_type = spec["relType"]
        require_slash = bool(spec.get("requireSlashPath", False))
        val = fm.get(field)
        if val is None:
            continue
        items = val if isinstance(val, list) else [val]
        for raw in items:
            if not isinstance(raw, str):
                continue
            target = raw.strip()
            if not target:
                continue
            if require_slash and "/" not in target:
                continue
            results.append({"target": target, "type": rel_type, "source": f"field:{field}"})

    relations = fm.get("relations")
    if isinstance(relations, list):
        for rel in relations:
            if not isinstance(rel, dict) or not isinstance(rel.get("target"), str):
                continue
            target = rel["target"].strip()
            if not target:
                continue
            raw_type = rel.get("type")
            rel_type_clean = (
                raw_type.strip()
                if isinstance(raw_type, str) and raw_type.strip() != ""
                else None
            )
            results.append(
                {"target": target, "type": rel_type_clean, "source": "relations"}
            )

    return results


def collect_active_file_mtimes(wiki_dir: str) -> dict[str, int]:
    """Collects a sorted map of `{relPath: mtimeMs}` for all active entity Markdown files."""
    mtimes: dict[str, int] = {}
    active_dirs = get_entity_dirs(wiki_dir, include_archive=False)
    all_files: list[str] = []
    for entry in active_dirs:
        all_files.extend(get_all_markdown_files(os.path.join(wiki_dir, entry["dir"])))
    all_files.sort()
    for file_path in all_files:
        rel_path = to_posix_relpath(wiki_dir, file_path)
        try:
            mtimes[rel_path] = os.stat(file_path).st_mtime_ns // 1_000_000
        except OSError:
            pass
    return mtimes


def load_cached_graph_model(wiki_dir: str) -> dict[str, Any] | None:
    """Loads `graph.json` as a full graph model if valid and mtime-verified."""
    graph_json_path = os.path.join(wiki_dir, "graph.json")
    if not os.path.exists(graph_json_path):
        return None

    try:
        with open(graph_json_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("nodes"), dict)
        or not isinstance(data.get("edges"), list)
        or not isinstance(data.get("fileMtimes"), dict)
    ):
        return None

    current_mtimes = collect_active_file_mtimes(wiki_dir)
    cached_mtimes = data["fileMtimes"]
    if len(current_mtimes) != len(cached_mtimes):
        return None
    for key, mtime in current_mtimes.items():
        if cached_mtimes.get(key) != mtime:
            return None

    nodes: dict[str, dict[str, Any]] = {}
    for rel_path, meta in data["nodes"].items():
        if not isinstance(meta, dict):
            continue
        stem = os.path.splitext(os.path.basename(rel_path))[0]
        nodes[rel_path] = {
            "relPath": rel_path,
            "file": os.path.join(wiki_dir, rel_path),
            "title": meta.get("title") or stem,
            "type": meta.get("type") or "",
            "id": meta.get("id") or stem,
            "status": meta.get("status") or "",
            "tags": meta["tags"] if isinstance(meta.get("tags"), list) else [],
            "summary": meta.get("summary") or "",
            "inDegree": int(meta.get("inDegree") or 0),
            "outDegree": int(meta.get("outDegree") or 0),
            "links": set(),
            "backlinks": set(),
        }

    edge_map: dict[str, dict[str, Any]] = {}
    for raw_edge in data["edges"]:
        if not isinstance(raw_edge, dict):
            continue
        source = raw_edge.get("source")
        target = raw_edge.get("target")
        if source not in nodes or target not in nodes:
            continue
        edge_key = f"{source} -> {target}"
        edge = {
            "source": source,
            "target": target,
            "relTypes": set(
                raw_edge["relTypes"] if isinstance(raw_edge.get("relTypes"), list) else []
            ),
            "sources": set(
                raw_edge["sources"] if isinstance(raw_edge.get("sources"), list) else []
            ),
        }
        edge_map[edge_key] = edge
        nodes[source]["links"].add(target)
        nodes[target]["backlinks"].add(source)

    edges = list(edge_map.values())
    orphans = list(data["orphans"]) if isinstance(data.get("orphans"), list) else []
    typed_edge_count = sum(1 for e in edges if len(e["relTypes"]) > 0)

    return {
        "nodes": nodes,
        "edges": edges,
        "edgeMap": edge_map,
        "orphans": orphans,
        "typedEdgeCount": typed_edge_count,
        "fileMtimes": current_mtimes,
        "parsedCache": None,
        "fromCache": True,
    }


def build_graph_model(wiki_dir: str) -> dict[str, Any]:
    """Builds the canonical active-entity knowledge graph model shared by graph, stats, and query."""
    nodes: dict[str, dict[str, Any]] = {}
    edge_map: dict[str, dict[str, Any]] = {}
    parsed_cache: dict[str, dict[str, Any]] = {}
    file_mtimes: dict[str, int] = {}

    active_dirs = get_entity_dirs(wiki_dir, include_archive=False)
    all_files: list[str] = []
    for entry in active_dirs:
        all_files.extend(get_all_markdown_files(os.path.join(wiki_dir, entry["dir"])))

    for file_path in all_files:
        rel_path = to_posix_relpath(wiki_dir, file_path)
        file_mtimes[rel_path] = os.stat(file_path).st_mtime_ns // 1_000_000
        with open(file_path, "r", encoding="utf-8") as fh:
            content = fh.read()
        parsed = parse_frontmatter(content)
        fm = parsed["frontmatter"] if parsed else {}
        parsed_cache[rel_path] = {
            "file": file_path,
            "content": content,
            "parsed": parsed,
        }

        stem = os.path.splitext(os.path.basename(file_path))[0]
        title = fm.get("title") or stem
        nodes[rel_path] = {
            "relPath": rel_path,
            "file": file_path,
            "title": title,
            "type": fm.get("type") or "",
            "id": fm.get("id") or stem,
            "status": fm.get("status") or "",
            "tags": fm["tags"] if isinstance(fm.get("tags"), list) else [],
            "summary": parsed["summary"] if parsed else "",
            "inDegree": 0,
            "outDegree": 0,
            "links": set(),
            "backlinks": set(),
        }

    def add_edge(
        source_rel: str,
        target_rel: str,
        rel_type: str | None = None,
        origin: str = "relations",
    ) -> None:
        if target_rel not in nodes or target_rel == source_rel:
            return
        edge_key = f"{source_rel} -> {target_rel}"
        if edge_key not in edge_map:
            edge_map[edge_key] = {
                "source": source_rel,
                "target": target_rel,
                "relTypes": set(),
                "sources": set(),
            }
        edge = edge_map[edge_key]
        edge["sources"].add(origin)
        if rel_type:
            edge["relTypes"].add(yaml_value_to_str(rel_type).strip())
        nodes[source_rel]["links"].add(target_rel)
        nodes[target_rel]["backlinks"].add(source_rel)

    for source_rel, cached in parsed_cache.items():
        parsed = cached["parsed"]
        fm = parsed["frontmatter"] if parsed else {}
        structured_relations = extract_entity_relations(fm)
        for rel in structured_relations:
            resolved = resolve_relation_target(wiki_dir, rel["target"])
            if (
                resolved
                and resolved["is_inside_wiki"]
                and resolved["rel_path"] in nodes
            ):
                add_edge(source_rel, resolved["rel_path"], rel["type"], rel["source"])

    orphans: list[str] = []
    for node_path, stats in nodes.items():
        stats["inDegree"] = len(stats["backlinks"])
        stats["outDegree"] = len(stats["links"])
        if stats["inDegree"] == 0 and stats["outDegree"] == 0:
            orphans.append(node_path)

    edges = list(edge_map.values())
    typed_edge_count = sum(1 for e in edges if len(e["relTypes"]) > 0)

    return {
        "nodes": nodes,
        "edges": edges,
        "edgeMap": edge_map,
        "orphans": orphans,
        "typedEdgeCount": typed_edge_count,
        "fileMtimes": file_mtimes,
        "parsedCache": parsed_cache,
        "fromCache": False,
    }

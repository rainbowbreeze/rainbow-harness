#!/usr/bin/env python3
"""
Configuration Editor and Manifest Runner for Hermes Agent.

Applies YAML-frontmatter Markdown patches from manifest.toml by inserting or
replacing marker-delimited blocks identified by edit_id, validates manifests,
lints Markdown patch files, and runs optional Docker maintenance commands
across Hermes instances and profiles. Requires Python 3.11+.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tomllib
from typing import Literal, TextIO, TypedDict, cast

Severity = Literal["ERROR", "WARN"]
ApplyStatus = Literal["created", "updated", "appended", "error"]

ALLOWED_FRONTMATTER_KEYS: set[str] = {"edit_id", "filename"}
ALLOWED_TOP_KEYS: set[str] = {"base_dir", "docker", "defaults", "targets"}
ALLOWED_DOCKER_KEYS: set[str] = {"command", "default_cli"}
ALLOWED_DEFAULTS_KEYS: set[str] = {"patches", "commands"}
ALLOWED_TARGET_KEYS: set[str] = {"patches", "commands"}
ALL_TARGETS_SELECTOR = "all"
HASH_COMMENT_SUFFIXES: set[str] = {".yml", ".yaml", ".env", ".conf", ".sh", ".py"}
SLASH_COMMENT_SUFFIXES: set[str] = {".jsonc", ".js", ".ts"}
HTML_COMMENT_SUFFIXES: set[str] = {".md", ".html", ".xml"}
EDIT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
PATCH_MD_NAME_RE = re.compile(r"^patch-[a-z0-9]+-[a-z0-9][a-z0-9_-]*\.md$")
PREFIX_EXPECTED_FILENAME: dict[str, tuple[str, Severity]] = {
    "patch-soul-": ("SOUL.md", "ERROR"),
    "patch-agents-": ("AGENTS.md", "ERROR"),
    "patch-env-": (".env", "ERROR"),
    "patch-config-": ("config.yaml", "WARN"),
}
PERSONA_REQUIRED_SECTIONS: tuple[str, ...] = ("Identity", "Voice & Tone", "Core Principles")
IDENTITY_REQUIRED_FIELDS: tuple[str, ...] = ("Name", "Role", "Mission")
FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
FENCE_CLOSE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*$")
ATX_HEADING_RE = re.compile(r"^(#{1,6})(?:\s+(.*?))?\s*$")
MALFORMED_HEADING_RE = re.compile(r"^(#{1,6})[^\s#]")
ALT_BULLET_RE = re.compile(r"^\s*[*+]\s+")
FIRST_PERSON_RE = re.compile(r"\b(?:I|I'm|I'll|I've|I'd|[Mm]y|[Mm]yself)\b")
INLINE_CODE_OR_QUOTE_RE = re.compile(r"`[^`]*`|\"[^\"]*\"")


@dataclass(frozen=True)
class LintIssue:
    filepath: str
    line: int
    severity: Severity
    message: str

    def format(self) -> str:
        return f"{self.filepath}:{self.line}: [{self.severity}] {self.message}"


class PatchMetadata(TypedDict):
    edit_id: str | None
    edit_id_line: int
    filename: str | None


@dataclass(frozen=True)
class FrontmatterResult:
    metadata: PatchMetadata
    closing_index: int | None
    issues: list[LintIssue]


@dataclass(frozen=True)
class DockerConfig:
    command: list[str]
    default_cli: str


@dataclass(frozen=True)
class Target:
    name: str
    instance: str
    profile: str | None
    raw_dir: str
    directory: Path
    container: str
    cli: list[str]
    patches: list[str]
    commands: list[list[str]]


@dataclass(frozen=True)
class Manifest:
    manifest_dir: Path
    base_dir: Path
    docker: DockerConfig
    targets: list[Target]


# --- Shared helpers ---


def _is_bare_filename(value: str) -> bool:
    """Returns True if value is a non-empty bare filename without path separators."""
    return bool(value) and "/" not in value and "\\" not in value and value not in (".", "..")


def _is_json_filename(filename: str) -> bool:
    """Returns True if filename denotes a strict .json file."""
    path = Path(filename)
    return path.name.lower() == ".json" or path.suffix.lower() == ".json"


def _sort_issues(issues: list[LintIssue]) -> list[LintIssue]:
    """Sorts lint issues in place by line number, with errors before warnings."""
    issues.sort(key=lambda i: (i.line, 0 if i.severity == "ERROR" else 1))
    return issues


def _display_path(filepath: Path) -> str:
    """Returns a concise relative path when inside cwd, otherwise the original path."""
    abs_path = filepath.resolve()
    cwd = Path.cwd().resolve()
    if abs_path.is_relative_to(cwd):
        return str(abs_path.relative_to(cwd))
    return str(filepath)


def _strip_matching_quotes(value: str) -> str:
    """Removes a single pair of matching surrounding single or double quotes."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


# --- Patch markers, parsing, and application ---


def get_markers(filepath: str | Path, edit_id: str) -> tuple[str, str]:
    """
    Returns the begin and end comment markers based on the target filename or extension.
    Raises ValueError for strict .json files because JSON does not allow comments.
    """
    path = Path(filepath)
    name = path.name.lower()
    suffix = path.suffix.lower()
    if name == ".json" or suffix == ".json":
        raise ValueError(
            f"Unsupported target file '{path.name}': strict .json does not allow comments "
            "(use .jsonc if comments are supported)."
        )
    if name == ".env" or suffix in HASH_COMMENT_SUFFIXES:
        return f"# BEGIN {edit_id}", f"# END {edit_id}"
    if suffix in SLASH_COMMENT_SUFFIXES:
        return f"// BEGIN {edit_id}", f"// END {edit_id}"
    if suffix in HTML_COMMENT_SUFFIXES:
        return f"<!-- BEGIN {edit_id} -->", f"<!-- END {edit_id} -->"
    return f"# BEGIN {edit_id}", f"# END {edit_id}"


def _parse_frontmatter(lines: list[str], display_path: str) -> FrontmatterResult:
    """
    Parses and validates YAML-style frontmatter from newline-stripped lines.
    Shared by parse_patch_file and lint_md_patch so both enforce identical rules.
    """
    issues: list[LintIssue] = []
    metadata: PatchMetadata = {"edit_id": None, "edit_id_line": 1, "filename": None}

    if not lines or lines[0].strip() != "---":
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            "File must start with YAML frontmatter ('---') on line 1.",
        ))
        return FrontmatterResult(metadata=metadata, closing_index=None, issues=issues)

    closing_index: int | None = None
    seen_keys: set[str] = set()

    for idx in range(1, len(lines)):
        line_no = idx + 1
        stripped = lines[idx].strip()
        if stripped == "---":
            closing_index = idx
            break
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            issues.append(LintIssue(
                display_path, line_no, "ERROR",
                f"Invalid frontmatter line (expected 'key: value'): {stripped}",
            ))
            continue

        key, raw_value = stripped.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()

        if not key:
            issues.append(LintIssue(display_path, line_no, "ERROR", "Empty frontmatter key."))
            continue

        unclosed_quote = False
        if raw_value and raw_value[0] in ("'", '"') and (
            len(raw_value) < 2 or raw_value[-1] != raw_value[0]
        ):
            issues.append(LintIssue(
                display_path, line_no, "ERROR",
                f"Unclosed quote in frontmatter value for '{key}'.",
            ))
            unclosed_quote = True
            value = raw_value
        else:
            value = _strip_matching_quotes(raw_value)

        if key in seen_keys:
            issues.append(LintIssue(
                display_path, line_no, "ERROR",
                f"Duplicate frontmatter key '{key}'.",
            ))
            continue
        seen_keys.add(key)

        if key not in ALLOWED_FRONTMATTER_KEYS:
            issues.append(LintIssue(
                display_path, line_no, "WARN",
                f"Unknown frontmatter key '{key}' (expected 'edit_id' or 'filename').",
            ))
        elif key == "edit_id":
            metadata["edit_id_line"] = line_no
            if unclosed_quote:
                continue
            metadata["edit_id"] = value or None
            if not value:
                issues.append(LintIssue(display_path, line_no, "ERROR", "Frontmatter 'edit_id' cannot be empty."))
            elif not EDIT_ID_RE.match(value):
                issues.append(LintIssue(
                    display_path, line_no, "ERROR",
                    f"Invalid edit_id '{value}'; use lowercase letters, digits, hyphens, or underscores.",
                ))
        elif key == "filename":
            if unclosed_quote:
                continue
            metadata["filename"] = value or None
            if not value:
                issues.append(LintIssue(display_path, line_no, "ERROR", "Frontmatter 'filename' cannot be empty."))
            elif not _is_bare_filename(value):
                issues.append(LintIssue(
                    display_path, line_no, "ERROR",
                    f"Frontmatter 'filename' must be a bare filename, not a path: '{value}'.",
                ))
            elif _is_json_filename(value):
                issues.append(LintIssue(
                    display_path, line_no, "ERROR",
                    f"Unsupported target filename '{value}': strict .json does not allow comments "
                    "(use .jsonc if comments are supported).",
                ))

    if closing_index is None:
        issues.append(LintIssue(display_path, 1, "ERROR", "Unclosed YAML frontmatter '---' block."))
        return FrontmatterResult(metadata=metadata, closing_index=None, issues=issues)

    if "edit_id" not in seen_keys:
        issues.append(LintIssue(display_path, 1, "ERROR", "Missing required frontmatter key 'edit_id'."))
    if "filename" not in seen_keys:
        issues.append(LintIssue(display_path, 1, "ERROR", "Missing required frontmatter key 'filename'."))

    return FrontmatterResult(metadata=metadata, closing_index=closing_index, issues=issues)


def _find_self_marker_issues(
    display_path: str,
    body_lines: list[str],
    body_start_idx: int,
    target_filename: str,
    edit_id: str,
) -> list[LintIssue]:
    """Returns errors for any body line that matches the patch's own BEGIN/END marker."""
    try:
        begin_marker, end_marker = get_markers(target_filename, edit_id)
    except ValueError:
        return []

    issues: list[LintIssue] = []
    for offset, line in enumerate(body_lines):
        stripped = line.strip()
        if stripped in (begin_marker, end_marker):
            issues.append(LintIssue(
                display_path,
                body_start_idx + 1 + offset,
                "ERROR",
                f"Body must not contain its own block marker '{stripped}'.",
            ))
    return issues


def parse_patch_file(patch_path: str | Path) -> tuple[str, str, str]:
    """
    Parses a YAML-frontmatter Markdown patch file and returns
    (target_filename, edit_id, config_content). The body may be empty.
    Raises ValueError on invalid frontmatter, unsupported target filenames,
    or bodies containing their own block markers.
    """
    path = Path(patch_path)
    text = path.read_text(encoding="utf-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()

    display_path = _display_path(path)
    fm = _parse_frontmatter(lines, display_path)
    errors = [issue for issue in fm.issues if issue.severity == "ERROR"]
    if errors or fm.closing_index is None:
        detail = "; ".join(f"line {issue.line}: {issue.message}" for issue in errors)
        raise ValueError(detail or "Invalid YAML frontmatter.")

    target_filename = fm.metadata["filename"]
    edit_id = fm.metadata["edit_id"]
    if target_filename is None or edit_id is None:
        raise ValueError("Missing 'filename' or 'edit_id' in frontmatter patch file.")

    body_start_idx = fm.closing_index + 1
    body_lines = lines[body_start_idx:]
    self_marker_issues = _find_self_marker_issues(
        display_path, body_lines, body_start_idx, target_filename, edit_id
    )
    if self_marker_issues:
        detail = "; ".join(f"line {issue.line}: {issue.message}" for issue in self_marker_issues)
        raise ValueError(detail)

    body = "\n".join(body_lines)
    if not body.strip():
        return target_filename, edit_id, ""

    return target_filename, edit_id, body.strip("\n") + "\n"


def process_file(
    filepath: Path,
    edit_id: str,
    config_content: str,
    *,
    dry_run: bool = False,
    already_created: bool = False,
) -> ApplyStatus:
    """
    Creates filepath with the marker-delimited block if missing, replaces an
    existing single block in place, or appends a new block at EOF.
    Returns the outcome status; reports errors to stderr and leaves the file untouched.
    """
    try:
        begin_marker, end_marker = get_markers(filepath, edit_id)
    except ValueError as e:
        print(f"- [ERROR] {e}", file=sys.stderr)
        return "error"

    stripped_content = config_content.strip("\n")
    if stripped_content.strip():
        core_block = f"{begin_marker}\n{stripped_content}\n{end_marker}"
    else:
        core_block = f"{begin_marker}\n{end_marker}"

    prefix = "[DRY-RUN] " if dry_run else ""

    try:
        is_symlink = filepath.is_symlink()
        exists = filepath.exists()
        is_file = filepath.is_file()
    except OSError as e:
        print(f"- [ERROR] Cannot inspect target path {filepath}: {e}", file=sys.stderr)
        return "error"

    if is_symlink and not exists:
        print(f"- [ERROR] Target path is a broken symlink: {filepath}", file=sys.stderr)
        return "error"

    if exists and not is_file:
        print(f"- [ERROR] Target path is not a regular file: {filepath}", file=sys.stderr)
        return "error"

    if not exists:
        if dry_run and already_created:
            print(f"- {prefix}Appending new block to: {filepath}")
            return "appended"
        print(f"- {prefix}Creating new file with block: {filepath}")
        if dry_run:
            return "created"
        try:
            with filepath.open("w", encoding="utf-8") as f:
                f.write(f"{core_block}\n")
        except OSError as e:
            print(f"- [ERROR] Error writing to file {filepath}: {e}", file=sys.stderr)
            return "error"
        return "created"

    try:
        content = filepath.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"- [ERROR] Error reading file {filepath}: {e}", file=sys.stderr)
        return "error"

    begin_re = re.compile(rf"^{re.escape(begin_marker)}[ \t]*$", re.MULTILINE)
    end_re = re.compile(rf"^{re.escape(end_marker)}[ \t]*$", re.MULTILINE)
    begin_matches = list(begin_re.finditer(content))
    end_matches = list(end_re.finditer(content))

    if len(begin_matches) != len(end_matches):
        print(
            f"- [ERROR] Unmatched markers for '{edit_id}' in {filepath}: "
            f"found {len(begin_matches)} BEGIN and {len(end_matches)} END marker(s).",
            file=sys.stderr,
        )
        return "error"

    if len(begin_matches) > 1:
        print(
            f"- [ERROR] Duplicate markers for '{edit_id}' in {filepath}: "
            f"found {len(begin_matches)} BEGIN and {len(end_matches)} END markers.",
            file=sys.stderr,
        )
        return "error"

    if len(begin_matches) == 1:
        begin_match = begin_matches[0]
        end_match = end_matches[0]
        if end_match.start() < begin_match.start():
            print(
                f"- [ERROR] Malformed markers for '{edit_id}' in {filepath}: "
                "END marker appears before BEGIN marker.",
                file=sys.stderr,
            )
            return "error"
        print(f"- {prefix}Updating existing block in: {filepath}")
        # Slice replacement keeps backslashes in core_block strictly literal.
        new_content = content[:begin_match.start()] + core_block + content[end_match.end():]
        status: ApplyStatus = "updated"
    else:
        print(f"- {prefix}Appending new block to: {filepath}")
        if content:
            if not content.endswith("\n"):
                sep = "\n\n"
            elif not content.endswith("\n\n"):
                sep = "\n"
            else:
                sep = ""
            new_content = f"{content}{sep}{core_block}\n"
        else:
            new_content = f"{core_block}\n"
        status = "appended"

    if not new_content.endswith("\n"):
        new_content += "\n"

    if dry_run:
        return status

    try:
        with filepath.open("w", encoding="utf-8") as f:
            f.write(new_content)
    except OSError as e:
        print(f"- [ERROR] Error writing to file {filepath}: {e}", file=sys.stderr)
        return "error"
    return status


def apply_parsed_patch(
    target_filename: str,
    edit_id: str,
    config_content: str,
    target_dir: Path,
    *,
    dry_run: bool = False,
    already_created: bool = False,
) -> ApplyStatus:
    """Applies a parsed patch to target_filename directly inside target_dir."""
    if not _is_bare_filename(target_filename):
        print(
            f"- [ERROR] Target filename must be a bare filename, not a path: '{target_filename}'.",
            file=sys.stderr,
        )
        return "error"
    return process_file(
        target_dir / target_filename,
        edit_id,
        config_content,
        dry_run=dry_run,
        already_created=already_created,
    )


# --- Markdown patch linter ---


def _lint_soul_sections(
    display_path: str,
    h2_headings: list[tuple[int, str]],
    h2_sections: dict[str, list[tuple[int, str]]],
    issues: list[LintIssue],
) -> None:
    """Validates SOUL.md persona (at least the 3 required sections) or shared trait (1-section) structure."""
    if not h2_headings:
        return

    persona_lower = {s.casefold(): s for s in PERSONA_REQUIRED_SECTIONS}
    is_persona = any(title.casefold() in persona_lower for _, title in h2_headings)

    if is_persona:
        first_h2_line = h2_headings[0][0]
        canonical_seen: list[str] = []
        identity_line: int | None = None
        identity_key: str | None = None

        for line_no, title in h2_headings:
            lower = title.casefold()
            if lower in persona_lower:
                expected = persona_lower[lower]
                if title != expected:
                    issues.append(LintIssue(
                        display_path, line_no, "ERROR",
                        f"Heading '## {title}' should use exact casing '## {expected}'.",
                    ))
                if expected not in canonical_seen:
                    canonical_seen.append(expected)
                if expected == "Identity" and identity_line is None:
                    identity_line = line_no
                    identity_key = title

        for req in PERSONA_REQUIRED_SECTIONS:
            if req not in canonical_seen:
                issues.append(LintIssue(
                    display_path, first_h2_line, "ERROR",
                    f"Persona patch is missing required '## {req}' section.",
                ))

        expected_order = [s for s in PERSONA_REQUIRED_SECTIONS if s in canonical_seen]
        if canonical_seen != expected_order:
            issues.append(LintIssue(
                display_path, first_h2_line, "ERROR",
                "Persona sections are out of order; expected: "
                + ", ".join(PERSONA_REQUIRED_SECTIONS) + ".",
            ))

        if identity_key is not None and identity_line is not None:
            identity_lines = [text for _, text in h2_sections.get(identity_key, [])]
            for field in IDENTITY_REQUIRED_FIELDS:
                pattern = re.compile(rf"^-\s+\*\*{re.escape(field)}:\*\*\s+\S")
                if not any(pattern.match(text) for text in identity_lines):
                    issues.append(LintIssue(
                        display_path, identity_line, "ERROR",
                        f"Missing required '- **{field}:** <value>' entry in '## Identity'.",
                    ))
    elif len(h2_headings) == 1:
        line_no, title = h2_headings[0]
        section_lines = [text for _, text in h2_sections.get(title, [])]
        if not any(re.match(r"^\s*-\s+\S", text) for text in section_lines):
            issues.append(LintIssue(
                display_path, line_no, "WARN",
                "Shared trait section should use concise '-' bullet points.",
            ))
    else:
        issues.append(LintIssue(
            display_path, h2_headings[0][0], "ERROR",
            "SOUL.md patch has multiple '##' sections that do not match the persona template "
            "(expected either a single '## <Trait Name>' section or at least the three persona sections: "
            + ", ".join(PERSONA_REQUIRED_SECTIONS) + ").",
        ))


def _read_and_check_raw_patch(
    path: Path,
    display_path: str,
    issues: list[LintIssue],
) -> list[str] | None:
    """Reads a patch file, validates encoding/line endings/whitespace, and returns lines."""
    try:
        raw = path.read_bytes()
    except OSError as e:
        issues.append(LintIssue(display_path, 1, "ERROR", f"Cannot read file: {e}"))
        return None

    if not raw:
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            "File is empty; expected YAML frontmatter starting with '---'.",
        ))
        return None

    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append(LintIssue(display_path, 1, "WARN", "File contains a UTF-8 BOM; remove it."))
        raw = raw[3:]

    if b"\r\n" in raw or b"\r" in raw:
        issues.append(LintIssue(display_path, 1, "WARN", "File uses CR/CRLF line endings; prefer LF."))

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        issues.append(LintIssue(display_path, 1, "ERROR", f"File is not valid UTF-8: {e}"))
        return None

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    has_trailing_newline = text.endswith("\n")
    has_extra_trailing_newlines = text.endswith("\n\n")
    lines = text.split("\n")
    if has_trailing_newline:
        lines.pop()

    if not has_trailing_newline:
        issues.append(LintIssue(
            display_path, max(1, len(lines)), "WARN",
            "File should end with a trailing newline.",
        ))
    elif has_extra_trailing_newlines:
        issues.append(LintIssue(
            display_path, len(lines), "WARN",
            "File has extra trailing blank line(s); end with a single newline.",
        ))

    for idx, line in enumerate(lines, 1):
        if line != line.rstrip(" \t"):
            issues.append(LintIssue(display_path, idx, "WARN", "Trailing whitespace."))

    return lines


def _lint_markdown_body(
    display_path: str,
    body_lines: list[str],
    body_start_idx: int,
    is_soul_target: bool,
    issues: list[LintIssue],
) -> None:
    """Validates Markdown headings, fences, lists, and SOUL.md-specific conventions."""

    fence_char: str | None = None
    fence_len = 0
    fence_line = 0
    first_content: tuple[int, bool] | None = None  # (line_no, is_h2)
    prev_heading_level: int | None = None
    current_heading: tuple[int, int, str] | None = None  # (line_no, level, label)
    current_section_has_content = False
    seen_h2: set[str] = set()
    h2_headings: list[tuple[int, str]] = []
    h2_sections: dict[str, list[tuple[int, str]]] = {}
    current_h2: str | None = None

    for offset, line in enumerate(body_lines):
        line_no = body_start_idx + 1 + offset

        if fence_char is not None:
            current_section_has_content = True
            close_match = FENCE_CLOSE_RE.match(line)
            if close_match:
                close_fence: str = close_match.group(1)
                if close_fence[0] == fence_char and len(close_fence) >= fence_len:
                    fence_char = None
            continue

        open_match = FENCE_OPEN_RE.match(line)
        if open_match:
            if first_content is None:
                first_content = (line_no, False)
            current_section_has_content = True
            open_fence: str = open_match.group(1)
            fence_char = open_fence[0]
            fence_len = len(open_fence)
            fence_line = line_no
            continue

        if line.strip() == "":
            continue

        heading_match = ATX_HEADING_RE.match(line)
        if heading_match:
            hashes: str = heading_match.group(1)
            raw_title: str | None = heading_match.group(2)
            level = len(hashes)
            title = (raw_title or "").strip()
            if first_content is None:
                first_content = (line_no, level == 2 and bool(title))

            if current_heading is not None:
                if level <= current_heading[1] and not current_section_has_content:
                    issues.append(LintIssue(
                        display_path, current_heading[0], "ERROR",
                        f"Section '{current_heading[2]}' is empty.",
                    ))

            if not title:
                issues.append(LintIssue(display_path, line_no, "ERROR", "Empty heading."))
                current_heading = (line_no, level, "#" * level)
            else:
                if level == 1:
                    issues.append(LintIssue(
                        display_path, line_no, "ERROR",
                        "Top-level '#' heading is not allowed; start injected headings at '##'.",
                    ))
                if prev_heading_level is not None and level > prev_heading_level + 1:
                    issues.append(LintIssue(
                        display_path, line_no, "WARN",
                        f"Heading level jumps from H{prev_heading_level} to H{level}.",
                    ))
                if level == 2:
                    key = title.casefold()
                    if key in seen_h2:
                        issues.append(LintIssue(
                            display_path, line_no, "ERROR",
                            f"Duplicate '## {title}' heading.",
                        ))
                        current_h2 = None
                    else:
                        seen_h2.add(key)
                        h2_sections[title] = []
                        current_h2 = title
                    h2_headings.append((line_no, title))
                elif level < 2:
                    current_h2 = None
                prev_heading_level = level
                current_heading = (line_no, level, f"{'#' * level} {title}")

            current_section_has_content = False
            continue

        if first_content is None:
            first_content = (line_no, False)

        if MALFORMED_HEADING_RE.match(line):
            issues.append(LintIssue(
                display_path, line_no, "WARN",
                "Possible heading missing a space after '#'.",
            ))

        current_section_has_content = True
        if current_h2 is not None:
            h2_sections[current_h2].append((line_no, line))

        if ALT_BULLET_RE.match(line):
            issues.append(LintIssue(
                display_path, line_no, "WARN",
                "Use '-' for unordered list items instead of '*' or '+'.",
            ))

        if is_soul_target:
            scrubbed = INLINE_CODE_OR_QUOTE_RE.sub("", line)
            if FIRST_PERSON_RE.search(scrubbed):
                issues.append(LintIssue(
                    display_path, line_no, "WARN",
                    "Avoid first-person pronouns in SOUL.md patches; use second person or imperative mood.",
                ))

    if fence_char is not None:
        issues.append(LintIssue(display_path, fence_line, "ERROR", "Unclosed fenced code block."))

    if current_heading is not None and not current_section_has_content:
        issues.append(LintIssue(
            display_path, current_heading[0], "ERROR",
            f"Section '{current_heading[2]}' is empty.",
        ))

    if first_content is not None and not first_content[1]:
        if is_soul_target:
            issues.append(LintIssue(
                display_path, first_content[0], "ERROR",
                "SOUL.md patch body must start with a '##' heading.",
            ))
        else:
            issues.append(LintIssue(
                display_path, first_content[0], "WARN",
                "Markdown patch body should start with a '##' heading.",
            ))

    if is_soul_target:
        _lint_soul_sections(display_path, h2_headings, h2_sections, issues)


def lint_md_patch(filepath: str | Path) -> tuple[list[LintIssue], PatchMetadata]:
    """
    Validates the format of a YAML-frontmatter Markdown (.md) patch file.
    Returns (issues, metadata) where metadata contains parsed 'edit_id',
    'edit_id_line', and 'filename' (values may be None on error).
    """
    path = Path(filepath)
    display_path = _display_path(path)
    issues: list[LintIssue] = []
    metadata: PatchMetadata = {"edit_id": None, "edit_id_line": 1, "filename": None}

    basename = path.name
    if not basename.lower().endswith(".md"):
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            f"Expected a .md patch file, got '{basename}'.",
        ))
        return _sort_issues(issues), metadata

    if not PATCH_MD_NAME_RE.match(basename):
        issues.append(LintIssue(
            display_path, 1, "WARN",
            f"Filename '{basename}' does not follow the 'patch-<type>-<name>.md' convention.",
        ))

    lines = _read_and_check_raw_patch(path, display_path, issues)
    if lines is None:
        return _sort_issues(issues), metadata

    fm = _parse_frontmatter(lines, display_path)
    issues.extend(fm.issues)
    metadata = fm.metadata
    if fm.closing_index is None:
        return _sort_issues(issues), metadata

    edit_id = metadata["edit_id"]
    target_filename = metadata["filename"]

    if target_filename:
        for prefix, (expected_name, severity) in PREFIX_EXPECTED_FILENAME.items():
            if basename.startswith(prefix) and target_filename != expected_name:
                issues.append(LintIssue(
                    display_path, 1, severity,
                    f"File '{basename}' targets '{target_filename}', expected '{expected_name}' for '{prefix}*' patches.",
                ))
                break

    body_start_idx = fm.closing_index + 1
    body_lines = lines[body_start_idx:]
    # Trim trailing blank lines for body checks (already reported above).
    while body_lines and body_lines[-1].strip() == "":
        body_lines.pop()

    if not body_lines:
        # Empty patch bodies are allowed for intentional placeholder files.
        return _sort_issues(issues), metadata

    if body_lines[0].strip() != "":
        issues.append(LintIssue(
            display_path, body_start_idx + 1, "WARN",
            "Expected a blank line after closing '---' frontmatter delimiter.",
        ))

    if edit_id and target_filename and _is_bare_filename(target_filename):
        issues.extend(_find_self_marker_issues(
            display_path, body_lines, body_start_idx, target_filename, edit_id
        ))

    is_soul_target = target_filename == "SOUL.md" or (
        not target_filename and basename.startswith("patch-soul-")
    )
    is_markdown_target = (
        (target_filename is not None and target_filename.lower().endswith(".md"))
        or (not target_filename and (basename.startswith("patch-soul-") or basename.startswith("patch-agents-")))
    )

    if is_markdown_target:
        _lint_markdown_body(display_path, body_lines, body_start_idx, is_soul_target, issues)

    return _sort_issues(issues), metadata


def _collect_md_patch_files(paths: Sequence[str | Path]) -> tuple[list[Path], list[LintIssue]]:
    """Expands file and directory paths into a deduplicated list of .md patch files."""
    search_paths: list[Path] = (
        [Path(p) for p in paths] if paths else [Path(__file__).resolve().parent]
    )

    collected: list[Path] = []
    seen: set[Path] = set()
    missing_errors: list[LintIssue] = []

    for raw_path in search_paths:
        if raw_path.is_file():
            resolved = raw_path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                collected.append(raw_path)
        elif raw_path.is_dir():
            for entry in sorted(raw_path.iterdir(), key=lambda p: p.name):
                if entry.name.startswith("patch-") and entry.name.endswith(".md") and entry.is_file():
                    resolved = entry.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        collected.append(entry)
        else:
            missing_errors.append(LintIssue(str(raw_path), 1, "ERROR", f"Path not found: {raw_path}"))

    return collected, missing_errors


def run_lint(paths: Sequence[str | Path]) -> int:
    """Lints Markdown patch files, prints diagnostics to stdout, and returns an exit code."""
    files, all_issues = _collect_md_patch_files(paths)

    if not files and not all_issues:
        print("No patch-*.md files found to lint.")
        return 0

    seen_ids: dict[tuple[str, str], str] = {}  # (filename, edit_id) -> display_path
    for filepath in files:
        issues, metadata = lint_md_patch(filepath)

        edit_id = metadata["edit_id"]
        target_filename = metadata["filename"]
        if edit_id and target_filename:
            key = (target_filename, edit_id)
            display_path = _display_path(filepath)
            if key in seen_ids:
                issues.append(LintIssue(
                    display_path, metadata["edit_id_line"], "WARN",
                    f"Duplicate edit_id '{edit_id}' for '{target_filename}' (also in '{seen_ids[key]}').",
                ))
                issues = _sort_issues(issues)
            else:
                seen_ids[key] = display_path

        all_issues.extend(issues)

    for issue in all_issues:
        print(issue.format())

    error_count = sum(1 for i in all_issues if i.severity == "ERROR")
    warn_count = sum(1 for i in all_issues if i.severity == "WARN")
    print(f"Linted {len(files)} file(s): {error_count} error(s), {warn_count} warning(s).")
    return 1 if error_count else 0


# --- Manifest loading, validation, and execution ---


def _load_toml(path: Path) -> dict[str, object]:
    """Loads a TOML file using stdlib tomllib."""
    with path.open("rb") as f:
        data: dict[str, object] = tomllib.load(f)
    return data


def _check_unknown_keys(table: dict[str, object], allowed: set[str], context: str) -> None:
    unknown = set(table.keys()) - allowed
    if unknown:
        raise ValueError(f"{context}: unknown key(s): {', '.join(sorted(unknown))}")


def _as_table(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be a table.")
    return cast(dict[str, object], value)


def _as_optional_table(value: object, context: str) -> dict[str, object]:
    if value is None:
        return {}
    return _as_table(value, context)


def _as_str_list(value: object, context: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a list of strings.")
    result: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{context} must contain only non-empty strings.")
        result.append(item.strip())
    return result


def _as_optional_str_list(value: object, context: str) -> list[str]:
    if value is None:
        return []
    return _as_str_list(value, context)


def _validate_patch_filenames(patches: list[str], context: str) -> list[str]:
    for patch_file in patches:
        if not _is_bare_filename(patch_file):
            raise ValueError(
                f"{context}: patch entry '{patch_file}' must be a bare filename, not a path."
            )
    return patches


def _find_unquoted_shell_syntax(raw_cmd: str) -> str | None:
    """Returns the first unquoted shell operator or substitution in raw_cmd, or None."""
    in_single = False
    in_double = False
    escaped = False
    length = len(raw_cmd)

    for i, ch in enumerate(raw_cmd):
        if escaped:
            escaped = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue

        if ch == "\\":
            escaped = True
            continue
        if ch == "'":
            in_single = True
            continue
        if ch == '"':
            in_double = True
            continue

        two = raw_cmd[i:i + 2]
        if two in ("&&", "||", ">>", "<<", "$("):
            return two
        if ch in ("|", ";", "<", ">", "`"):
            return ch
        if ch == "&":
            prev_ws = i == 0 or raw_cmd[i - 1].isspace()
            next_ws = i + 1 == length or raw_cmd[i + 1].isspace()
            if prev_ws or next_ws:
                return "&"

    return None


def _parse_command_list(
    value: object,
    context: str,
    *,
    forbidden_leading: set[str] | None = None,
    errors: list[str] | None = None,
) -> list[list[str]]:
    """Parses and validates an optional list of Hermes CLI command strings into argv lists."""
    raw_commands = _as_optional_str_list(value, context)
    forbidden: set[str] = set() if forbidden_leading is None else forbidden_leading
    parsed: list[list[str]] = []

    def _record(message: str) -> None:
        if errors is not None:
            errors.append(message)
        else:
            raise ValueError(message)

    for raw_cmd in raw_commands:
        if "\x00" in raw_cmd:
            _record(f"{context}: command must not contain NUL bytes: {raw_cmd!r}.")
            continue
        if "\n" in raw_cmd or "\r" in raw_cmd:
            _record(f"{context}: command must be a single line (no newlines): {raw_cmd!r}.")
            continue
        try:
            tokens = shlex.split(raw_cmd)
        except ValueError as e:
            _record(f"{context}: invalid command {raw_cmd!r}: {e}")
            continue
        if not tokens or not tokens[0].strip():
            _record(
                f"{context}: command must start with a non-empty subcommand: {raw_cmd!r}."
            )
            continue
        shell_op = _find_unquoted_shell_syntax(raw_cmd)
        if shell_op is not None:
            _record(
                f"{context}: unsupported unquoted shell syntax {shell_op!r} in {raw_cmd!r} "
                "(no shell is invoked; quote literal values or split into separate commands)."
            )
            continue
        if tokens[0] in forbidden:
            _record(
                f"{context}: command must not start with {tokens[0]!r} "
                f"(it is prepended automatically): {raw_cmd!r}."
            )
            continue
        parsed.append(tokens)
    return parsed


def _parse_target_key(key: str) -> tuple[str, str | None]:
    if key == ALL_TARGETS_SELECTOR:
        raise ValueError(
            f"[targets]: target name '{ALL_TARGETS_SELECTOR}' is reserved for selecting all targets."
        )

    parts = key.split("/")
    if len(parts) == 1:
        instance, profile = parts[0], None
    elif len(parts) == 2:
        instance, profile = parts[0], parts[1]
    else:
        raise ValueError(
            f"[targets]: invalid target '{key}'; expected '<instance>' or '<instance>/<profile>'."
        )

    checked_parts = [instance] if profile is None else [instance, profile]
    for part in checked_parts:
        if not part or part in (".", "..") or "\\" in part or any(ch.isspace() for ch in part):
            raise ValueError(
                f"[targets]: invalid target '{key}'; expected '<instance>' or '<instance>/<profile>'."
            )

    return instance, profile


def load_manifest(manifest_path: Path) -> Manifest:
    manifest_path = manifest_path.resolve()
    manifest_dir = manifest_path.parent

    try:
        data = _load_toml(manifest_path)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ValueError(f"Failed to read manifest '{manifest_path}': {e}") from e

    _check_unknown_keys(data, ALLOWED_TOP_KEYS, "manifest")

    raw_base_dir = data.get("base_dir", "..")
    if not isinstance(raw_base_dir, str) or not raw_base_dir.strip():
        raise ValueError("base_dir must be a non-empty string.")
    raw_base_path = Path(raw_base_dir.strip())
    base_dir = (manifest_dir / raw_base_path.expanduser()).resolve()

    # Parse [docker]
    raw_docker = _as_optional_table(data.get("docker"), "[docker]")
    _check_unknown_keys(raw_docker, ALLOWED_DOCKER_KEYS, "[docker]")
    raw_docker_cmd = raw_docker.get("command")
    if raw_docker_cmd is None:
        docker_cmd = ["docker", "exec", "--user", "1000:1000"]
    else:
        docker_cmd = _as_str_list(raw_docker_cmd, "[docker].command")
        if not docker_cmd:
            raise ValueError("[docker].command must be a non-empty list of strings.")
    raw_default_cli = raw_docker.get("default_cli", "hermes")
    if not isinstance(raw_default_cli, str) or not raw_default_cli.strip():
        raise ValueError("[docker].default_cli must be a non-empty string.")
    default_cli = raw_default_cli.strip()
    docker_cfg = DockerConfig(
        command=docker_cmd,
        default_cli=default_cli,
    )

    # Parse [defaults]
    command_errors: list[str] = []
    base_forbidden_leading: set[str] = {docker_cmd[0], Path(docker_cmd[0]).name, default_cli}
    raw_defaults = _as_optional_table(data.get("defaults"), "[defaults]")
    _check_unknown_keys(raw_defaults, ALLOWED_DEFAULTS_KEYS, "[defaults]")
    default_patches = _validate_patch_filenames(
        _as_optional_str_list(raw_defaults.get("patches"), "[defaults].patches"),
        "[defaults].patches",
    )
    default_commands = _parse_command_list(
        raw_defaults.get("commands"),
        "[defaults].commands",
        forbidden_leading=base_forbidden_leading,
        errors=command_errors,
    )

    # Parse [targets]
    raw_targets = _as_optional_table(data.get("targets"), "[targets]")
    if not raw_targets:
        raise ValueError("[targets] must be a non-empty table.")

    targets: list[Target] = []
    for target_key, raw_target in raw_targets.items():
        instance, profile = _parse_target_key(target_key)
        target_context = f'[targets."{target_key}"]'
        target_table = _as_table(raw_target, target_context)
        _check_unknown_keys(target_table, ALLOWED_TARGET_KEYS, target_context)
        target_patches = _validate_patch_filenames(
            _as_optional_str_list(target_table.get("patches"), f"{target_context}.patches"),
            f"{target_context}.patches",
        )
        target_commands = _parse_command_list(
            target_table.get("commands"),
            f"{target_context}.commands",
            forbidden_leading=base_forbidden_leading,
            errors=command_errors,
        )
        container = f"hermes-{instance}"
        if profile is None:
            rel_target = Path(f"hermes-{instance}")
            cli = [docker_cfg.default_cli]
        else:
            rel_target = Path(f"hermes-{instance}") / "profiles" / profile
            cli = [docker_cfg.default_cli, "-p", profile]

        raw_dir = (raw_base_path / rel_target).as_posix()
        targets.append(
            Target(
                name=target_key,
                instance=instance,
                profile=profile,
                raw_dir=raw_dir,
                directory=(base_dir / rel_target).resolve(),
                container=container,
                cli=cli,
                patches=[*default_patches, *target_patches],
                commands=[list(cmd) for cmd in (*default_commands, *target_commands)],
            )
        )

    if command_errors:
        if len(command_errors) == 1:
            raise ValueError(command_errors[0])
        raise ValueError(
            "Invalid command(s) in manifest:\n"
            + "\n".join(f"  - {msg}" for msg in command_errors)
        )

    return Manifest(
        manifest_dir=manifest_dir,
        base_dir=base_dir,
        docker=docker_cfg,
        targets=targets,
    )


def _parse_target_selectors(target_filters: list[str]) -> list[str]:
    selectors: list[str] = []
    for raw in target_filters:
        for item in raw.split(","):
            stripped = item.strip()
            if stripped:
                selectors.append(stripped)
    return selectors


def filter_targets(targets: list[Target], target_filters: list[str] | None) -> list[Target]:
    """Filters targets to exact matches against --target selectors (or 'all')."""
    if target_filters is None:
        return targets

    selectors = _parse_target_selectors(target_filters)
    if not selectors:
        raise ValueError(
            f"--target requires at least one target name or '{ALL_TARGETS_SELECTOR}'."
        )

    unique_selectors = set(selectors)
    if ALL_TARGETS_SELECTOR in unique_selectors:
        if len(unique_selectors) > 1:
            raise ValueError(
                f"--target '{ALL_TARGETS_SELECTOR}' cannot be combined with specific target names."
            )
        return list(targets)

    targets_by_name = {target.name: target for target in targets}
    matched: list[Target] = []
    seen: set[str] = set()
    unmatched: list[str] = []

    for selector in selectors:
        target = targets_by_name.get(selector)
        if target is None:
            if selector not in unmatched:
                unmatched.append(selector)
            continue
        if selector not in seen:
            seen.add(selector)
            matched.append(target)

    if unmatched:
        valid = ", ".join(t.name for t in targets)
        raise ValueError(
            f"Unknown --target value(s): {', '.join(unmatched)}\n"
            f"Valid targets: {valid} (or '{ALL_TARGETS_SELECTOR}')"
        )

    return matched


def _check_target_patches(
    manifest: Manifest,
    targets: list[Target],
    *,
    stream: TextIO,
    report_parse_errors: bool = True,
) -> tuple[dict[str, tuple[str, str, str]], set[str], int, int]:
    """
    Validates that every patch referenced by targets exists, parses cleanly, and
    does not duplicate (filename, edit_id) within the same target.

    Returns (parsed_cache, referenced_files, manifest_errors, invalid_patch_count).
    """
    manifest_errors = 0
    parsed_cache: dict[str, tuple[str, str, str]] = {}
    failed_patches: set[str] = set()
    referenced_files: set[str] = set()

    for target in targets:
        seen_blocks: dict[tuple[str, str], str] = {}
        for patch_file in target.patches:
            referenced_files.add(patch_file)
            patch_path = manifest.manifest_dir / patch_file
            if not patch_path.is_file():
                print(f"[ERROR] {target.name}: missing patch '{patch_file}'", file=stream)
                manifest_errors += 1
                continue

            if patch_file in failed_patches:
                continue

            if patch_file not in parsed_cache:
                try:
                    parsed_cache[patch_file] = parse_patch_file(patch_path)
                except (OSError, UnicodeDecodeError, ValueError) as e:
                    failed_patches.add(patch_file)
                    if report_parse_errors:
                        print(f"[ERROR] invalid patch '{patch_file}': {e}", file=stream)
                    continue

            target_filename, edit_id, _ = parsed_cache[patch_file]
            block_key = (target_filename, edit_id)
            if block_key in seen_blocks:
                print(
                    f"[ERROR] {target.name}: duplicate block ({target_filename}, {edit_id}) "
                    f"from '{seen_blocks[block_key]}' and '{patch_file}'",
                    file=stream,
                )
                manifest_errors += 1
            else:
                seen_blocks[block_key] = patch_file

    return parsed_cache, referenced_files, manifest_errors, len(failed_patches)


def validate_manifest(
    manifest: Manifest,
    targets: list[Target],
    *,
    show_unreferenced: bool = True,
    report_parse_errors: bool = True,
) -> int:
    """Validates manifest patch references, parsing, and per-target block uniqueness."""
    parsed_cache, referenced_files, manifest_errors, invalid_patches = _check_target_patches(
        manifest,
        targets,
        stream=sys.stdout,
        report_parse_errors=report_parse_errors,
    )

    unique_commands = {tuple(cmd) for target in targets for cmd in target.commands}
    total_errors = manifest_errors + invalid_patches
    if invalid_patches and not report_parse_errors:
        print(
            f"Validated {len(targets)} target(s), {len(parsed_cache)} valid patch file(s), "
            f"and {len(unique_commands)} command(s) "
            f"({manifest_errors} manifest error(s), {invalid_patches} invalid patch file(s) "
            "— see lint output below)."
        )
    else:
        print(
            f"Validated {len(targets)} target(s), {len(parsed_cache)} patch file(s), "
            f"and {len(unique_commands)} command(s) ({total_errors} error(s))."
        )

    if show_unreferenced:
        all_patch_files = {
            p.name for p in manifest.manifest_dir.glob("patch-*.md") if p.is_file()
        }
        unreferenced = sorted(all_patch_files - referenced_files)
        if unreferenced:
            print(f"Unreferenced patch-*.md files ({len(unreferenced)}): {', '.join(unreferenced)}")

    return 1 if total_errors else 0


def apply_patches(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    """Pre-validates selected targets' patches, then applies them to each target directory."""
    if not manifest.base_dir.is_dir():
        print(f"[ERROR] Base directory not found: {manifest.base_dir}", file=sys.stderr)
        return 1

    parsed_cache, _, manifest_errors, invalid_patches = _check_target_patches(
        manifest,
        targets,
        stream=sys.stderr,
        report_parse_errors=True,
    )
    if manifest_errors or invalid_patches:
        total_errors = manifest_errors + invalid_patches
        print(
            f"[ERROR] Aborting before modifying any files ({total_errors} validation error(s)).",
            file=sys.stderr,
        )
        return 1

    patches_run = 0
    created_files: set[Path] = set()
    modified_files: set[Path] = set()
    skipped_dirs = 0
    errors = 0

    for target in targets:
        print(f"=== [{target.name}] ({target.raw_dir}) ===")
        if not target.directory.is_dir():
            print(f"[WARN] Target directory not found: {target.raw_dir} (skipping)")
            print()
            skipped_dirs += 1
            continue

        for patch_file in target.patches:
            target_filename, edit_id, config_content = parsed_cache[patch_file]
            target_path = target.directory / target_filename
            print(f"Patch: {patch_file} -> {target_filename} ({edit_id})")
            status = apply_parsed_patch(
                target_filename,
                edit_id,
                config_content,
                target.directory,
                dry_run=dry_run,
                already_created=target_path in created_files,
            )
            if status == "error":
                errors += 1
                continue
            patches_run += 1
            if status == "created":
                created_files.add(target_path)
            elif target_path not in created_files:
                modified_files.add(target_path)
        print()

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Patch summary: {patches_run} patch step(s) executed, "
        f"{len(created_files)} file(s) created, {len(modified_files)} file(s) modified, "
        f"{skipped_dirs} missing dir(s) skipped, {errors} error(s)."
    )
    return 1 if errors else 0


# --- Docker maintenance ---


def _run_docker_commands(commands: list[tuple[str, list[str]]], dry_run: bool = False) -> int:
    errors = 0
    for label, cmd in commands:
        rendered = shlex.join(cmd)
        if dry_run:
            print(f"[DRY-RUN] [{label}] {rendered}")
            continue

        print(f"[{label}] $ {rendered}")
        try:
            result = subprocess.run(cmd, check=False)
        except OSError as e:
            print(f"[ERROR] Failed to execute '{cmd[0]}': {e}", file=sys.stderr)
            return 1

        if result.returncode != 0:
            print(
                f"[ERROR] [{label}] exited with status {result.returncode}: {rendered}",
                file=sys.stderr,
            )
            errors += 1

    return 1 if errors else 0


def run_update_skills(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Updating Hermes skills ===")
    commands: list[tuple[str, list[str]]] = [
        (t.name, [*manifest.docker.command, t.container, *t.cli, "skills", "update"])
        for t in targets
    ]
    return _run_docker_commands(commands, dry_run=dry_run)


def run_update_plugins(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Updating Hermes plugins ===")
    commands: list[tuple[str, list[str]]] = [
        (t.name, [*manifest.docker.command, t.container, *t.cli, "plugins", "update", "-y"])
        for t in targets
    ]
    return _run_docker_commands(commands, dry_run=dry_run)


def run_exec_commands(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Executing Hermes commands ===")
    commands: list[tuple[str, list[str]]] = []
    for t in targets:
        for cmd_args in t.commands:
            commands.append(
                (t.name, [*manifest.docker.command, t.container, *t.cli, *cmd_args])
            )
    if not commands:
        print("No commands configured for the selected target(s).")
        return 0
    return _run_docker_commands(commands, dry_run=dry_run)


# --- CLI ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Apply Hermes Agent configuration patches from manifest.toml, run Docker\n"
            "maintenance commands, or validate manifests and Markdown patch files.\n"
            "Running with no arguments displays this help and executes nothing.\n"
            "\n"
            "Examples:\n"
            "  Manifest patching (requires an explicit action flag and --target):\n"
            "    python3 %(prog)s --apply-patches --target all                           # Apply patches to all targets\n"
            "    python3 %(prog)s --apply-patches --target all --dry-run                 # Preview patch changes for all\n"
            "    python3 %(prog)s --apply-patches --target samantha                      # Single target (exact match)\n"
            "    python3 %(prog)s --apply-patches --target samantha,samantha/librarian   # Multiple explicit targets\n"
            "    python3 %(prog)s --apply-patches --target school/prof-socrates          # Single profile only\n"
            "    python3 %(prog)s --apply-patches --target all --manifest custom.toml    # Use a custom manifest file\n"
            "\n"
            "  Docker maintenance (runs 'docker exec' on running containers):\n"
            "    python3 %(prog)s --exec-commands --target all                           # Run commands for all targets\n"
            "    python3 %(prog)s --update-skills --target all                           # Update skills for all targets\n"
            "    python3 %(prog)s --update-plugins --target all                          # Update plugins for all targets\n"
            "    python3 %(prog)s --apply-patches --exec-commands --target samantha      # Patches, then commands\n"
            "    python3 %(prog)s --all --target all                                     # Patches, commands, skills, and plugins\n"
            "    python3 %(prog)s --all --target samantha --dry-run                      # Preview all for one target\n"
            "\n"
            "  Validation mode (manifest checks and Markdown patch linting):\n"
            "    python3 %(prog)s --validate                                             # Validate manifest and all patches\n"
            "    python3 %(prog)s --validate --target samantha                           # Validate one target's patches\n"
            "    python3 %(prog)s --validate patch-soul-samantha.md                      # Lint a single patch file\n"
            "    python3 %(prog)s --validate patch-soul-*.md                             # Lint multiple patch files"
        ),
        usage=(
            "%(prog)s --target TARGET [--manifest PATH] [--apply-patches]\n"
            "                        [--exec-commands] [--update-skills] [--update-plugins]\n"
            "                        [--all] [--dry-run]\n"
            "       %(prog)s --validate [--manifest PATH] [--target TARGET]\n"
            "       %(prog)s --validate <path> [path ...]"
        ),
        epilog=(
            "An explicit action flag is required (--apply-patches, --exec-commands,\n"
            "--update-skills, --update-plugins, --all, or --validate). Execution actions\n"
            "also require --target <name[,name...]> or --target all. Combined actions stop\n"
            "after the first failing stage (patches -> commands -> skills -> plugins).\n"
            "Positional paths are only accepted with --validate."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "With --validate only: optional .md patch file(s) or directory/directories "
            "to lint directly (omit to validate the manifest and all patch files)."
        ),
    )

    manifest_group = parser.add_argument_group("manifest options")
    manifest_group.add_argument(
        "--manifest",
        default=None,
        metavar="PATH",
        help="Path to the declarative TOML manifest (default: manifest.toml next to this script).",
    )
    manifest_group.add_argument(
        "--apply-patches",
        action="store_true",
        help="Apply configuration patches from the manifest to target directories.",
    )
    manifest_group.add_argument(
        "--exec-commands",
        action="store_true",
        help="Run manifest-defined Hermes CLI commands via docker exec across targeted containers/profiles.",
    )
    manifest_group.add_argument(
        "--update-skills",
        action="store_true",
        help="Run 'skills update' via docker exec across targeted containers/profiles.",
    )
    manifest_group.add_argument(
        "--update-plugins",
        action="store_true",
        help="Run 'plugins update -y' via docker exec across targeted containers/profiles.",
    )
    manifest_group.add_argument(
        "--all",
        action="store_true",
        help=(
            "Run --apply-patches, --exec-commands, --update-skills, and --update-plugins "
            "(stops on first failing stage)."
        ),
    )
    manifest_group.add_argument(
        "--target",
        action="append",
        metavar="TARGET",
        help=(
            "Destination [targets] key(s) or 'all', e.g. --target samantha, "
            "--target samantha,samantha/librarian, or --target all "
            "(required for execution actions; optional with --validate; "
            "repeatable or comma-separated; exact match with no implicit profile expansion)."
        ),
    )
    manifest_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview patch operations and docker commands without modifying files or executing Docker.",
    )

    validation_group = parser.add_argument_group("validation options")
    validation_group.add_argument(
        "--validate",
        action="store_true",
        help=(
            "Validate manifest.toml and lint patch files without making changes. "
            "When given file or directory paths, lint only those .md patch files."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = sys.argv[1:] if argv is None else argv
    if not raw_argv:
        parser.print_help()
        return 0
    args = parser.parse_args(raw_argv)
    paths = cast(list[str], args.paths)
    manifest_arg = cast(str | None, args.manifest)
    target_arg = cast(list[str] | None, args.target)
    validate_flag = cast(bool, args.validate)
    all_flag = cast(bool, args.all)
    apply_flag = cast(bool, args.apply_patches)
    commands_flag = cast(bool, args.exec_commands)
    skills_flag = cast(bool, args.update_skills)
    plugins_flag = cast(bool, args.update_plugins)
    dry_run_flag = cast(bool, args.dry_run)

    do_patches = all_flag or apply_flag
    do_commands = all_flag or commands_flag
    do_skills = all_flag or skills_flag
    do_plugins = all_flag or plugins_flag
    has_action_flag = do_patches or do_commands or do_skills or do_plugins

    if validate_flag:
        if has_action_flag or dry_run_flag:
            parser.error("--validate cannot be combined with action or --dry-run options.")
        if paths:
            if manifest_arg is not None or target_arg is not None:
                parser.error("--validate with path arguments cannot be combined with --manifest or --target.")
            return run_lint(paths)
    elif paths:
        parser.error("positional path arguments are only allowed with --validate.")

    if not (validate_flag or has_action_flag):
        parser.error(
            "no action specified; pass --apply-patches, --exec-commands, "
            "--update-skills, --update-plugins, --all, or --validate."
        )

    if has_action_flag and target_arg is None:
        parser.error(
            "missing destination target; provide at least one target with "
            f"--target <name[,name...]> or use --target {ALL_TARGETS_SELECTOR}."
        )

    manifest_path = (
        Path(manifest_arg)
        if manifest_arg is not None
        else Path(__file__).resolve().parent / "manifest.toml"
    )

    try:
        manifest = load_manifest(manifest_path)
        targets = filter_targets(manifest.targets, target_arg)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if validate_flag:
        full_manifest_validation = target_arg is None or set(_parse_target_selectors(target_arg)) == {
            ALL_TARGETS_SELECTOR
        }
        print("=== Validating manifest ===")
        manifest_rc = validate_manifest(
            manifest,
            targets,
            show_unreferenced=full_manifest_validation,
            report_parse_errors=False,
        )
        print()
        print("=== Linting patch files ===")
        lint_candidates: dict[Path, Path] = {}
        if full_manifest_validation:
            for p in sorted(manifest.manifest_dir.glob("patch-*.md"), key=lambda item: item.name):
                if p.is_file():
                    lint_candidates[p.resolve()] = p
        for target in targets:
            for patch_file in target.patches:
                p = manifest.manifest_dir / patch_file
                if p.is_file():
                    resolved = p.resolve()
                    if resolved not in lint_candidates:
                        lint_candidates[resolved] = p
        lint_paths = sorted(lint_candidates.values(), key=lambda item: item.name)
        if lint_paths:
            lint_rc = run_lint(lint_paths)
        else:
            if not full_manifest_validation:
                print("No referenced patch files to lint.")
            else:
                print("No patch-*.md files found to lint.")
            lint_rc = 0
        return manifest_rc | lint_rc

    if do_patches:
        rc = apply_patches(manifest, targets, dry_run=dry_run_flag)
        if rc != 0:
            return rc
    if do_commands:
        rc = run_exec_commands(manifest, targets, dry_run=dry_run_flag)
        if rc != 0:
            return rc
    if do_skills:
        rc = run_update_skills(manifest, targets, dry_run=dry_run_flag)
        if rc != 0:
            return rc
    if do_plugins:
        rc = run_update_plugins(manifest, targets, dry_run=dry_run_flag)
        if rc != 0:
            return rc

    return 0


if __name__ == "__main__":
    sys.exit(main())

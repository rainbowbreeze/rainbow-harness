#!/usr/bin/env python3
"""
Configuration Editor and Manifest Runner for Hermes Agent.

Applies YAML-frontmatter Markdown patches (individually or from manifest.toml)
by inserting or replacing marker-delimited blocks identified by edit_id, lints
Markdown patch files, validates manifests, and runs optional Docker maintenance
commands across Hermes instances and profiles.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Literal, TypedDict, cast

Severity = Literal["ERROR", "WARN"]

ALLOWED_FRONTMATTER_KEYS: set[str] = {"edit_id", "filename"}
ALLOWED_TOP_KEYS: set[str] = {"base_dir", "docker", "defaults", "targets"}
ALLOWED_DOCKER_KEYS: set[str] = {"command", "default_cli", "web_backends"}
ALLOWED_DEFAULTS_KEYS: set[str] = {"all"}
EDIT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
PATCH_MD_NAME_RE = re.compile(r"^patch-[a-z0-9]+-[a-z0-9][a-z0-9_-]*\.md$")
PREFIX_EXPECTED_FILENAME: dict[str, tuple[str, Severity]] = {
    "patch-soul-": ("SOUL.md", "ERROR"),
    "patch-agents-": ("AGENTS.md", "ERROR"),
    "patch-env-": (".env", "ERROR"),
    "patch-config-": ("config.yaml", "WARN"),
}
PERSONA_REQUIRED_SECTIONS: tuple[str, ...] = ("Identity", "Voice & Tone", "Core Principles", "Boundaries")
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
class DockerConfig:
    command: list[str]
    default_cli: str
    web_backends: dict[str, str]


@dataclass(frozen=True)
class Target:
    name: str
    instance: str
    profile: str | None
    raw_dir: str
    directory: Path
    container: str
    cli: str
    patches: list[str]


@dataclass(frozen=True)
class Manifest:
    manifest_dir: Path
    base_dir: Path
    docker: DockerConfig
    targets: list[Target]


# Add abundant comments in the source file as requested by user rule.

def get_markers(filepath: str, edit_id: str) -> tuple[str, str]:
    """
    Returns the appropriate begin and end markers based on the file extension.
    Supported extensions: .yml, .env, .json, .md
    """
    ext = os.path.splitext(filepath)[1].lower()
    if ext in ['.yml', '.yaml', '.env', '.conf', '.sh', '.py']:
        return f"# BEGIN {edit_id}", f"# END {edit_id}"
    elif ext in ['.json', '.js', '.ts']:
        return f"// BEGIN {edit_id}", f"// END {edit_id}"
    elif ext in ['.md', '.html', '.xml']:
        return f"<!-- BEGIN {edit_id} -->", f"<!-- END {edit_id} -->"
    else:
        # Default to '#' if unknown
        return f"# BEGIN {edit_id}", f"# END {edit_id}"

def process_file(filepath: str, edit_id: str, config_content: str, dry_run: bool = False) -> bool:
    """
    Reads the file, looks for the edit ID block.
    If it exists, replaces it with the new content.
    If not, appends the new content to the end of the file.
    """
    begin_marker, end_marker = get_markers(filepath, edit_id)
    
    stripped_content = config_content.strip('\n')
    if stripped_content.strip():
        core_block = f"{begin_marker}\n{stripped_content}\n{end_marker}"
    else:
        core_block = f"{begin_marker}\n{end_marker}"
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        # Insert error handling block as requested by user rule.
        print(f"- Error reading file {filepath}: {e}")
        return False

    escaped_begin = re.escape(begin_marker)
    escaped_end = re.escape(end_marker)
    
    # Match just the block itself without consuming surrounding whitespace
    pattern = re.compile(rf"{escaped_begin}.*?{escaped_end}", re.DOTALL)
    
    prefix = "[DRY-RUN] " if dry_run else ""
    if pattern.search(content):
        print(f"- {prefix}Updating existing block in: {filepath}")
        new_content = pattern.sub(core_block, content)
    else:
        print(f"- {prefix}Appending new block to: {filepath}")
        if content:
            if not content.endswith('\n'):
                content += '\n\n'
            elif not content.endswith('\n\n'):
                content += '\n'
        new_content = content + core_block + '\n\n'
        
    # Add a newline after the edited block (at EOF) only if not already present
    if not new_content.endswith('\n'):
        new_content += '\n'

    if dry_run:
        return True

    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(new_content)
        return True
    except Exception as e:
        # Insert error handling block
        print(f"- Error writing to file {filepath}: {e}")
        return False


def _strip_matching_quotes(value: str) -> str:
    """Removes a single pair of matching surrounding single or double quotes."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_frontmatter_patch(lines: list[str]) -> tuple[str, str, str]:
    """
    Parses a patch file using YAML-style frontmatter:
        ---
        edit_id: <id>
        filename: <target>
        ---
        <raw payload until EOF>
    """
    target_filename: str | None = None
    edit_id: str | None = None
    closing_index: int | None = None

    for idx in range(1, len(lines)):
        stripped = lines[idx].strip()
        if stripped == '---':
            closing_index = idx
            break
        if not stripped or stripped.startswith('#'):
            continue
        if ':' not in stripped:
            raise ValueError(f"Invalid frontmatter line (expected 'key: value'): {stripped}")
        key, raw_value = stripped.split(':', 1)
        key = key.strip()
        value = _strip_matching_quotes(raw_value.strip())
        if key == 'filename':
            target_filename = value
        elif key == 'edit_id':
            edit_id = value

    if closing_index is None:
        raise ValueError("Unclosed YAML frontmatter '---' block in input file.")

    body = "".join(lines[closing_index + 1:])
    if not target_filename or not edit_id:
        raise ValueError("Missing 'filename' or 'edit_id' in frontmatter patch file.")

    if not body.strip():
        return target_filename, edit_id, ""

    return target_filename, edit_id, body.strip('\n') + '\n'


def parse_patch_file(input_config_path: str) -> tuple[str, str, str]:
    """
    Parses a YAML-frontmatter Markdown patch file and returns
    (target_filename, edit_id, config_content). The body may be empty.
    Raises ValueError if frontmatter or required fields are missing.
    """
    with open(input_config_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    if not lines or lines[0].lstrip('\ufeff').strip() != '---':
        raise ValueError("Patch file must start with YAML frontmatter ('---').")

    return _parse_frontmatter_patch(lines)


def apply_parsed_patch(
    target_filename: str,
    edit_id: str,
    config_content: str,
    search_dir: str,
    dry_run: bool = False,
) -> int:
    """
    Applies a parsed patch to target_filename directly inside search_dir
    if it exists. Returns the count of modified files (0 or 1).
    """
    filepath = os.path.join(search_dir, target_filename)
    if os.path.isfile(filepath) and process_file(filepath, edit_id, config_content, dry_run=dry_run):
        return 1
    return 0

def _display_path(filepath: str) -> str:
    """Returns a concise relative path when inside cwd, otherwise the original path."""
    abs_path = os.path.abspath(filepath)
    cwd = os.getcwd()
    try:
        rel = os.path.relpath(abs_path, cwd)
    except ValueError:
        return filepath
    return filepath if rel.startswith("..") else rel


def _lint_soul_sections(
    display_path: str,
    h2_headings: list[tuple[int, str]],
    h2_sections: dict[str, list[tuple[int, str]]],
    issues: list[LintIssue],
) -> None:
    """Validates SOUL.md persona (at least the 4 required sections) or shared trait (1-section) structure."""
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
            "(expected either a single '## <Trait Name>' section or at least the four persona sections: "
            + ", ".join(PERSONA_REQUIRED_SECTIONS) + ").",
        ))


def lint_md_patch(filepath: str) -> tuple[list[LintIssue], PatchMetadata]:
    """
    Validates the format of a YAML-frontmatter Markdown (.md) patch file.
    Returns (issues, metadata) where metadata is a dict containing parsed
    'edit_id', 'edit_id_line', and 'filename' (values may be None on error).
    """
    display_path = _display_path(filepath)
    issues: list[LintIssue] = []
    metadata: PatchMetadata = {"edit_id": None, "edit_id_line": 1, "filename": None}

    basename = os.path.basename(filepath)
    if not basename.lower().endswith(".md"):
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            f"Expected a .md patch file, got '{basename}'.",
        ))
        return issues, metadata

    if not PATCH_MD_NAME_RE.match(basename):
        issues.append(LintIssue(
            display_path, 1, "WARN",
            f"Filename '{basename}' does not follow the 'patch-<type>-<name>.md' convention.",
        ))

    try:
        with open(filepath, "rb") as f:
            raw = f.read()
    except OSError as e:
        issues.append(LintIssue(display_path, 1, "ERROR", f"Cannot read file: {e}"))
        return issues, metadata

    if not raw:
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            "File is empty; expected YAML frontmatter starting with '---'.",
        ))
        return issues, metadata

    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append(LintIssue(display_path, 1, "WARN", "File contains a UTF-8 BOM; remove it."))
        raw = raw[3:]

    if b"\r\n" in raw or b"\r" in raw:
        issues.append(LintIssue(display_path, 1, "WARN", "File uses CR/CRLF line endings; prefer LF."))

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        issues.append(LintIssue(display_path, 1, "ERROR", f"File is not valid UTF-8: {e}"))
        return issues, metadata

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

    # --- Frontmatter validation ---
    if not lines or lines[0].strip() != "---":
        issues.append(LintIssue(
            display_path, 1, "ERROR",
            "File must start with YAML frontmatter ('---') on line 1.",
        ))
        return issues, metadata

    closing_index: int | None = None
    seen_keys: set[str] = set()
    edit_id: str | None = None
    target_filename: str | None = None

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
            edit_id = value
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
            target_filename = value
            metadata["filename"] = value or None
            if not value:
                issues.append(LintIssue(display_path, line_no, "ERROR", "Frontmatter 'filename' cannot be empty."))
            elif "/" in value or "\\" in value or value in (".", ".."):
                issues.append(LintIssue(
                    display_path, line_no, "ERROR",
                    f"Frontmatter 'filename' must be a bare filename, not a path: '{value}'.",
                ))

    if closing_index is None:
        issues.append(LintIssue(display_path, 1, "ERROR", "Unclosed YAML frontmatter '---' block."))
        return issues, metadata

    if "edit_id" not in seen_keys:
        issues.append(LintIssue(display_path, 1, "ERROR", "Missing required frontmatter key 'edit_id'."))
    if "filename" not in seen_keys:
        issues.append(LintIssue(display_path, 1, "ERROR", "Missing required frontmatter key 'filename'."))

    if target_filename:
        for prefix, (expected_name, severity) in PREFIX_EXPECTED_FILENAME.items():
            if basename.startswith(prefix) and target_filename != expected_name:
                issues.append(LintIssue(
                    display_path, 1, severity,
                    f"File '{basename}' targets '{target_filename}', expected '{expected_name}' for '{prefix}*' patches.",
                ))
                break

    # --- Body validation ---
    body_start_idx = closing_index + 1
    body_lines = lines[body_start_idx:]
    # Trim trailing blank lines for body checks (already reported above).
    while body_lines and body_lines[-1].strip() == "":
        body_lines.pop()

    if not body_lines:
        # Empty patch bodies are allowed for intentional placeholder files.
        issues.sort(key=lambda i: (i.line, 0 if i.severity == "ERROR" else 1))
        return issues, metadata

    if body_lines[0].strip() != "":
        issues.append(LintIssue(
            display_path, body_start_idx + 1, "WARN",
            "Expected a blank line after closing '---' frontmatter delimiter.",
        ))

    if edit_id and target_filename:
        begin_marker, end_marker = get_markers(target_filename, edit_id)
        for offset, line in enumerate(body_lines):
            line_no = body_start_idx + 1 + offset
            for marker in (begin_marker, end_marker):
                if marker in line:
                    issues.append(LintIssue(
                        display_path, line_no, "ERROR",
                        f"Body must not contain its own block marker '{marker}'.",
                    ))

    is_soul_target = target_filename == "SOUL.md" or (
        not target_filename and basename.startswith("patch-soul-")
    )
    is_markdown_target = (
        (target_filename is not None and target_filename.lower().endswith(".md"))
        or (not target_filename and (basename.startswith("patch-soul-") or basename.startswith("patch-agents-")))
    )

    if not is_markdown_target:
        return issues, metadata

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

    issues.sort(key=lambda i: (i.line, 0 if i.severity == "ERROR" else 1))
    return issues, metadata


def _collect_md_patch_files(paths: list[str]) -> tuple[list[str], list[LintIssue]]:
    """Expands file and directory paths into a deduplicated list of .md patch files."""
    if not paths:
        paths = [os.path.dirname(os.path.abspath(__file__))]

    collected: list[str] = []
    seen: set[str] = set()
    missing_errors: list[LintIssue] = []

    for raw_path in paths:
        if os.path.isfile(raw_path):
            abs_path = os.path.abspath(raw_path)
            if abs_path not in seen:
                seen.add(abs_path)
                collected.append(raw_path)
        elif os.path.isdir(raw_path):
            for name in sorted(os.listdir(raw_path)):
                if name.startswith("patch-") and name.endswith(".md"):
                    full = os.path.join(raw_path, name)
                    if not os.path.isfile(full):
                        continue
                    abs_path = os.path.abspath(full)
                    if abs_path not in seen:
                        seen.add(abs_path)
                        collected.append(full)
        else:
            missing_errors.append(LintIssue(raw_path, 1, "ERROR", f"Path not found: {raw_path}"))

    return collected, missing_errors


def run_lint(paths: list[str]) -> int:
    """Lints Markdown patch files, prints diagnostics, and returns an exit code."""
    files, all_issues = _collect_md_patch_files(paths)

    if not files and not all_issues:
        print("No patch-*.md files found to lint.")
        return 0

    seen_ids: dict[tuple[str, str], str] = {}  # (filename, edit_id) -> display_path
    for filepath in files:
        issues, metadata = lint_md_patch(filepath)
        all_issues.extend(issues)

        edit_id = metadata["edit_id"]
        target_filename = metadata["filename"]
        if edit_id and target_filename:
            key = (target_filename, edit_id)
            display_path = _display_path(filepath)
            if key in seen_ids:
                all_issues.append(LintIssue(
                    display_path, metadata["edit_id_line"], "WARN",
                    f"Duplicate edit_id '{edit_id}' for '{target_filename}' (also in '{seen_ids[key]}').",
                ))
            else:
                seen_ids[key] = display_path

    for issue in all_issues:
        print(issue.format())

    error_count = sum(1 for i in all_issues if i.severity == "ERROR")
    warn_count = sum(1 for i in all_issues if i.severity == "WARN")
    print(f"Linted {len(files)} file(s): {error_count} error(s), {warn_count} warning(s).")
    return 1 if error_count else 0


def run_single_patch(input_config_path: str, search_dir: str, dry_run: bool = False) -> int:
    """Applies a single patch file to a target directory and returns an exit code."""
    if not os.path.isfile(input_config_path):
        print(f"Error: Input configuration file not found: {input_config_path}", file=sys.stderr)
        return 1

    if not os.path.isdir(search_dir):
        print(f"Error: Search directory not found: {search_dir}", file=sys.stderr)
        return 1

    try:
        target_filename, edit_id, config_content = parse_patch_file(input_config_path)
    except Exception as e:
        print(f"Error parsing input file: {e}", file=sys.stderr)
        return 1

    print(f"Target filename: {target_filename}")
    print(f"Edit ID: {edit_id}")
    print(f"Starting search in: {search_dir}")

    files_modified = apply_parsed_patch(
        target_filename, edit_id, config_content, search_dir, dry_run=dry_run
    )

    print(f"Process complete. Modified {files_modified} file(s).")
    print()
    return 0


# --- Manifest loading, validation, and execution ---


def _load_toml(path: Path) -> dict[str, object]:
    """Loads a TOML file, importing tomllib (or tomli on Python < 3.11) lazily."""
    if sys.version_info >= (3, 11):
        import tomllib
    else:
        try:
            import tomli as tomllib  # pyright: ignore[reportMissingImports]
        except ModuleNotFoundError as e:
            raise ValueError(
                "Python 3.11+ (stdlib 'tomllib') or 'tomli' is required to parse manifest.toml."
            ) from e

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


def _parse_target_key(key: str) -> tuple[str, str | None]:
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
    except Exception as e:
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
    default_cli = raw_docker.get("default_cli", "hermes")
    if not isinstance(default_cli, str) or not default_cli:
        raise ValueError("[docker].default_cli must be a non-empty string.")
    raw_backends = _as_optional_table(raw_docker.get("web_backends"), "[docker.web_backends]")
    web_backends = {k: str(v) for k, v in raw_backends.items()}
    docker_cfg = DockerConfig(
        command=docker_cmd,
        default_cli=default_cli,
        web_backends=web_backends,
    )

    # Parse [defaults]
    raw_defaults = _as_optional_table(data.get("defaults"), "[defaults]")
    _check_unknown_keys(raw_defaults, ALLOWED_DEFAULTS_KEYS, "[defaults]")
    default_patches = _as_optional_str_list(raw_defaults.get("all"), "[defaults].all")

    # Parse [targets]
    raw_targets = _as_optional_table(data.get("targets"), "[targets]")
    if not raw_targets:
        raise ValueError("[targets] must be a non-empty table.")

    targets: list[Target] = []
    for target_key, raw_patches in raw_targets.items():
        instance, profile = _parse_target_key(target_key)
        target_patches = _as_str_list(raw_patches, f'[targets."{target_key}"]')
        container = f"hermes-{instance}"
        if profile is None:
            rel_target = Path(f"hermes-{instance}")
            cli = docker_cfg.default_cli
        else:
            rel_target = Path(f"hermes-{instance}") / "profiles" / profile
            cli = profile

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
            )
        )

    return Manifest(
        manifest_dir=manifest_dir,
        base_dir=base_dir,
        docker=docker_cfg,
        targets=targets,
    )


def filter_targets(targets: list[Target], only_filters: list[str] | None) -> list[Target]:
    if not only_filters:
        return targets

    selectors: list[str] = []
    for raw in only_filters:
        for item in raw.split(","):
            item = item.strip().strip("/")
            if not item:
                continue
            if item.startswith("hermes-"):
                item = item[len("hermes-"):]
            selectors.append(item)

    if not selectors:
        return targets

    matched: list[Target] = []
    unmatched: list[str] = []

    for selector in selectors:
        found = False
        for target in targets:
            if target.name == selector or target.instance == selector:
                found = True
                if target not in matched:
                    matched.append(target)
        if not found:
            unmatched.append(selector)

    if unmatched:
        valid = ", ".join(t.name for t in targets)
        raise ValueError(
            f"Unknown --only target(s): {', '.join(unmatched)}\nValid targets: {valid}"
        )

    return matched


def validate_manifest(manifest: Manifest, targets: list[Target]) -> int:
    errors = 0
    parsed_cache: dict[str, tuple[str, str, str]] = {}
    referenced_files: set[str] = set()

    for target in targets:
        seen_blocks: dict[tuple[str, str], str] = {}
        for patch_file in target.patches:
            referenced_files.add(patch_file)
            patch_path = manifest.manifest_dir / patch_file
            if not patch_path.is_file():
                print(f"[ERROR] {target.name}: missing patch '{patch_file}'", file=sys.stderr)
                errors += 1
                continue

            if patch_file not in parsed_cache:
                try:
                    parsed_cache[patch_file] = parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"[ERROR] {target.name}: invalid patch '{patch_file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, _ = parsed_cache[patch_file]
            block_key = (target_filename, edit_id)
            if block_key in seen_blocks:
                print(
                    f"[ERROR] {target.name}: duplicate block ({target_filename}, {edit_id}) "
                    f"from '{seen_blocks[block_key]}' and '{patch_file}'",
                    file=sys.stderr,
                )
                errors += 1
            else:
                seen_blocks[block_key] = patch_file

    print(
        f"Validated {len(targets)} target(s) and {len(parsed_cache)} patch file(s) "
        f"({errors} error(s))."
    )

    all_patch_files = {p.name for p in manifest.manifest_dir.glob("patch-*.md")}
    unreferenced = sorted(all_patch_files - referenced_files)
    if unreferenced:
        print(f"Unreferenced patch-*.md files ({len(unreferenced)}): {', '.join(unreferenced)}")

    legacy_txt_files = sorted(p.name for p in manifest.manifest_dir.glob("patch-*.txt"))
    if legacy_txt_files:
        print(
            f"Legacy patch-*.txt files found ({len(legacy_txt_files)}); "
            f"migrate to .md with YAML frontmatter: {', '.join(legacy_txt_files)}"
        )

    return 1 if errors else 0


def apply_patches(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    parsed_cache: dict[str, tuple[str, str, str]] = {}
    patches_run = 0
    files_modified = 0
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
            patch_path = manifest.manifest_dir / patch_file
            if not patch_path.is_file():
                print(f"- [ERROR] Patch not found: {patch_file}", file=sys.stderr)
                errors += 1
                continue

            if patch_file not in parsed_cache:
                try:
                    parsed_cache[patch_file] = parse_patch_file(str(patch_path))
                except Exception as e:
                    print(f"- [ERROR] Failed to parse '{patch_file}': {e}", file=sys.stderr)
                    errors += 1
                    continue

            target_filename, edit_id, config_content = parsed_cache[patch_file]
            print(f"Patch: {patch_file} -> {target_filename} ({edit_id})")
            modified = apply_parsed_patch(
                target_filename,
                edit_id,
                config_content,
                str(target.directory),
                dry_run=dry_run,
            )
            patches_run += 1
            files_modified += modified
        print()

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Patch summary: {patches_run} patch step(s) executed, "
        f"{files_modified} file(s) modified, {skipped_dirs} missing dir(s) skipped, "
        f"{errors} error(s)."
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
        except FileNotFoundError:
            print(f"[ERROR] Command not found: '{cmd[0]}'", file=sys.stderr)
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
        (t.name, [*manifest.docker.command, t.container, t.cli, "skills", "update"])
        for t in targets
    ]
    return _run_docker_commands(commands, dry_run=dry_run)


def run_set_web_backends(manifest: Manifest, targets: list[Target], dry_run: bool = False) -> int:
    print("=== Configuring web backends ===")
    if not manifest.docker.web_backends:
        print("No [docker.web_backends] configured in manifest.")
        return 0

    commands: list[tuple[str, list[str]]] = []
    for t in targets:
        for key, value in manifest.docker.web_backends.items():
            config_key = key if "." in key else f"web.{key}"
            commands.append(
                (t.name, [*manifest.docker.command, t.container, t.cli, "config", "set", config_key, value])
            )
    return _run_docker_commands(commands, dry_run=dry_run)


# --- CLI ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Apply Hermes Agent configuration patches (from manifest.toml or a single\n"
            "patch file), run Docker maintenance commands, or validate manifests and\n"
            "Markdown patch files. Running with no arguments displays this help and\n"
            "executes nothing.\n"
            "\n"
            "Examples:\n"
            "  Manifest mode (requires an explicit action flag):\n"
            "    python3 %(prog)s --apply-patches                              # Apply all manifest patches\n"
            "    python3 %(prog)s --apply-patches --dry-run                    # Preview patch changes\n"
            "    python3 %(prog)s --apply-patches --only samantha              # One instance and its profiles\n"
            "    python3 %(prog)s --apply-patches --only samantha,gasbuddy     # Multiple instances\n"
            "    python3 %(prog)s --apply-patches --only school/prof-socrates  # Single profile only\n"
            "    python3 %(prog)s --apply-patches --manifest custom.toml       # Use a custom manifest file\n"
            "\n"
            "  Docker maintenance (runs 'docker exec' on running containers):\n"
            "    python3 %(prog)s --update-skills                              # Update skills for all targets\n"
            "    python3 %(prog)s --set-web-backends                           # Set web search/extract backends\n"
            "    python3 %(prog)s --apply-patches --update-skills              # Patches and skills together\n"
            "    python3 %(prog)s --all                                        # Patches, skills, and backends\n"
            "    python3 %(prog)s --all --only samantha --dry-run              # Preview all for one instance\n"
            "\n"
            "  Validation mode (manifest checks and Markdown patch linting):\n"
            "    python3 %(prog)s --validate                                   # Validate manifest and all patches\n"
            "    python3 %(prog)s --validate --only samantha                   # Validate one instance's patches\n"
            "    python3 %(prog)s --validate patch-soul-samantha.md            # Lint a single patch file\n"
            "    python3 %(prog)s --validate patch-soul-*.md                   # Lint multiple patch files\n"
            "\n"
            "  Single-patch mode:\n"
            "    python3 %(prog)s patch-env-searxng.md ../hermes-school\n"
            "    python3 %(prog)s --dry-run patch-soul-samantha.md ../hermes-samantha"
        ),
        usage=(
            "%(prog)s [--manifest PATH] [--apply-patches] [--update-skills]\n"
            "                        [--set-web-backends] [--all] [--only TARGET]\n"
            "                        [--dry-run]\n"
            "       %(prog)s --validate [--manifest PATH] [--only TARGET]\n"
            "       %(prog)s --validate <path> [path ...]\n"
            "       %(prog)s [--dry-run] <patch-file> <target-dir>"
        ),
        epilog=(
            "Manifest mode requires an explicit action flag (--apply-patches,\n"
            "--update-skills, --set-web-backends, --all, or --validate). Conflicting\n"
            "mode flags (for example --validate with --all, or single-patch arguments\n"
            "with --only) exit with an error."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "In single-patch mode: <patch-file> <target-dir>. "
            "In --validate mode: optional .md patch file(s) or directory/directories "
            "to lint directly (omit to validate the manifest and all patch-*.md files)."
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
        "--update-skills",
        action="store_true",
        help="Run 'skills update' via docker exec across targeted containers/profiles.",
    )
    manifest_group.add_argument(
        "--set-web-backends",
        action="store_true",
        help="Configure web search/extract backends via docker exec across targeted containers/profiles.",
    )
    manifest_group.add_argument(
        "--all",
        action="store_true",
        help="Run --apply-patches, --update-skills, and --set-web-backends.",
    )
    manifest_group.add_argument(
        "--only",
        action="append",
        metavar="TARGET",
        help=(
            "Limit manifest operations to specific instance(s) or profile(s), e.g. "
            "--only samantha or --only school/prof-socrates (repeatable or comma-separated)."
        ),
    )

    validation_group = parser.add_argument_group("validation options")
    validation_group.add_argument(
        "--validate",
        action="store_true",
        help=(
            "Validate manifest.toml and lint patch-*.md files without making changes. "
            "When given file or directory paths, lint only those .md patch files."
        ),
    )

    shared_group = parser.add_argument_group("shared options")
    shared_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview patch operations and docker commands without modifying files or executing Docker.",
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
    only_arg = cast(list[str] | None, args.only)
    validate_flag = cast(bool, args.validate)
    all_flag = cast(bool, args.all)
    apply_flag = cast(bool, args.apply_patches)
    skills_flag = cast(bool, args.update_skills)
    backends_flag = cast(bool, args.set_web_backends)
    dry_run_flag = cast(bool, args.dry_run)

    do_patches = all_flag or apply_flag
    do_skills = all_flag or skills_flag
    do_backends = all_flag or backends_flag
    has_action_flag = do_patches or do_skills or do_backends
    has_manifest_flag = any((
        manifest_arg is not None,
        only_arg is not None,
        validate_flag,
        has_action_flag,
    ))

    if validate_flag:
        if has_action_flag or dry_run_flag:
            parser.error("--validate cannot be combined with action or --dry-run options.")
        if paths:
            if manifest_arg is not None or only_arg is not None:
                parser.error("--validate with path arguments cannot be combined with --manifest or --only.")
            return run_lint(paths)

    if paths:
        if has_manifest_flag:
            parser.error("single-patch mode cannot be combined with manifest options.")
        if len(paths) != 2:
            parser.error("single-patch mode requires exactly 2 arguments: <patch-file> <target-dir>")
        return run_single_patch(paths[0], paths[1], dry_run=dry_run_flag)

    if not (validate_flag or has_action_flag):
        parser.error(
            "no action specified; pass --apply-patches, --update-skills, "
            "--set-web-backends, --all, or --validate."
        )

    manifest_path = (
        Path(manifest_arg)
        if manifest_arg is not None
        else Path(__file__).resolve().parent / "manifest.toml"
    )

    try:
        manifest = load_manifest(manifest_path)
        targets = filter_targets(manifest.targets, only_arg)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if validate_flag:
        print("=== Validating manifest ===")
        manifest_rc = validate_manifest(manifest, targets)
        print()
        print("=== Linting patch files ===")
        if only_arg is not None:
            lint_paths = sorted({
                str(manifest.manifest_dir / p)
                for t in targets
                for p in t.patches
                if (manifest.manifest_dir / p).is_file()
            })
            if lint_paths:
                lint_rc = run_lint(lint_paths)
            else:
                print("No referenced patch files to lint.")
                lint_rc = 0
        else:
            lint_rc = run_lint([str(manifest.manifest_dir)])
        return manifest_rc | lint_rc

    exit_code = 0
    if do_patches:
        exit_code |= apply_patches(manifest, targets, dry_run=dry_run_flag)
    if do_skills:
        exit_code |= run_update_skills(manifest, targets, dry_run=dry_run_flag)
    if do_backends:
        exit_code |= run_set_web_backends(manifest, targets, dry_run=dry_run_flag)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Configuration Editor Script
Edits configuration files by inserting or replacing a block of text identified by an edit ID.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
import re
import sys
from typing import Literal, TypedDict, cast

Severity = Literal["ERROR", "WARN"]

ALLOWED_FRONTMATTER_KEYS: set[str] = {"edit_id", "filename"}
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
    recursive: bool = False,
    dry_run: bool = False,
) -> int:
    """
    Walks search_dir (optionally recursively) and applies a parsed patch to all
    files matching target_filename. Returns the count of modified files.
    """
    files_modified = 0
    for root, dirs, files in os.walk(search_dir):
        for file in files:
            if file == target_filename:
                filepath = os.path.join(root, file)
                if process_file(filepath, edit_id, config_content, dry_run=dry_run):
                    files_modified += 1

        # If recursive flag is NOT set, clear dirs to prevent descending into subdirectories
        if not recursive:
            dirs.clear()

    return files_modified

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


def _collect_md_patch_files(paths: list[str], recursive: bool = False) -> tuple[list[str], list[LintIssue]]:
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
            for root, dirs, files in os.walk(raw_path):
                dirs.sort()
                for name in sorted(files):
                    if name.startswith("patch-") and name.endswith(".md"):
                        full = os.path.join(root, name)
                        abs_path = os.path.abspath(full)
                        if abs_path not in seen:
                            seen.add(abs_path)
                            collected.append(full)
                if not recursive:
                    dirs.clear()
        else:
            missing_errors.append(LintIssue(raw_path, 1, "ERROR", f"Path not found: {raw_path}"))

    return collected, missing_errors


def run_lint(paths: list[str], recursive: bool = False) -> int:
    """Lints Markdown patch files, prints diagnostics, and returns an exit code."""
    files, all_issues = _collect_md_patch_files(paths, recursive=recursive)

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


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Edit configuration files using patch files, or lint Markdown patch files.",
        usage=(
            "%(prog)s [-h] [-r] input_config search_dir\n"
            "       %(prog)s --lint [-r] [path ...]"
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "In apply mode: <input_config> <search_dir>. "
            "In --lint mode: optional .md patch file(s) or directory/directories "
            "(defaults to all patch-*.md files in the script directory)."
        ),
    )
    parser.add_argument("-r", dest="recursive", action="store_true", help="Enable recursive search into subdirectories.")
    parser.add_argument(
        "--lint",
        action="store_true",
        help="Validate the format of Markdown (.md) patch file(s) without applying changes.",
    )

    args = parser.parse_args()
    paths = cast(list[str], args.paths)
    recursive = cast(bool, args.recursive)
    lint_mode = cast(bool, args.lint)

    if lint_mode:
        sys.exit(run_lint(paths, recursive=recursive))

    if len(paths) != 2:
        parser.error("apply mode requires exactly 2 arguments: input_config and search_dir")

    input_config_path, search_dir = paths
    
    # Check if the input file exists
    if not os.path.isfile(input_config_path):
        print(f"Error: Input configuration file not found: {input_config_path}", file=sys.stderr)
        sys.exit(1)
        
    # Check if the directory exists
    if not os.path.isdir(search_dir):
        print(f"Error: Search directory not found: {search_dir}", file=sys.stderr)
        sys.exit(1)
        
    try:
        target_filename, edit_id, config_content = parse_patch_file(input_config_path)
    except Exception as e:
        print(f"Error parsing input file: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Target filename: {target_filename}")
    print(f"Edit ID: {edit_id}")
    print(f"Starting search in: {search_dir}")

    files_modified = apply_parsed_patch(
        target_filename, edit_id, config_content, search_dir, recursive=recursive
    )

    print(f"Process complete. Modified {files_modified} file(s).")
    print()

if __name__ == "__main__":
    main()

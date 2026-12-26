#!/usr/bin/env python3
"""Deterministic CLI manager for the manage-projects skill."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Final, Literal, NoReturn, TypedDict
import unicodedata


PROJECTS_INDEX_HEADER: Final[str] = """# Projects Index

| Project Slug | Status | Description | Project Folder |
|---|---|---|---|

## Project Types
"""

SLUG_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9]{6}-[a-z0-9][a-z0-9_-]*$")
TYPE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_PREFIX_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(?:\d{8}|\d{4}-\d{2}-\d{2})[-_]+")

CommandName = Literal[
    "init",
    "list",
    "create",
    "archive",
    "reactivate",
    "log",
    "save-resource",
    "save-meeting",
]
ProjectStatus = Literal["active", "archived"]


class ProjectRow(TypedDict):
    slug: str
    status: str
    description: str
    folder: str


class ProjectInfo(TypedDict):
    slug: str
    name: str
    status: str
    type: str
    description: str
    start_date: str
    target_date: str
    folder: str
    readme_path: str
    in_index: bool
    meetings: list[str]


class ProjectArgs(argparse.Namespace):
    command: CommandName
    include_archived: bool
    name: str | None
    description: str
    type: str
    start_date: str | None
    target_date: str | None
    status: ProjectStatus
    slug: str | None
    short_description: str | None
    log: str | None
    allow_new_type: bool
    entry: str
    meeting_note: str | None
    source: str
    date: str | None
    link_label: str | None
    title: str
    attendee: list[str]
    summary: str
    body: str | None
    body_file: str | None
    transcript_file: str | None
    merge_file: str | None


def die(message: str) -> NoReturn:
    """Print an error message to stderr and exit with code 1."""
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def get_projects_root() -> Path:
    """Resolve ${BRAIN_PROJECTS_PATH} dynamically from the environment."""
    raw = os.environ.get("BRAIN_PROJECTS_PATH", "").strip()
    if not raw:
        die(
            "BRAIN_PROJECTS_PATH environment variable is not set or empty. "
            "Ask the user to set BRAIN_PROJECTS_PATH before continuing."
        )
    return Path(raw).expanduser().resolve()


def validate_date(value: str, flag_name: str) -> datetime:
    """Validate strict YYYY-MM-DD format."""
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        die(f"{flag_name} must be in YYYY-MM-DD format, got '{value}'.")


def slugify(text: str) -> str:
    """Convert arbitrary text to an ASCII lowercase kebab-case slug."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def normalize_type(value: str) -> str:
    """Normalize and validate a project type slug (lowercase kebab-case)."""
    cleaned = slugify(value)
    if not cleaned or not TYPE_PATTERN.match(cleaned):
        die(f"Invalid project type '{value}'. Expected a lowercase kebab-case slug.")
    return cleaned


def validate_slug_name(slug: str) -> str:
    """Ensure a slug is a safe single directory name without path traversal."""
    cleaned = slug.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or cleaned in {".", "archive"}:
        die(f"Invalid project slug '{slug}'.")
    return cleaned


def yaml_quote(value: str) -> str:
    """Safely double-quote a string for YAML frontmatter."""
    collapsed = " ".join(value.splitlines()).strip()
    escaped = collapsed.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def sanitize_table_cell(value: str) -> str:
    """Sanitize a string so it stays on one line and never breaks a Markdown table."""
    collapsed = " ".join(value.splitlines()).strip()
    return collapsed.replace("|", "/")


def first_sentence(text: str) -> str:
    """Extract a concise one-sentence summary from a description."""
    collapsed = " ".join(text.splitlines()).strip()
    match = re.match(r"^(.+?[.!?])(?:\s|$)", collapsed)
    sentence = match.group(1) if match else collapsed
    return sanitize_table_cell(sentence)


def parse_frontmatter(readme_path: Path) -> dict[str, str]:
    """Parse simple key: value YAML frontmatter from a project's README.md."""
    if not readme_path.is_file():
        return {}
    text = readme_path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}

    data: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        val = raw_val.strip()
        # Strip inline comment outside quotes
        if val.startswith('"'):
            m = re.match(r'^"((?:\\.|[^"\\])*)"', val)
            if m:
                val = m.group(1).replace('\\"', '"').replace("\\\\", "\\")
        elif val.startswith("'"):
            m = re.match(r"^'([^']*)'", val)
            if m:
                val = m.group(1)
        else:
            val = val.split("#", 1)[0].strip()
        data[key.strip()] = val
    return data


def update_frontmatter_field(readme_path: Path, key: str, value: str, quoted: bool = False) -> None:
    """Update a single scalar field inside the leading YAML frontmatter block."""
    text = readme_path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        die(f"{readme_path} does not start with valid YAML frontmatter.")

    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        die(f"{readme_path} has an unterminated YAML frontmatter block.")

    formatted_val = yaml_quote(value) if quoted else value
    new_line = f"{key}: {formatted_val}\n"
    replaced = False
    for i in range(1, end_idx):
        if re.match(rf"^\s*{re.escape(key)}\s*:", lines[i]):
            lines[i] = new_line
            replaced = True
            break
    if not replaced:
        lines.insert(end_idx, new_line)

    readme_path.write_text("".join(lines), encoding="utf-8")


def append_log_entry(readme_path: Path, entry: str, meeting_note: str | None = None) -> str:
    """Strictly append an immutable log line to ## Logs in README.md."""
    cleaned = " ".join(entry.splitlines()).strip()
    if not cleaned:
        die("Log entry cannot be empty.")

    today = datetime.now().strftime("%Y-%m-%d")
    suffix = f" (Meeting note: {meeting_note})" if meeting_note else ""
    log_line = f"- **{today}**: {cleaned}{suffix}"

    text = readme_path.read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"

    if re.search(r"^##\s+Logs\s*$", text, flags=re.MULTILINE):
        text = text.rstrip("\n") + f"\n{log_line}\n"
    else:
        text = text.rstrip("\n") + f"\n\n## Logs\n{log_line}\n"

    readme_path.write_text(text, encoding="utf-8")
    return log_line


def parse_projects_index(index_path: Path) -> tuple[list[ProjectRow], list[str], bool]:
    """Parse projects.md into (rows, project_types, has_types_section)."""
    text = index_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    rows: list[ProjectRow] = []
    project_types: list[str] = []
    has_types_section = False
    in_types_section = False

    for line in lines:
        stripped = line.strip()
        if re.match(r"^##\s+Project Types\s*$", stripped, flags=re.IGNORECASE):
            has_types_section = True
            in_types_section = True
            continue
        if in_types_section and stripped.startswith("## "):
            in_types_section = False
            continue

        if in_types_section:
            m = re.match(r"^[-*]\s+(.+?)\s*$", stripped)
            if m:
                t = slugify(m.group(1))
                if t and t not in project_types:
                    project_types.append(t)
            continue

        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) < 4:
                continue
            # Skip header and separator rows
            if cells[0].lower() == "project slug" or all(set(c) <= set("-: ") for c in cells):
                continue
            slug_cell = cells[0]
            link_match = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", slug_cell)
            slug = link_match.group(1).strip() if link_match else slug_cell.strip()
            rows.append(
                {
                    "slug": slug,
                    "status": cells[1].strip(),
                    "description": cells[2].strip(),
                    "folder": cells[3].strip(),
                }
            )

    return rows, project_types, has_types_section


def write_projects_index(index_path: Path, rows: Sequence[ProjectRow], project_types: Sequence[str]) -> None:
    """Deterministically serialize projects.md with table and ## Project Types."""
    out = [
        "# Projects Index",
        "",
        "| Project Slug | Status | Description | Project Folder |",
        "|---|---|---|---|",
    ]
    for row in rows:
        slug = row["slug"]
        status = row["status"]
        desc = sanitize_table_cell(row["description"])
        folder = row["folder"]
        out.append(f"| [{slug}]({folder}) | {status} | {desc} | {folder} |")

    out.extend(["", "## Project Types"])
    seen: set[str] = set()
    for ptype in project_types:
        cleaned = slugify(ptype)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(f"- {cleaned}")

    index_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def discover_disk_types(root: Path) -> list[str]:
    """Scan existing active and archived project READMEs for project_type values."""
    discovered: list[str] = []
    search_roots = [root, root / "archive"]
    for base in search_roots:
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            if not entry.is_dir() or entry.name == "archive" or entry.name.startswith("."):
                continue
            fm = parse_frontmatter(entry / "README.md")
            raw_type = fm.get("project_type", "").strip()
            if raw_type:
                cleaned = slugify(raw_type)
                if cleaned and cleaned not in discovered:
                    discovered.append(cleaned)
    return discovered


def ensure_bootstrapped(root: Path) -> list[str]:
    """Ensure ${BRAIN_PROJECTS_PATH}, archive/, and projects.md (with ## Project Types) exist."""
    created: list[str] = []
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
        created.append(str(root))

    archive_dir = root / "archive"
    if not archive_dir.exists():
        archive_dir.mkdir(parents=True, exist_ok=True)
        created.append(str(archive_dir))

    index_path = root / "projects.md"
    if not index_path.exists():
        index_path.write_text(PROJECTS_INDEX_HEADER, encoding="utf-8")
        created.append(str(index_path))
    else:
        rows, _types, has_types = parse_projects_index(index_path)
        if not has_types:
            seeded = discover_disk_types(root)
            write_projects_index(index_path, rows, seeded)

    return created


def locate_project_dir(root: Path, slug: str) -> tuple[Path, bool]:
    """Find a project folder in active root or archive/. Returns (path, is_archived)."""
    safe_slug = validate_slug_name(slug)
    active_dir = root / safe_slug
    archived_dir = root / "archive" / safe_slug
    if active_dir.is_dir():
        return active_dir, False
    if archived_dir.is_dir():
        return archived_dir, True
    die(f"Project '{safe_slug}' not found in {root} or {root / 'archive'}.")


def next_dated_filename(directory: Path, date_compact: str, stem_slug: str, suffix: str) -> Path:
    """Compute a collision-safe YYYYMMDD-<slug><suffix> path inside directory."""
    candidate = directory / f"{date_compact}-{stem_slug}{suffix}"
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        candidate = directory / f"{date_compact}-{stem_slug}-{idx}{suffix}"
        if not candidate.exists():
            return candidate
        idx += 1


def upsert_section_bullet(
    readme_path: Path,
    section_heading: str,
    bullet_line: str,
    match_substring: str | None = None,
    insert_before: str = "## Logs",
) -> None:
    """Insert or update a bullet under a given ## Section in README.md."""
    text = readme_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    sec_idx: int | None = None
    for i, line in enumerate(lines):
        if line.strip() == section_heading:
            sec_idx = i
            break

    if sec_idx is None:
        # Insert the missing section right before insert_before (or at EOF)
        target_idx = len(lines)
        for i, line in enumerate(lines):
            if line.strip() == insert_before:
                target_idx = i
                break
        new_block = [section_heading, bullet_line, ""]
        lines[target_idx:target_idx] = new_block
        readme_path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        return

    # Find end of section (next ## heading or EOF)
    end_idx = len(lines)
    for i in range(sec_idx + 1, len(lines)):
        if lines[i].startswith("## "):
            end_idx = i
            break

    if match_substring:
        for i in range(sec_idx + 1, end_idx):
            if match_substring in lines[i]:
                lines[i] = bullet_line
                readme_path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
                return

    # Insert before trailing blank lines of the section
    insert_at = end_idx
    while insert_at > sec_idx + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    lines.insert(insert_at, bullet_line)
    readme_path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


# --- Subcommand Handlers ---


def cmd_init(_args: ProjectArgs) -> None:
    root = get_projects_root()
    created = ensure_bootstrapped(root)
    print(
        json.dumps(
            {
                "status": "ok",
                "projects_path": str(root),
                "created": created,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_list(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    index_path = root / "projects.md"
    rows, project_types, _ = parse_projects_index(index_path)

    rows_by_slug: dict[str, ProjectRow] = {r["slug"]: r for r in rows}

    disk_active = sorted(
        entry.name
        for entry in root.iterdir()
        if entry.is_dir() and entry.name != "archive" and not entry.name.startswith(".")
    )
    archive_dir = root / "archive"
    disk_archived = (
        sorted(entry.name for entry in archive_dir.iterdir() if entry.is_dir() and not entry.name.startswith("."))
        if archive_dir.is_dir()
        else []
    )

    missing_from_index = [s for s in disk_active if s not in rows_by_slug]
    stale_in_index: list[str] = []
    status_mismatches: list[str] = []

    for row in rows:
        slug = row["slug"]
        in_active = slug in disk_active
        in_archived = slug in disk_archived
        if not in_active and not in_archived:
            stale_in_index.append(slug)
        elif in_active and row["status"].lower() == "archived":
            status_mismatches.append(f"{slug}: folder is active on disk but marked archived in projects.md")
        elif in_archived and row["status"].lower() != "archived":
            status_mismatches.append(
                f"{slug}: folder is in archive/ on disk but marked '{row['status']}' in projects.md"
            )

    def build_project_info(slug: str, archived: bool) -> ProjectInfo:
        folder_path = (root / "archive" / slug) if archived else (root / slug)
        readme_path = folder_path / "README.md"
        fm = parse_frontmatter(readme_path)
        row = rows_by_slug.get(slug)
        meetings_dir = folder_path / "meetings"
        meeting_files = (
            sorted(p.name for p in meetings_dir.iterdir() if p.is_file() and p.suffix == ".md")
            if meetings_dir.is_dir()
            else []
        )
        row_status = row["status"] if row is not None else ""
        row_description = row["description"] if row is not None else ""
        return {
            "slug": slug,
            "name": fm.get("project_name", slug),
            "status": row_status or fm.get("project_status") or ("archived" if archived else "active"),
            "type": fm.get("project_type") or "Unknown",
            "description": row_description or fm.get("project_description", ""),
            "start_date": fm.get("project_start_date", ""),
            "target_date": fm.get("project_target_date", ""),
            "folder": f"./archive/{slug}/" if archived else f"./{slug}/",
            "readme_path": str(readme_path),
            "in_index": slug in rows_by_slug,
            "meetings": meeting_files,
        }

    projects: list[ProjectInfo] = [build_project_info(s, archived=False) for s in disk_active]
    if args.include_archived:
        projects.extend(build_project_info(s, archived=True) for s in disk_archived)

    print(
        json.dumps(
            {
                "projects_path": str(root),
                "projects": projects,
                "project_types": project_types,
                "discrepancies": {
                    "missing_from_index": missing_from_index,
                    "stale_in_index": stale_in_index,
                    "status_mismatches": status_mismatches,
                },
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_create(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    index_path = root / "projects.md"

    if args.name is None or args.log is None:
        die("--name and --log are required.")

    start_date = args.start_date or datetime.now().strftime("%Y-%m-%d")
    start_dt = validate_date(start_date, "--start-date")
    if args.target_date:
        validate_date(args.target_date, "--target-date")

    proj_type = normalize_type(args.type)
    rows, project_types, _ = parse_projects_index(index_path)

    type_is_new = proj_type not in project_types
    if type_is_new and not args.allow_new_type:
        existing_str = ", ".join(project_types) if project_types else "(none yet)"
        die(
            f"Project type '{proj_type}' is not in ## Project Types (existing: {existing_str}). "
            "Ask the user to confirm creating this new type, then re-run with --allow-new-type."
        )

    if args.slug:
        slug = validate_slug_name(args.slug)
        if not SLUG_PATTERN.match(slug):
            die(
                f"Custom --slug '{slug}' must match YYYYMM-project_slug (lowercase alphanumeric, hyphens, or underscores)."
            )
    else:
        name_slug = slugify(args.name)
        if not name_slug:
            die(f"Could not generate a valid slug from project name '{args.name}'.")
        slug = f"{start_dt.strftime('%Y%m')}-{name_slug}"

    target_dir = (root / "archive" / slug) if args.status == "archived" else (root / slug)
    if (root / slug).exists() or (root / "archive" / slug).exists():
        die(f"Project folder '{slug}' already exists in {root} or archive/.")
    if any(r["slug"] == slug for r in rows):
        die(f"Project slug '{slug}' is already registered in projects.md.")

    today = datetime.now().strftime("%Y-%m-%d")
    cleaned_log = " ".join(args.log.splitlines()).strip()
    if not cleaned_log:
        die("--log cannot be empty.")

    target_dir.mkdir(parents=True, exist_ok=False)
    readme_path = target_dir / "README.md"

    fm_lines = [
        "---",
        f"project_name: {yaml_quote(args.name)}",
        f"project_slug: {yaml_quote(slug)}",
        f"project_description: {yaml_quote(args.description)}",
        f"project_status: {args.status}",
        f"project_type: {yaml_quote(proj_type)}",
        f"project_start_date: {yaml_quote(start_date)}",
    ]
    if args.target_date:
        fm_lines.append(f"project_target_date: {yaml_quote(args.target_date)}")
    fm_lines.append("---")

    readme_content = "\n".join(
        fm_lines
        + [
            "",
            f"# {args.name.strip()}",
            "",
            args.description.strip(),
            "",
            "## Ideas",
            "",
            "## Scope & Objectives",
            "",
            "## Tasks & Next Steps",
            "",
            "## Resources & References",
            "",
            "## Meetings",
            "",
            "## Logs",
            f"- **{today}**: {cleaned_log}",
            "",
        ]
    )
    readme_path.write_text(readme_content, encoding="utf-8")

    short_desc = (
        sanitize_table_cell(args.short_description) if args.short_description else first_sentence(args.description)
    )
    rel_folder = f"./archive/{slug}/" if args.status == "archived" else f"./{slug}/"
    rows.append(
        {
            "slug": slug,
            "status": args.status,
            "description": short_desc,
            "folder": rel_folder,
        }
    )
    if type_is_new:
        project_types.append(proj_type)

    write_projects_index(index_path, rows, project_types)

    print(
        json.dumps(
            {
                "status": "created",
                "slug": slug,
                "project_type": proj_type,
                "type_added": type_is_new,
                "folder": str(target_dir),
                "readme_path": str(readme_path),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_archive(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    if args.slug is None or args.log is None:
        die("--slug and --log are required.")
    slug = validate_slug_name(args.slug)

    src_dir = root / slug
    dst_dir = root / "archive" / slug
    if not src_dir.is_dir():
        if dst_dir.is_dir():
            die(f"Project '{slug}' is already archived at {dst_dir}.")
        die(f"Active project '{slug}' not found at {src_dir}.")
    if dst_dir.exists():
        die(f"Archive destination '{dst_dir}' already exists.")
    if not (src_dir / "README.md").is_file():
        die(f"Cannot archive '{slug}': README.md was not found in {src_dir}.")

    shutil.move(str(src_dir), str(dst_dir))
    readme_path = dst_dir / "README.md"

    update_frontmatter_field(readme_path, "project_status", "archived", quoted=False)
    append_log_entry(readme_path, args.log)

    index_path = root / "projects.md"
    rows, project_types, _ = parse_projects_index(index_path)
    updated = False
    for row in rows:
        if row["slug"] == slug:
            row["status"] = "archived"
            row["folder"] = f"./archive/{slug}/"
            updated = True
            break
    if not updated:
        fm = parse_frontmatter(readme_path)
        rows.append(
            {
                "slug": slug,
                "status": "archived",
                "description": first_sentence(fm.get("project_description", slug)),
                "folder": f"./archive/{slug}/",
            }
        )

    write_projects_index(index_path, rows, project_types)
    print(
        json.dumps(
            {
                "status": "archived",
                "slug": slug,
                "folder": str(dst_dir),
                "readme_path": str(readme_path),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_reactivate(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    if args.slug is None or args.log is None:
        die("--slug and --log are required.")
    slug = validate_slug_name(args.slug)

    src_dir = root / "archive" / slug
    dst_dir = root / slug
    if not src_dir.is_dir():
        if dst_dir.is_dir():
            die(f"Project '{slug}' is already active at {dst_dir}.")
        die(f"Archived project '{slug}' not found at {src_dir}.")
    if dst_dir.exists():
        die(f"Active destination '{dst_dir}' already exists.")
    if not (src_dir / "README.md").is_file():
        die(f"Cannot reactivate '{slug}': README.md was not found in {src_dir}.")

    shutil.move(str(src_dir), str(dst_dir))
    readme_path = dst_dir / "README.md"

    update_frontmatter_field(readme_path, "project_status", "active", quoted=False)
    append_log_entry(readme_path, args.log)

    index_path = root / "projects.md"
    rows, project_types, _ = parse_projects_index(index_path)
    updated = False
    for row in rows:
        if row["slug"] == slug:
            row["status"] = "active"
            row["folder"] = f"./{slug}/"
            updated = True
            break
    if not updated:
        fm = parse_frontmatter(readme_path)
        rows.append(
            {
                "slug": slug,
                "status": "active",
                "description": first_sentence(fm.get("project_description", slug)),
                "folder": f"./{slug}/",
            }
        )

    write_projects_index(index_path, rows, project_types)
    print(
        json.dumps(
            {
                "status": "reactivated",
                "slug": slug,
                "folder": str(dst_dir),
                "readme_path": str(readme_path),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_log(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    if args.slug is None:
        die("--slug is required.")
    project_dir, _ = locate_project_dir(root, args.slug)
    readme_path = project_dir / "README.md"
    if not readme_path.is_file():
        die(f"README.md not found in {project_dir}.")

    log_line = append_log_entry(readme_path, args.entry, meeting_note=args.meeting_note)
    print(
        json.dumps(
            {
                "status": "logged",
                "slug": project_dir.name,
                "log_line": log_line,
                "readme_path": str(readme_path),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_save_resource(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    if args.slug is None:
        die("--slug is required.")
    project_dir, _ = locate_project_dir(root, args.slug)

    source_path = Path(args.source).expanduser().resolve()
    if not source_path.is_file():
        die(f"Source file not found or not a regular file: {source_path}")

    date_str = args.date or datetime.now().strftime("%Y-%m-%d")
    date_dt = validate_date(date_str, "--date")
    date_compact = date_dt.strftime("%Y%m%d")

    raw_stem = args.name if args.name else source_path.stem
    raw_stem = DATE_PREFIX_PATTERN.sub("", raw_stem)
    stem_slug = slugify(raw_stem) or "resource"
    ext = source_path.suffix.lower()

    resources_dir = project_dir / "resources"
    resources_dir.mkdir(parents=True, exist_ok=True)

    dest_path = next_dated_filename(resources_dir, date_compact, stem_slug, ext)
    shutil.copy2(source_path, dest_path)

    rel_path = f"resources/{dest_path.name}"
    readme_path = project_dir / "README.md"
    if args.link_label and readme_path.is_file():
        bullet = f"- [{args.link_label.strip()}]({rel_path})"
        upsert_section_bullet(readme_path, "## Resources & References", bullet)
    if args.log and readme_path.is_file():
        append_log_entry(readme_path, args.log)

    print(
        json.dumps(
            {
                "status": "saved",
                "slug": project_dir.name,
                "relative_path": rel_path,
                "absolute_path": str(dest_path),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_save_meeting(args: ProjectArgs) -> None:
    root = get_projects_root()
    ensure_bootstrapped(root)
    if args.slug is None or args.date is None or args.log is None:
        die("--slug, --date, and --log are required.")
    project_dir, _ = locate_project_dir(root, args.slug)
    readme_path = project_dir / "README.md"
    if not readme_path.is_file():
        die(f"README.md not found in {project_dir}.")

    date_dt = validate_date(args.date, "--date")
    date_compact = date_dt.strftime("%Y%m%d")

    if bool(args.body) == bool(args.body_file):
        die("Provide exactly one of --body or --body-file.")

    if args.body_file:
        bf = Path(args.body_file).expanduser().resolve()
        if not bf.is_file():
            die(f"Body file not found: {bf}")
        body_text = bf.read_text(encoding="utf-8").strip()
    elif args.body is not None:
        body_text = args.body.strip()
    else:
        die("Provide exactly one of --body or --body-file.")

    attendees = [a.strip() for a in args.attendee if a.strip()]
    if not attendees:
        die("At least one non-empty --attendee is required.")

    meetings_dir = project_dir / "meetings"
    meetings_dir.mkdir(parents=True, exist_ok=True)

    if args.merge_file:
        rel_merge = args.merge_file.strip()
        if rel_merge.startswith("meetings/"):
            rel_merge = rel_merge[len("meetings/") :]
        if "/" in rel_merge or "\\" in rel_merge or ".." in rel_merge or not rel_merge.endswith(".md"):
            die(f"Invalid --merge-file '{args.merge_file}'. Expected a filename inside meetings/.")
        note_path = meetings_dir / rel_merge
        if not note_path.is_file():
            die(f"Existing meeting note not found for merge: {note_path}")
        note_stem = note_path.stem
    else:
        title_slug = slugify(args.title) or "meeting"
        note_path = next_dated_filename(meetings_dir, date_compact, title_slug, ".md")
        note_stem = note_path.stem

    source_transcript = "inline"
    if args.merge_file:
        existing_fm = parse_frontmatter(note_path)
        if existing_fm.get("source_transcript"):
            source_transcript = existing_fm["source_transcript"]
    transcript_saved_rel: str | None = None
    if args.transcript_file:
        tf = Path(args.transcript_file).expanduser().resolve()
        if not tf.is_file():
            die(f"Transcript file not found: {tf}")
        ext = tf.suffix.lower() or ".txt"
        transcript_dest = meetings_dir / f"{note_stem}.transcript{ext}"
        shutil.copy2(tf, transcript_dest)
        source_transcript = transcript_dest.name
        transcript_saved_rel = f"meetings/{transcript_dest.name}"

    attendee_yaml = "\n".join(f"  - {yaml_quote(a)}" for a in attendees)
    note_content = (
        "---\n"
        f"project_slug: {yaml_quote(project_dir.name)}\n"
        f"meeting_title: {yaml_quote(args.title.strip())}\n"
        f"meeting_date: {yaml_quote(args.date)}\n"
        "attendees:\n"
        f"{attendee_yaml}\n"
        f"source_transcript: {yaml_quote(source_transcript)}\n"
        "---\n\n"
        f"# {args.title.strip()} — {args.date}\n\n"
        f"{body_text}\n"
    )
    note_path.write_text(note_content, encoding="utf-8")

    rel_note = f"meetings/{note_path.name}"
    attendees_str = ", ".join(attendees)
    summary_clean = " ".join(args.summary.splitlines()).strip()
    meeting_bullet = f"- **{args.date} — [{args.title.strip()}]({rel_note})**: Attendees: {attendees_str}. {summary_clean}"
    upsert_section_bullet(
        readme_path,
        "## Meetings",
        meeting_bullet,
        match_substring=f"({rel_note})",
        insert_before="## Logs",
    )
    log_line = append_log_entry(readme_path, args.log, meeting_note=rel_note)

    print(
        json.dumps(
            {
                "status": "merged" if args.merge_file else "saved",
                "slug": project_dir.name,
                "meeting_note": rel_note,
                "absolute_path": str(note_path),
                "transcript_archived": transcript_saved_rel,
                "log_line": log_line,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic project lifecycle CLI for BRAIN projects (${BRAIN_PROJECTS_PATH})."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    sub.add_parser("init", help="Bootstrap ${BRAIN_PROJECTS_PATH}, archive/, and projects.md")

    # list
    p_list = sub.add_parser("list", help="List projects, project types, and index discrepancies as JSON")
    p_list.add_argument("--include-archived", action="store_true", help="Include archived projects in output")

    # create
    p_create = sub.add_parser("create", help="Create a new project folder, README.md, and register it in projects.md")
    p_create.add_argument("--name", required=True, help="Human-readable project name")
    p_create.add_argument("--description", required=True, help="Project description")
    p_create.add_argument("--type", required=True, help="Confirmed project type (lowercase kebab-case)")
    p_create.add_argument("--start-date", required=False, default=None, help="Project start date in YYYY-MM-DD (defaults to today)")
    p_create.add_argument("--target-date", required=False, default=None, help="Optional target completion date in YYYY-MM-DD")
    p_create.add_argument("--status", default="active", choices=["active", "archived"], help="Initial project status")
    p_create.add_argument("--slug", required=False, default=None, help="Optional custom folder slug (YYYYMM-project_slug)")
    p_create.add_argument("--short-description", required=False, default=None, help="Optional 1-sentence summary for projects.md")
    p_create.add_argument("--log", required=True, help="Verbatim user prompt in original language for ## Logs")
    p_create.add_argument(
        "--allow-new-type",
        action="store_true",
        help="Required when registering a user-confirmed project type not yet listed in ## Project Types",
    )

    # archive
    p_archive = sub.add_parser("archive", help="Archive an active project, update README.md, and sync projects.md")
    p_archive.add_argument("--slug", required=True, help="Active project folder slug to archive")
    p_archive.add_argument("--log", required=True, help="Verbatim user prompt in original language for ## Logs")

    # reactivate
    p_reactivate = sub.add_parser("reactivate", help="Move an archived project back to active and sync projects.md")
    p_reactivate.add_argument("--slug", required=True, help="Archived project folder slug to reactivate")
    p_reactivate.add_argument("--log", required=True, help="Verbatim user prompt in original language for ## Logs")

    # log
    p_log = sub.add_parser("log", help="Append an immutable audit entry to ## Logs in a project's README.md")
    p_log.add_argument("--slug", required=True, help="Target project folder slug")
    p_log.add_argument("--entry", required=True, help="Verbatim user prompt in original language")
    p_log.add_argument("--meeting-note", required=False, default=None, help="Optional relative meeting note path to reference")

    # save-resource
    p_res = sub.add_parser("save-resource", help="Copy a file into a project's resources/ folder with YYYYMMDD- prefix")
    p_res.add_argument("--slug", required=True, help="Target project folder slug")
    p_res.add_argument("--source", required=True, help="Path to source file to copy")
    p_res.add_argument("--name", required=False, default=None, help="Optional base name for the saved slug")
    p_res.add_argument("--date", required=False, default=None, help="Date prefix in YYYY-MM-DD (defaults to today)")
    p_res.add_argument("--link-label", required=False, default=None, help="Optional label to append a link under ## Resources & References")
    p_res.add_argument("--log", required=False, default=None, help="Optional verbatim user prompt to append to ## Logs")

    # save-meeting
    p_mtg = sub.add_parser(
        "save-meeting",
        help="Save or merge a structured meeting note in meetings/, update README.md ## Meetings, and append ## Logs",
    )
    p_mtg.add_argument("--slug", required=True, help="Target project folder slug")
    p_mtg.add_argument("--title", required=True, help="Meeting title")
    p_mtg.add_argument("--date", required=True, help="Meeting date in YYYY-MM-DD")
    p_mtg.add_argument("--attendee", action="append", required=True, help="Attendee name (repeat for multiple attendees)")
    p_mtg.add_argument("--summary", required=True, help="1-sentence meeting outcome for README.md ## Meetings")
    p_mtg.add_argument("--body", required=False, default=None, help="Markdown body sections below the H1 heading")
    p_mtg.add_argument("--body-file", required=False, default=None, help="Path to a UTF-8 file containing the Markdown body sections")
    p_mtg.add_argument("--transcript-file", required=False, default=None, help="Optional raw transcript file to archive unmodified")
    p_mtg.add_argument("--merge-file", required=False, default=None, help="Optional existing meetings/<file>.md to overwrite/merge")
    p_mtg.add_argument("--log", required=True, help="Verbatim user framing prompt in original language for ## Logs")

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv, namespace=ProjectArgs())
    try:
        if args.command == "init":
            cmd_init(args)
        elif args.command == "list":
            cmd_list(args)
        elif args.command == "create":
            cmd_create(args)
        elif args.command == "archive":
            cmd_archive(args)
        elif args.command == "reactivate":
            cmd_reactivate(args)
        elif args.command == "log":
            cmd_log(args)
        elif args.command == "save-resource":
            cmd_save_resource(args)
        elif args.command == "save-meeting":
            cmd_save_meeting(args)
    except (OSError, UnicodeDecodeError) as exc:
        die(f"File system or encoding error: {exc}")


if __name__ == "__main__":
    main()

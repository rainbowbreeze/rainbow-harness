#!/usr/bin/env python3
"""Read-only, zero-dependency CLI for the healthdossier-status skill.

Reads multi-person family health dossiers directly from ${BRAIN_HEALTHRECORDS_PATH}/
according to SCHEMA.md (schema_version: 1) without ever modifying or creating files:
- SCHEMA.md: shared schema contract & version
- persone.md: canonical family registry and aliases
- <person-slug>/stato_attuale.md: clinical facts and active/discontinued therapies
- <person-slug>/pendenze.md: open and closed follow-ups / pending visits
- <person-slug>/diario/YYYY.md: append-only yearly clinical diary
- <person-slug>/referti/*.summary.md: structured report summaries
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import sys
from typing import Final, Literal, NoReturn, TypedDict
import unicodedata


# ---------------------------------------------------------------------------
# Constants, regex patterns, and strict type definitions
# ---------------------------------------------------------------------------

SUPPORTED_SCHEMA_VERSION: Final[int] = 1
DATE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YEAR_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}$")
ENTRY_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r'<a id="([^"]+)"></a>')
FACT_LINE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^-\s+\*\*(.+?):\*\*\s+(.+?)\s+_\((?:agg|upd)\.\s+(\d{4}-\d{2}-\d{2})\)_\s+—\s+\[[^\]]+\]\(([^)]+)\)\s*$"
)

LanguageCode = Literal["it", "en"]
PendingStatusCanonical = Literal[
    "to-schedule",
    "scheduled",
    "completed",
    "cancelled",
]
StateSectionKey = Literal[
    "biometrics",
    "vitals",
    "diagnoses",
    "history",
    "lifestyle",
]

STATE_FACT_SECTIONS: Final[tuple[StateSectionKey, ...]] = (
    "biometrics",
    "vitals",
    "diagnoses",
    "history",
    "lifestyle",
)

STATUS_INPUT_MAP: Final[dict[str, PendingStatusCanonical]] = {
    "da-prenotare": "to-schedule",
    "da prenotare": "to-schedule",
    "to-schedule": "to-schedule",
    "to schedule": "to-schedule",
    "prenotata": "scheduled",
    "prenotato": "scheduled",
    "scheduled": "scheduled",
    "completata": "completed",
    "completato": "completed",
    "completed": "completed",
    "annullata": "cancelled",
    "annullato": "cancelled",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}

STATUS_DISPLAY: Final[dict[LanguageCode, dict[PendingStatusCanonical, str]]] = {
    "it": {
        "to-schedule": "da-prenotare",
        "scheduled": "prenotata",
        "completed": "completata",
        "cancelled": "annullata",
    },
    "en": {
        "to-schedule": "to-schedule",
        "scheduled": "scheduled",
        "completed": "completed",
        "cancelled": "cancelled",
    },
}


class PersonRecord(TypedDict):
    slug: str
    name: str
    aliases: list[str]
    relation: str
    birth_date: str
    doctor: str
    notes: str


class FactEntry(TypedDict):
    label: str
    value: str
    date: str
    source: str


class TherapyRecord(TypedDict):
    id: str
    name: str
    kind: str
    dosage: str
    started: str
    stopped: str
    status: Literal["active", "stopped"]
    source: str
    notes: str


class PendingRecord(TypedDict):
    id: str
    status: PendingStatusCanonical
    status_display: str
    title: str
    window: str
    target_date: str
    source: str
    notes: str


class DiaryEntry(TypedDict):
    entry_id: str
    event_date: str
    title: str
    entry_type: str
    report_type: str
    recorded_at: str
    evidence: str
    summary: str
    raw_note: str
    action: str
    amends: str
    diary_file: str


class CliArgs(argparse.Namespace):
    command: str
    query: str | None
    person: str | None
    recent_logs: int
    include_stopped: bool
    include_closed: bool
    year: str | None
    entry_type: str | None
    limit: int
    report_type: str | None
    read_file: str | None
    due_before: str | None


# ---------------------------------------------------------------------------
# Generic read-only utility helpers
# ---------------------------------------------------------------------------


def die(message: str) -> NoReturn:
    """Print a human-readable error message to stderr and exit with code 1."""
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def emit_json(payload: object) -> None:
    """Emit UTF-8 formatted JSON output to stdout."""
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def get_health_root_readonly() -> Path:
    """Resolve and validate ${BRAIN_HEALTHRECORDS_PATH} in strict read-only mode."""
    # Read ONLY the declared skill environment variable to preserve minimal env access.
    raw = os.environ.get("BRAIN_HEALTHRECORDS_PATH", "").strip()
    if not raw:
        die(
            "BRAIN_HEALTHRECORDS_PATH environment variable is not set or empty. "
            "Ask the user to configure BRAIN_HEALTHRECORDS_PATH before continuing."
        )
    try:
        root = Path(raw).expanduser().resolve()
    except OSError as exc:
        die(f"Could not resolve BRAIN_HEALTHRECORDS_PATH '{raw}': {exc}")

    if not root.is_dir():
        die(
            f"Health dossier directory '{root}' does not exist yet. "
            "Initialize it and add records first using the healthdossier-ingest skill."
        )
    return root


def safe_read_text(path: Path) -> str:
    """Read UTF-8 text from disk with explicit error reporting."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        die(f"Failed to read file '{path}': {exc}")


def validate_date(value: str, flag_name: str) -> date:
    """Validate strict YYYY-MM-DD calendar date strings."""
    if not DATE_PATTERN.match(value):
        die(f"{flag_name} must be in YYYY-MM-DD format, got '{value}'.")
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        die(f"{flag_name} is not a valid calendar date: '{value}'.")


def validate_year(value: str) -> str:
    """Validate strict YYYY year strings."""
    if not YEAR_PATTERN.match(value):
        die(f"--year must be a 4-digit year (YYYY), got '{value}'.")
    return value


def normalize_lookup(text: str) -> str:
    """Normalize text for case- and accent-insensitive matching."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_text.strip().lower())


def unescape_cell(text: str) -> str:
    """Restore escaped pipe characters from Markdown table cells."""
    return text.replace("\\|", "|").strip()


def split_md_row(line: str) -> list[str]:
    """Split a Markdown table row into unescaped cells, respecting escaped pipes."""
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return []
    inner = stripped[1:-1]
    cells: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            buf.append(ch)
            escaped = True
        elif ch == "|":
            cells.append(unescape_cell("".join(buf)))
            buf = []
        else:
            buf.append(ch)
    cells.append(unescape_cell("".join(buf)))
    return cells


def is_separator_row(cells: Sequence[str]) -> bool:
    """Return True if parsed table cells represent a Markdown separator row."""
    if not cells:
        return False
    return all(bool(re.fullmatch(r":?-{2,}:?", c.strip())) for c in cells)


def parse_frontmatter(markdown_text: str) -> dict[str, str]:
    """Extract top-level key: value fields from a YAML frontmatter block."""
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            key, val = line.split(":", 1)
            fields[key.strip()] = val.strip()
    return fields


def detect_document_language(markdown_text: str) -> LanguageCode:
    """Read language from YAML frontmatter if present; default to Italian."""
    fm = parse_frontmatter(markdown_text)
    return "en" if fm.get("language", "").lower() == "en" else "it"


def extract_section_block(markdown_text: str, marker: str) -> list[str]:
    """Return lines strictly between <!-- section:<marker> --> and <!-- /section:<marker> -->."""
    start_tag = f"<!-- section:{marker} -->"
    end_tag = f"<!-- /section:{marker} -->"
    inside = False
    collected: list[str] = []
    for line in markdown_text.splitlines():
        stripped = line.strip()
        if stripped == start_tag:
            inside = True
            continue
        if stripped == end_tag:
            break
        if inside:
            collected.append(line)
    return collected


def read_schema_info(root: Path) -> dict[str, object]:
    """Inspect SCHEMA.md version and compatibility status without modifying disk."""
    schema_path = root / "SCHEMA.md"
    if not schema_path.is_file():
        return {
            "schema_present": False,
            "schema_version": None,
            "compatible": True,
            "warning": "SCHEMA.md not found in BRAIN root; proceeding with schema_version 1 defaults.",
        }
    fm = parse_frontmatter(safe_read_text(schema_path))
    raw_ver = fm.get("schema_version", "")
    parsed_ver: int | None = int(raw_ver) if raw_ver.isdigit() else None
    compatible = parsed_ver is None or parsed_ver == SUPPORTED_SCHEMA_VERSION
    warning = (
        ""
        if compatible
        else (
            f"BRAIN schema_version={parsed_ver} differs from supported "
            f"schema_version={SUPPORTED_SCHEMA_VERSION}; review SCHEMA.md."
        )
    )
    return {
        "schema_present": True,
        "schema_version": parsed_ver,
        "compatible": compatible,
        "warning": warning,
    }


# ---------------------------------------------------------------------------
# Read-only parsers for shared BRAIN files
# ---------------------------------------------------------------------------


def load_people(root: Path) -> tuple[list[PersonRecord], LanguageCode]:
    """Parse persone.md strictly in read-only mode."""
    registry_path = root / "persone.md"
    if not registry_path.is_file():
        die(
            f"Family registry '{registry_path}' not found. "
            "Initialize the health dossier BRAIN first using healthdossier-ingest."
        )
    text = safe_read_text(registry_path)
    lang = detect_document_language(text)

    people: list[PersonRecord] = []
    in_table = False
    header_seen = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "<!-- table:people -->":
            in_table = True
            header_seen = False
            continue
        if stripped == "<!-- /table:people -->":
            break
        if not in_table or not stripped.startswith("|"):
            continue
        cells = split_md_row(stripped)
        if len(cells) < 7:
            continue
        if not header_seen:
            header_seen = True
            continue
        if is_separator_row(cells):
            continue
        slug = cells[0].strip()
        if not slug:
            continue
        aliases = [a.strip() for a in cells[2].split(",") if a.strip()]
        people.append(
            {
                "slug": slug,
                "name": cells[1].strip(),
                "aliases": aliases,
                "relation": cells[3].strip(),
                "birth_date": cells[4].strip(),
                "doctor": cells[5].strip(),
                "notes": cells[6].strip(),
            }
        )
    return people, lang


def find_person_candidates(
    people: Sequence[PersonRecord],
    query: str,
) -> tuple[Literal["exact", "ambiguous", "not_found"], list[PersonRecord]]:
    """Resolve a person query against slug, full name, aliases, relation, and partial tokens."""
    norm_q = normalize_lookup(query)
    if not norm_q:
        return "not_found", []

    # 1. Exact slug match
    for person in people:
        if normalize_lookup(person["slug"]) == norm_q:
            return "exact", [person]

    # 2. Exact match on full name, alias, or relation
    exact_matches: list[PersonRecord] = []
    for person in people:
        pool = [normalize_lookup(person["name"]), *(normalize_lookup(a) for a in person["aliases"])]
        if person["relation"]:
            pool.append(normalize_lookup(person["relation"]))
        if norm_q in pool:
            exact_matches.append(person)
    if len(exact_matches) == 1:
        return "exact", exact_matches
    if len(exact_matches) > 1:
        return "ambiguous", exact_matches

    # 3. Partial / token match fallback
    partial_matches: list[PersonRecord] = []
    for person in people:
        haystack = [
            normalize_lookup(person["slug"]),
            normalize_lookup(person["name"]),
            normalize_lookup(person["relation"]),
            *(normalize_lookup(a) for a in person["aliases"]),
        ]
        if any(norm_q in item.split() or norm_q in item for item in haystack if item):
            partial_matches.append(person)
    if len(partial_matches) == 1:
        return "exact", partial_matches
    if len(partial_matches) > 1:
        return "ambiguous", partial_matches
    return "not_found", []


def resolve_person_strict(root: Path, query: str | None) -> PersonRecord:
    """Resolve a single unambiguous registered person or fail with clear stderr guidance."""
    if not query or not query.strip():
        die(
            "Missing required --person argument. Specify a person slug, name, or alias "
            "(run 'people' to see registered profiles)."
        )
    people, _ = load_people(root)
    if not people:
        die(
            f"No people are registered in '{root / 'persone.md'}' yet. "
            "Add a profile first using healthdossier-ingest."
        )
    status, candidates = find_person_candidates(people, query)
    if status == "exact":
        return candidates[0]
    if status == "ambiguous":
        options = ", ".join(f"{c['name']} ({c['slug']})" for c in candidates)
        die(
            f"Ambiguous person reference '{query}'. Matching profiles: {options}. "
            "Ask the user to clarify and pass the exact slug."
        )
    registered = ", ".join(f"{p['name']} ({p['slug']})" for p in people)
    die(f"Person '{query}' not found. Registered profiles: {registered}.")


def load_state_readonly(
    root: Path,
    person: PersonRecord,
    default_lang: LanguageCode,
) -> tuple[dict[StateSectionKey, list[FactEntry]], list[TherapyRecord], LanguageCode, str]:
    """Read and parse <person-slug>/stato_attuale.md without creating missing files."""
    state_path = root / person["slug"] / "stato_attuale.md"
    empty_facts: dict[StateSectionKey, list[FactEntry]] = {k: [] for k in STATE_FACT_SECTIONS}
    if not state_path.is_file():
        return empty_facts, [], default_lang, ""

    text = safe_read_text(state_path)
    lang = detect_document_language(text)
    updated_at = parse_frontmatter(text).get("updated_at", "")

    facts: dict[StateSectionKey, list[FactEntry]] = {}
    for section_key in STATE_FACT_SECTIONS:
        parsed_facts: list[FactEntry] = []
        for line in extract_section_block(text, section_key):
            m = FACT_LINE_PATTERN.match(line.strip())
            if m:
                parsed_facts.append(
                    {
                        "label": m.group(1).strip(),
                        "value": m.group(2).strip(),
                        "date": m.group(3).strip(),
                        "source": m.group(4).strip(),
                    }
                )
        facts[section_key] = parsed_facts

    therapies: list[TherapyRecord] = []

    # Active therapies
    header_seen = False
    for line in extract_section_block(text, "therapies_active"):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = split_md_row(stripped)
        if len(cells) < 7:
            continue
        if not header_seen:
            header_seen = True
            continue
        if is_separator_row(cells) or not cells[0]:
            continue
        therapies.append(
            {
                "id": cells[0],
                "name": cells[1],
                "kind": cells[2],
                "dosage": cells[3],
                "started": cells[4],
                "stopped": "",
                "status": "active",
                "source": cells[5],
                "notes": cells[6],
            }
        )

    # Discontinued therapies
    header_seen = False
    for line in extract_section_block(text, "therapies_stopped"):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = split_md_row(stripped)
        if len(cells) < 8:
            continue
        if not header_seen:
            header_seen = True
            continue
        if is_separator_row(cells) or not cells[0]:
            continue
        therapies.append(
            {
                "id": cells[0],
                "name": cells[1],
                "kind": cells[2],
                "dosage": cells[3],
                "started": cells[4],
                "stopped": cells[5],
                "status": "stopped",
                "notes": cells[6],
                "source": cells[7],
            }
        )

    return facts, therapies, lang, updated_at


def load_pendings_readonly(
    root: Path,
    person: PersonRecord,
    default_lang: LanguageCode,
) -> tuple[list[PendingRecord], LanguageCode]:
    """Read and parse <person-slug>/pendenze.md without creating missing files."""
    pending_path = root / person["slug"] / "pendenze.md"
    if not pending_path.is_file():
        return [], default_lang

    text = safe_read_text(pending_path)
    lang = detect_document_language(text)
    items: list[PendingRecord] = []

    for marker in ("pending_open", "pending_closed"):
        header_seen = False
        for line in extract_section_block(text, marker):
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            cells = split_md_row(stripped)
            if len(cells) < 7:
                continue
            if not header_seen:
                header_seen = True
                continue
            if is_separator_row(cells) or not cells[0]:
                continue
            norm_st = normalize_lookup(cells[1])
            canonical_status: PendingStatusCanonical = STATUS_INPUT_MAP.get(norm_st, "to-schedule")
            items.append(
                {
                    "id": cells[0],
                    "status": canonical_status,
                    "status_display": STATUS_DISPLAY[lang][canonical_status],
                    "title": cells[2],
                    "window": cells[3],
                    "target_date": cells[4],
                    "source": cells[5],
                    "notes": cells[6],
                }
            )
    return items, lang


def enrich_pending(
    person: PersonRecord,
    item: PendingRecord,
    today_date: date,
) -> dict[str, object]:
    """Attach computed overdue and days_remaining metrics to a pending item."""
    overdue = False
    days_remaining: int | None = None
    if item["target_date"] and DATE_PATTERN.match(item["target_date"]):
        try:
            target = datetime.strptime(item["target_date"], "%Y-%m-%d").date()
            delta = (target - today_date).days
            days_remaining = delta
            if item["status"] in ("to-schedule", "scheduled") and delta < 0:
                overdue = True
        except ValueError:
            pass
    return {
        "person_slug": person["slug"],
        "person_name": person["name"],
        "id": item["id"],
        "status": item["status"],
        "status_display": item["status_display"],
        "title": item["title"],
        "window": item["window"],
        "target_date": item["target_date"],
        "overdue": overdue,
        "days_remaining": days_remaining,
        "source": item["source"],
        "notes": item["notes"],
    }


def parse_diary_file(path: Path, person_dir: Path) -> list[DiaryEntry]:
    """Parse all diary entries from a single diario/YYYY.md file."""
    text = safe_read_text(path)
    marker = "<!-- entries:start -->"
    idx = text.find(marker)
    body = text[idx + len(marker) :].lstrip("\n") if idx != -1 else text
    matches = list(ENTRY_ID_PATTERN.finditer(body))
    if not matches:
        return []

    rel_file = path.relative_to(person_dir).as_posix()
    entries: list[DiaryEntry] = []

    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        chunk = body[start:end].strip()
        entry_id = match.group(1)
        date_match = re.search(r"(?m)^##\s+(\d{4}-\d{2}-\d{2})\s+—\s+(.+)$", chunk)
        ev_date = date_match.group(1) if date_match else "0000-00-00"
        title = date_match.group(2).strip() if date_match else ""

        def extract_field(labels: Sequence[str]) -> str:
            for lbl in labels:
                pat = re.compile(rf"(?m)^-\s+\*\*{re.escape(lbl)}:\*\*\s*(.+)$")
                m = pat.search(chunk)
                if m:
                    return m.group(1).strip()
            return ""

        raw_field = extract_field(("Nota originale", "Original Note"))
        if raw_field.startswith("«") and raw_field.endswith("»"):
            raw_field = raw_field[1:-1]

        entries.append(
            {
                "entry_id": entry_id,
                "event_date": ev_date,
                "title": title,
                "entry_type": extract_field(("Tipo", "Type")).strip("`"),
                "report_type": extract_field(("Tipo referto", "Report Type")).strip("`"),
                "recorded_at": extract_field(("Registrato il", "Recorded At")).strip("`"),
                "evidence": extract_field(("Fonte / Referto", "Evidence / Report")),
                "summary": extract_field(("Sintesi", "Summary")),
                "raw_note": raw_field,
                "amends": extract_field(("Rettifica la voce", "Amends Entry")).strip("`"),
                "action": extract_field(("Azioni / Seguito", "Action / Follow-up")),
                "diary_file": rel_file,
            }
        )
    return entries


def load_diary_readonly(
    root: Path,
    person: PersonRecord,
    year_filter: str | None = None,
) -> list[DiaryEntry]:
    """Load diary entries across all years (or one year) in reverse chronological order."""
    person_dir = root / person["slug"]
    diario_dir = person_dir / "diario"
    if not diario_dir.is_dir():
        return []

    if year_filter:
        validate_year(year_filter)
        candidate = diario_dir / f"{year_filter}.md"
        files = [candidate] if candidate.is_file() else []
    else:
        files = sorted(diario_dir.glob("*.md"), reverse=True)

    entries: list[DiaryEntry] = []
    for fpath in files:
        entries.extend(parse_diary_file(fpath, person_dir))
    entries.sort(key=lambda e: (e["event_date"], e["recorded_at"]), reverse=True)
    return entries


def extract_summary_report_type(path: Path) -> str:
    """Read report_type metadata from a .summary.md file."""
    if not path.is_file():
        return ""
    text = safe_read_text(path)
    fm = parse_frontmatter(text)
    if "report_type" in fm:
        return fm["report_type"].strip().strip("`")
    match = re.search(r"(?m)^-\s+\*\*(?:Tipo referto|Report Type):\*\*\s*`?([^`\n]+)`?", text)
    return match.group(1).strip() if match else ""


def load_reports_readonly(
    root: Path,
    person: PersonRecord,
    report_type_filter: str | None = None,
) -> list[dict[str, object]]:
    """List saved reports and companion .summary.md files for a person."""
    referti_dir = root / person["slug"] / "referti"
    if not referti_dir.is_dir():
        return []

    files = sorted(
        (p for p in referti_dir.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=lambda p: p.name,
        reverse=True,
    )

    stem_to_rtype: dict[str, str] = {}
    for fpath in files:
        if fpath.name.endswith(".summary.md"):
            stem = fpath.name[: -len(".summary.md")]
            stem_to_rtype[stem] = extract_summary_report_type(fpath)

    wanted = (report_type_filter or "").strip().lower()
    items: list[dict[str, object]] = []
    for fpath in files:
        is_summary = fpath.name.endswith(".summary.md")
        stem = fpath.name[: -len(".summary.md")] if is_summary else fpath.stem
        rtype = stem_to_rtype.get(stem, "")
        if wanted and rtype != wanted:
            continue
        items.append(
            {
                "filename": fpath.name,
                "relative_path": f"referti/{fpath.name}",
                "is_summary": is_summary,
                "report_type": rtype,
                "size_bytes": fpath.stat().st_size,
            }
        )
    return items


# ---------------------------------------------------------------------------
# Command handlers (all strictly read-only)
# ---------------------------------------------------------------------------


def cmd_people(_args: CliArgs) -> None:
    """List registered family members and report BRAIN schema compatibility."""
    root = get_health_root_readonly()
    schema_info = read_schema_info(root)
    people, lang = load_people(root)
    emit_json(
        {
            "status": "ok",
            "root": str(root),
            "language": lang,
            "schema": schema_info,
            "people_count": len(people),
            "people": people,
        }
    )


def cmd_resolve(args: CliArgs) -> None:
    """Resolve a person name, slug, relation, or alias without modifying disk."""
    root = get_health_root_readonly()
    query = (args.query or "").strip()
    if not query:
        die("--query must not be empty.")
    people, _ = load_people(root)
    status, candidates = find_person_candidates(people, query)
    emit_json(
        {
            "status": status,
            "query": query,
            "person": candidates[0] if status == "exact" else None,
            "candidates": candidates,
        }
    )


def cmd_status(args: CliArgs) -> None:
    """Return the complete clinical situation for a single resolved person."""
    root = get_health_root_readonly()
    schema_info = read_schema_info(root)
    _, registry_lang = load_people(root)
    person = resolve_person_strict(root, args.person)

    facts, therapies, lang, state_updated_at = load_state_readonly(root, person, registry_lang)
    pendings, _ = load_pendings_readonly(root, person, lang)
    today_d = date.today()

    open_pendings = [
        enrich_pending(person, p, today_d)
        for p in pendings
        if p["status"] in ("to-schedule", "scheduled")
    ]
    open_pendings.sort(key=lambda r: (str(r["target_date"] or "9999-99-99"), str(r["id"])))

    closed_pendings = [
        enrich_pending(person, p, today_d)
        for p in pendings
        if p["status"] in ("completed", "cancelled")
    ]

    all_diary = load_diary_readonly(root, person)
    recent_diary = all_diary[: max(1, args.recent_logs)]
    reports = load_reports_readonly(root, person)
    summary_reports = [r for r in reports if bool(r["is_summary"])]

    active_therapies = [t for t in therapies if t["status"] == "active"]
    stopped_therapies = [t for t in therapies if t["status"] == "stopped"]

    payload: dict[str, object] = {
        "status": "ok",
        "schema": schema_info,
        "language": lang,
        "person": person,
        "state_updated_at": state_updated_at,
        "facts": facts,
        "therapies_active": active_therapies,
        "open_pendings": open_pendings,
        "overdue_pendings_count": sum(1 for p in open_pendings if bool(p["overdue"])),
        "recent_diary": recent_diary,
        "diary_total_count": len(all_diary),
        "report_summaries": summary_reports,
        "reports_total_files": len(reports),
    }
    if args.include_stopped:
        payload["therapies_stopped"] = stopped_therapies
    if args.include_closed:
        payload["closed_pendings"] = closed_pendings

    emit_json(payload)


def cmd_diary(args: CliArgs) -> None:
    """Query or search a person's chronological diary across years."""
    root = get_health_root_readonly()
    person = resolve_person_strict(root, args.person)
    entries = load_diary_readonly(root, person, args.year)

    if args.entry_type:
        wanted_type = args.entry_type.strip().lower()
        entries = [e for e in entries if e["entry_type"] == wanted_type]

    if args.query and args.query.strip():
        norm_q = normalize_lookup(args.query)
        filtered: list[DiaryEntry] = []
        for entry in entries:
            blob = " ".join(
                [
                    entry["title"],
                    entry["summary"],
                    entry["raw_note"],
                    entry["evidence"],
                    entry["action"],
                    entry["entry_type"],
                    entry["report_type"],
                ]
            )
            if norm_q in normalize_lookup(blob):
                filtered.append(entry)
        entries = filtered

    total = len(entries)
    limited = entries[: max(1, args.limit)]
    emit_json(
        {
            "status": "ok",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "year_filter": args.year or "",
            "query": (args.query or "").strip(),
            "total": total,
            "returned": len(limited),
            "entries": limited,
        }
    )


def cmd_reports(args: CliArgs) -> None:
    """List saved reports or read a specific .summary.md file safely."""
    root = get_health_root_readonly()
    person = resolve_person_strict(root, args.person)

    if args.read_file:
        requested = args.read_file.strip()
        # Allow passing either "20260715-emocromo.summary.md" or "referti/20260715-emocromo.summary.md"
        if requested.startswith("referti/"):
            requested = requested[len("referti/") :]
        referti_dir = (root / person["slug"] / "referti").resolve()
        candidate = (referti_dir / requested).resolve()

        # Prevent directory traversal outside <person-slug>/referti/
        try:
            candidate.relative_to(referti_dir)
        except ValueError:
            die(f"Invalid --read path '{args.read_file}': must stay within referti/.")
        if not candidate.is_file():
            die(f"Report summary not found: '{candidate.name}'.")
        if not candidate.name.endswith(".summary.md"):
            die(
                f"Only Markdown summary files (*.summary.md) can be read as text, got '{candidate.name}'."
            )

        content = safe_read_text(candidate)
        emit_json(
            {
                "status": "ok",
                "person_slug": person["slug"],
                "person_name": person["name"],
                "filename": candidate.name,
                "relative_path": f"referti/{candidate.name}",
                "report_type": extract_summary_report_type(candidate),
                "content": content,
            }
        )
        return

    reports = load_reports_readonly(root, person, args.report_type)
    emit_json(
        {
            "status": "ok",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "report_type_filter": (args.report_type or "").strip().lower(),
            "count": len(reports),
            "reports": reports,
        }
    )


def cmd_family(args: CliArgs) -> None:
    """Return a cross-family read-only dashboard of active therapies and open pendings."""
    root = get_health_root_readonly()
    schema_info = read_schema_info(root)
    people, registry_lang = load_people(root)
    today_d = date.today()
    due_before = validate_date(args.due_before, "--due-before") if args.due_before else None

    people_summaries: list[dict[str, object]] = []
    all_open_pendings: list[dict[str, object]] = []

    for person in people:
        facts, therapies, _, _ = load_state_readonly(root, person, registry_lang)
        pendings, _ = load_pendings_readonly(root, person, registry_lang)
        active_th = [t for t in therapies if t["status"] == "active"]
        stopped_th = [t for t in therapies if t["status"] == "stopped"]

        person_open: list[dict[str, object]] = []
        for item in pendings:
            if item["status"] not in ("to-schedule", "scheduled"):
                continue
            if due_before is not None:
                if not item["target_date"] or not DATE_PATTERN.match(item["target_date"]):
                    continue
                if datetime.strptime(item["target_date"], "%Y-%m-%d").date() > due_before:
                    continue
            enriched = enrich_pending(person, item, today_d)
            person_open.append(enriched)
            all_open_pendings.append(enriched)

        summary_row: dict[str, object] = {
            "slug": person["slug"],
            "name": person["name"],
            "relation": person["relation"],
            "active_diagnoses_count": len(facts.get("diagnoses", [])),
            "active_therapies_count": len(active_th),
            "active_therapies": active_th,
            "open_pendings_count": len(person_open),
            "overdue_pendings_count": sum(1 for p in person_open if bool(p["overdue"])),
        }
        if args.include_stopped:
            summary_row["stopped_therapies"] = stopped_th
        people_summaries.append(summary_row)

    all_open_pendings.sort(
        key=lambda r: (
            str(r["target_date"] or "9999-99-99"),
            str(r["person_slug"]),
            str(r["id"]),
        )
    )

    emit_json(
        {
            "status": "ok",
            "schema": schema_info,
            "people_count": len(people),
            "due_before_filter": args.due_before or "",
            "people": people_summaries,
            "open_pendings": all_open_pendings,
        }
    )


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build strictly flag-based read-only CLI parser."""
    parser = argparse.ArgumentParser(
        prog="healthdossier_status.py",
        description="Read-only query and status synthesis CLI for the healthdossier BRAIN.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("people", help="List registered family members and BRAIN schema info.")

    p_res = sub.add_parser("resolve", help="Resolve a person name, slug, relation, or alias.")
    p_res.add_argument("--query", required=True, help="Person name, slug, relation, or alias.")

    p_status = sub.add_parser("status", help="Show the full clinical status of one person.")
    p_status.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_status.add_argument("--recent-logs", type=int, default=5, help="Number of recent diary entries to include.")
    p_status.add_argument("--include-stopped", action="store_true", help="Include discontinued therapies.")
    p_status.add_argument("--include-closed", action="store_true", help="Include completed/cancelled pendings.")

    p_diary = sub.add_parser("diary", help="Browse or search a person's yearly diary history.")
    p_diary.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_diary.add_argument("--year", help="Optional 4-digit year filter (YYYY).")
    p_diary.add_argument("--type", dest="entry_type", help="Optional diary event type filter.")
    p_diary.add_argument("--query", help="Optional case- and accent-insensitive search keyword.")
    p_diary.add_argument("--limit", type=int, default=20, help="Maximum entries to return.")

    p_rep = sub.add_parser("reports", help="List reports or read a specific .summary.md file.")
    p_rep.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_rep.add_argument("--report-type", help="Optional filter by report-type slug.")
    p_rep.add_argument("--read", dest="read_file", help="Read full content of a .summary.md file.")

    p_fam = sub.add_parser("family", help="Cross-family read-only overview of therapies and open pendings.")
    p_fam.add_argument("--due-before", help="Only include pending items with target date <= YYYY-MM-DD.")
    p_fam.add_argument("--include-stopped", action="store_true", help="Include discontinued therapies.")

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Parse CLI arguments and dispatch to the read-only command handler."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=CliArgs())

    try:
        if args.command == "people":
            cmd_people(args)
        elif args.command == "resolve":
            cmd_resolve(args)
        elif args.command == "status":
            cmd_status(args)
        elif args.command == "diary":
            cmd_diary(args)
        elif args.command == "reports":
            cmd_reports(args)
        elif args.command == "family":
            cmd_family(args)
        else:
            die(f"Unknown command '{args.command}'.")
    except KeyboardInterrupt:
        die("Operation interrupted by user.")


if __name__ == "__main__":
    main()

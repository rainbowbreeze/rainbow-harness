#!/usr/bin/env python3
"""Deterministic, zero-dependency CLI for the healthdossier-ingest skill.

Manages multi-person family health dossiers under ${BRAIN_HEALTHRECORDS_PATH}/:
- persone.md: family registry and alias mapping
- <person-slug>/stato_attuale.md: current clinical snapshot & therapies
- <person-slug>/pendenze.md: open and completed follow-ups / pending actions
- <person-slug>/diario/YYYY.md: strictly append-only yearly clinical diary
- <person-slug>/referti/: raw reports/images and companion .summary.md files
- <person-slug>/ingest.jsonl: immutable audit log of every ingested note or file
"""

from __future__ import annotations

import argparse
import calendar
from collections.abc import Sequence
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Final, Literal, NoReturn, TypedDict
import unicodedata


# ---------------------------------------------------------------------------
# Constants, regex patterns, and type definitions
# ---------------------------------------------------------------------------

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
SourceType = Literal[
    "user-note",
    "voice-note",
    "document",
    "amended-document",
]

SCHEMA_VERSION: Final[int] = 1
SLUG_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YEAR_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}$")
ENTRY_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r'<a id="([^"]+)"></a>')
PENDING_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^P-(\d+)$")
THERAPY_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^T-(\d+)$")
RESERVED_ROOT_DIRS: Final[frozenset[str]] = frozenset({"tipi_referto", "tipi-referto"})

# Supported log entry types (accept both Italian and English inputs)
VALID_LOG_TYPES: Final[tuple[str, ...]] = (
    "nota",
    "sintomo",
    "visita",
    "esame",
    "referto",
    "terapia",
    "vaccino",
    "intervento",
    "rettifica",
    "note",
    "symptom",
    "visit",
    "exam",
    "report",
    "therapy",
    "vaccine",
    "surgery",
    "amendment",
)

# Supported therapy/treatment kinds (accept both Italian and English inputs)
VALID_THERAPY_KINDS: Final[tuple[str, ...]] = (
    "farmaco",
    "trattamento",
    "integratore",
    "medication",
    "treatment",
    "supplement",
)

# Mapping from user/file status text to canonical status enum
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

# Localized display labels for pending statuses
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

# Localized section titles for stato_attuale.md
STATE_SECTION_TITLES: Final[dict[LanguageCode, dict[str, str]]] = {
    "it": {
        "doc_title": "Stato Clinico Attuale",
        "biometrics": "Biometria e Tratti Immutabili",
        "vitals": "Parametri Vitali Attuali",
        "diagnoses": "Patologie e Diagnosi Attive",
        "therapies_active": "Terapie e Trattamenti Attivi",
        "therapies_stopped": "Terapie e Trattamenti Conclusi",
        "history": "Anamnesi Patologica Remota",
        "lifestyle": "Fattori di Rischio e Stile di Vita",
    },
    "en": {
        "doc_title": "Current Clinical State",
        "biometrics": "Biometrics & Static Traits",
        "vitals": "Current Vitals",
        "diagnoses": "Active Diagnoses & Conditions",
        "therapies_active": "Active Therapies & Treatments",
        "therapies_stopped": "Discontinued Therapies & Treatments",
        "history": "Historical Medical Background",
        "lifestyle": "Risk Factors & Lifestyle",
    },
}

STATE_FACT_SECTIONS: Final[tuple[StateSectionKey, ...]] = (
    "biometrics",
    "vitals",
    "diagnoses",
    "history",
    "lifestyle",
)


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


class AuditRecord(TypedDict):
    ingested_at: str
    kind: Literal["log", "report", "amendment"]
    person_slug: str
    event_date: str
    entry_id: str
    diary_file: str
    source_type: SourceType
    report_type: str
    title: str
    raw_note: str
    report_file: str
    summary_file: str
    sha256: str


class ReportTypeInfo(TypedDict):
    slug: str
    title: str
    aliases: list[str]
    language: LanguageCode
    source: Literal["brain", "builtin"]
    rule_path: str


class CliArgs(argparse.Namespace):
    group: str
    action: str | None
    lang: LanguageCode | None
    person: str | None
    all_people: bool
    query: str | None
    name: str | None
    slug: str | None
    alias: list[str] | None
    add_alias: list[str] | None
    remove_alias: list[str] | None
    relation: str | None
    birth_date: str | None
    doctor: str | None
    notes: str | None
    date: str | None
    title: str | None
    entry_type: str | None
    summary: str | None
    raw_note: str | None
    source_type: SourceType
    evidence: str | None
    action_text: str | None
    amends: str | None
    event_id: str | None
    year: str | None
    limit: int
    source_file: str | None
    report_name: str | None
    report_type: str | None
    summary_text: str | None
    summary_file: str | None
    diary_summary: str | None
    amended: bool
    rules_text: str | None
    rules_file: str | None
    overwrite: bool
    status: str | None
    due_date: str | None
    within_months: int | None
    within_days: int | None
    reference_date: str | None
    window: str | None
    source: str | None
    include_closed: bool
    due_before: str | None
    item_id: str | None
    completed_date: str | None
    outcome: str | None
    kind: str | None
    dosage: str | None
    started: str | None
    stopped: str | None
    reason: str | None
    include_stopped: bool
    section: StateSectionKey | None
    label: str | None
    value: str | None
    replace_label: bool
    recent_logs: int


# ---------------------------------------------------------------------------
# Generic utility helpers
# ---------------------------------------------------------------------------


def die(message: str) -> NoReturn:
    """Print a clear human-readable error message to stderr and exit with code 1."""
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def emit_json(payload: object) -> None:
    """Write formatted UTF-8 JSON output to stdout."""
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def get_health_root() -> Path:
    """Resolve ${BRAIN_HEALTHRECORDS_PATH} dynamically from the environment."""
    # Read ONLY the declared skill environment variable to keep env access minimal.
    raw = os.environ.get("BRAIN_HEALTHRECORDS_PATH", "").strip()
    if not raw:
        die(
            "BRAIN_HEALTHRECORDS_PATH environment variable is not set or empty. "
            "Ask the user to configure BRAIN_HEALTHRECORDS_PATH before continuing."
        )
    try:
        return Path(raw).expanduser().resolve()
    except OSError as exc:
        die(f"Could not resolve BRAIN_HEALTHRECORDS_PATH '{raw}': {exc}")


def today_iso() -> str:
    """Return today's local date in YYYY-MM-DD format."""
    return date.today().isoformat()


def now_iso() -> str:
    """Return current local timestamp (seconds precision) in ISO-8601 format."""
    return datetime.now().replace(microsecond=0).isoformat()


def validate_date(value: str, flag_name: str) -> date:
    """Validate strict YYYY-MM-DD date strings."""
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


def add_months(base_date: date, months: int) -> date:
    """Add calendar months accurately, clamping day to the end of the target month."""
    if months <= 0:
        die(f"--within-months must be a positive integer, got {months}.")
    total_months = (base_date.year * 12 + (base_date.month - 1)) + months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(base_date.day, max_day))


def slugify(text: str) -> str:
    """Convert arbitrary text to an ASCII lowercase kebab-case slug."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_text.lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned


def normalize_lookup(text: str) -> str:
    """Normalize text for case- and accent-insensitive alias matching."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_text.strip().lower())


def escape_cell(text: str) -> str:
    """Escape pipe characters and newlines for safe Markdown table cells."""
    return text.replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def collapse_line(text: str) -> str:
    """Flatten line breaks into single spaces for single-line Markdown bullets."""
    return re.sub(r"\s+", " ", text.replace("\r\n", " ").replace("\n", " ")).strip()


def unescape_cell(text: str) -> str:
    """Restore escaped pipe characters when reading Markdown table cells."""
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
    """Return True if parsed table cells represent a Markdown header separator row."""
    if not cells:
        return False
    return all(bool(re.fullmatch(r":?-{2,}:?", c.strip())) for c in cells)


def sha256_file(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file on disk."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError as exc:
        die(f"Failed to read file for hashing '{path}': {exc}")
    return digest.hexdigest()


def safe_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text atomically via a temp sibling file to prevent partial writes."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        tmp_path.replace(path)
    except OSError as exc:
        die(f"Failed to write file '{path}': {exc}")


def safe_read_text(path: Path) -> str:
    """Read UTF-8 text from disk with explicit error reporting."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        die(f"Failed to read file '{path}': {exc}")


def normalize_pending_status(raw: str) -> PendingStatusCanonical:
    """Normalize an Italian or English pending status into its canonical enum."""
    key = normalize_lookup(raw)
    if key not in STATUS_INPUT_MAP:
        allowed = ", ".join(sorted(STATUS_INPUT_MAP.keys()))
        die(f"Invalid pending status '{raw}'. Allowed values: {allowed}.")
    return STATUS_INPUT_MAP[key]


def detect_document_language(markdown_text: str) -> LanguageCode:
    """Read language from YAML frontmatter if present; otherwise default to Italian."""
    match = re.search(r"(?m)^language:\s*(it|en)\s*$", markdown_text)
    if match and match.group(1) == "en":
        return "en"
    return "it"


# ---------------------------------------------------------------------------
# Root initialization & Family Registry (persone.md)
# ---------------------------------------------------------------------------


def render_people_markdown(people: Sequence[PersonRecord], lang: LanguageCode) -> str:
    """Render the root persone.md family registry table."""
    if lang == "en":
        title = "# Family Health Registry"
        subtitle = "Canonical person folders and aliases used to prevent subject ambiguity."
        headers = "| Slug | Name | Aliases | Relation | Birth Date | Doctor | Notes |"
    else:
        title = "# Registro Persone — Fascicoli Sanitari"
        subtitle = "Cartelle canoniche e alias dei familiari per evitare ambiguità durante la registrazione."
        headers = "| Slug | Nome | Alias | Relazione | Data di Nascita | Medico | Note |"

    lines: list[str] = [
        "---",
        f"schema_version: {SCHEMA_VERSION}",
        f"language: {lang}",
        f"updated_at: {now_iso()}",
        "---",
        "",
        title,
        "",
        subtitle,
        "",
        "<!-- table:people -->",
        headers,
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for person in sorted(people, key=lambda p: p["slug"]):
        aliases_str = ", ".join(person["aliases"])
        row = [
            escape_cell(person["slug"]),
            escape_cell(person["name"]),
            escape_cell(aliases_str),
            escape_cell(person["relation"]),
            escape_cell(person["birth_date"]),
            escape_cell(person["doctor"]),
            escape_cell(person["notes"]),
        ]
        lines.append("| " + " | ".join(row) + " |")
    lines.append("<!-- /table:people -->")
    lines.append("")
    return "\n".join(lines)


def render_schema_markdown(lang: LanguageCode) -> str:
    """Render the self-describing SCHEMA.md contract inside ${BRAIN_HEALTHRECORDS_PATH}/."""
    return "\n".join(
        [
            "---",
            f"schema_version: {SCHEMA_VERSION}",
            "domain: healthdossier",
            f"language: {lang}",
            f"updated_at: {now_iso()}",
            "---",
            "",
            "# Health Dossier Domain BRAIN Schema",
            "",
            "This file defines the canonical, skill-independent data contract stored under `${BRAIN_HEALTHRECORDS_PATH}/`.",
            "Any skill in the `healthdossier` domain (e.g., `healthdossier-ingest`, `healthdossier-reminders`, `healthdossier-analysis`) can read this folder directly without depending on another skill's private directory.",
            "",
            "## Ownership & Access Contract",
            "- **Primary writer / maintainer:** `healthdossier-ingest` (via `scripts/healthdossier.py`).",
            "- **Companion skills (`healthdossier-*`):** Read-only consumers should parse the canonical files and HTML markers documented below; any write operation must respect the append-only diary/audit rules and human confirmation gate for `stato_attuale.md`.",
            "",
            "## Directory Layout",
            "```text",
            "${BRAIN_HEALTHRECORDS_PATH}/",
            "├── SCHEMA.md                      # This schema contract (schema_version: 1)",
            "├── persone.md                     # Family registry table (marker: <!-- table:people -->)",
            "├── tipi_referto/                  # Canonical lazy-loaded report-type schemas (<type-slug>.md)",
            "└── <person-slug>/                 # Lowercase kebab-case person folder (e.g., mario-rossi)",
            "    ├── stato_attuale.md           # Current clinical snapshot & active/discontinued therapies",
            "    ├── pendenze.md                # Open & closed follow-ups / pending visits",
            "    ├── diario/",
            "    │   └── YYYY.md                # Strictly append-only reverse-chronological yearly diary",
            "    ├── referti/",
            "    │   ├── YYYYMMDD-<slug>.<ext>  # Raw uploaded report/image (collision-safe, -AMENDED supported)",
            "    │   └── YYYYMMDD-<slug>.summary.md # Structured summary following tipi_referto/<type-slug>.md",
            "    └── ingest.jsonl               # Immutable JSONL audit log (timestamp, kind, report_type, sha256)",
            "```",
            "",
            "## Machine-Readable Markers & Table Schemas",
            "- **`persone.md`**: `<!-- table:people -->` … `<!-- /table:people -->` — columns: `Slug | Name | Aliases | Relation | Birth Date | Doctor | Notes`.",
            "- **`stato_attuale.md`**:",
            "  - Fact sections (`- **Label:** Value _(agg./upd. YYYY-MM-DD)_ — [Fonte/Source](link)`): `biometrics`, `vitals`, `diagnoses`, `history`, `lifestyle` wrapped in `<!-- section:<key> -->` … `<!-- /section:<key> -->`.",
            "  - Active therapies table (`<!-- section:therapies_active -->`): `ID | Name | Type | Dosage | Started | Source | Notes`.",
            "  - Discontinued therapies table (`<!-- section:therapies_stopped -->`): `ID | Name | Type | Dosage | Started | Stopped | Reason/Notes | Source`.",
            "- **`pendenze.md`**:",
            "  - Open items (`<!-- section:pending_open -->`) and closed items (`<!-- section:pending_closed -->`): `ID | Status | Title | Window | Target Date | Source | Notes`.",
            "  - Status values: `da-prenotare`/`to-schedule`, `prenotata`/`scheduled`, `completata`/`completed`, `annullata`/`cancelled`.",
            "- **`diario/YYYY.md`**: Entries follow `<!-- entries:start -->`, each starting with `<a id=\"YYYYMMDD-<slug>\"></a>` and `## YYYY-MM-DD — <Title>` (append-only; never edit past entries).",
            "- **`tipi_referto/<type-slug>.md`**: YAML frontmatter (`report_type`, `title`, `aliases`, `language`) + Markdown extraction checklist and `.summary.md` template.",
            "- **`ingest.jsonl`**: One JSON object per line with keys: `ingested_at`, `kind`, `person_slug`, `event_date`, `entry_id`, `diary_file`, `source_type`, `report_type`, `title`, `raw_note`, `report_file`, `summary_file`, `sha256`.",
            "",
        ]
    )


def seed_brain_report_types(root: Path) -> list[str]:
    """Copy bundled starter report-type rules into ${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/ if missing.

    Never overwrites existing files in tipi_referto/ so user customizations are preserved.
    """
    brain_dir = get_brain_report_types_dir(root)
    try:
        brain_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        die(f"Cannot create report-types directory '{brain_dir}': {exc}")

    seeded: list[str] = []
    builtin_dir = get_builtin_report_types_dir()
    if builtin_dir.is_dir():
        for src_path in sorted(builtin_dir.glob("*.md")):
            dest_path = brain_dir / src_path.name
            if not dest_path.exists():
                try:
                    shutil.copy2(src_path, dest_path)
                    seeded.append(src_path.stem)
                except OSError as exc:
                    die(f"Cannot seed starter report-type '{src_path.name}' into '{brain_dir}': {exc}")
    return seeded


def ensure_root_initialized(root: Path, lang: LanguageCode = "it") -> Path:
    """Create ${BRAIN_HEALTHRECORDS_PATH}, SCHEMA.md, persone.md, and starter tipi_referto/ idempotently."""
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        die(f"Cannot create health records directory '{root}': {exc}")

    schema_path = root / "SCHEMA.md"
    if not schema_path.exists():
        safe_write_text(schema_path, render_schema_markdown(lang))

    seed_brain_report_types(root)

    registry_path = root / "persone.md"
    if not registry_path.exists():
        safe_write_text(registry_path, render_people_markdown([], lang))
    return registry_path


def load_people(root: Path) -> tuple[list[PersonRecord], LanguageCode]:
    """Parse persone.md into structured PersonRecord rows."""
    registry_path = ensure_root_initialized(root)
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


def save_people(root: Path, people: Sequence[PersonRecord], lang: LanguageCode) -> Path:
    """Persist the updated family registry to persone.md."""
    registry_path = root / "persone.md"
    safe_write_text(registry_path, render_people_markdown(people, lang))
    return registry_path


def find_person_candidates(
    people: Sequence[PersonRecord],
    query: str,
) -> tuple[Literal["exact", "ambiguous", "not_found"], list[PersonRecord]]:
    """Resolve a person query against slug, full name, aliases, relation, and partial tokens."""
    norm_q = normalize_lookup(query)
    if not norm_q:
        return "not_found", []

    # 1. Exact slug match has highest priority
    for person in people:
        if normalize_lookup(person["slug"]) == norm_q:
            return "exact", [person]

    # 2. Exact match on full name or any registered alias
    exact_matches: list[PersonRecord] = []
    for person in people:
        names_pool = [normalize_lookup(person["name"])]
        names_pool.extend(normalize_lookup(a) for a in person["aliases"])
        if person["relation"]:
            names_pool.append(normalize_lookup(person["relation"]))
        if norm_q in names_pool:
            exact_matches.append(person)
    if len(exact_matches) == 1:
        return "exact", exact_matches
    if len(exact_matches) > 1:
        return "ambiguous", exact_matches

    # 3. Token / substring fallback (e.g., first name "Mario" matching "Mario Rossi")
    partial_matches: list[PersonRecord] = []
    for person in people:
        haystack_items = [
            normalize_lookup(person["slug"]),
            normalize_lookup(person["name"]),
            normalize_lookup(person["relation"]),
            *(normalize_lookup(a) for a in person["aliases"]),
        ]
        # Match whole token first or substring
        if any(norm_q in item.split() or norm_q in item for item in haystack_items if item):
            partial_matches.append(person)

    if len(partial_matches) == 1:
        return "exact", partial_matches
    if len(partial_matches) > 1:
        return "ambiguous", partial_matches
    return "not_found", []


def resolve_person_strict(root: Path, query: str | None) -> PersonRecord:
    """Resolve a single unambiguous person or exit with a descriptive stderr error."""
    if not query or not query.strip():
        die(
            "Missing required --person argument. Specify a person slug, name, or alias "
            "(run 'person list' to inspect registered profiles)."
        )
    people, _ = load_people(root)
    if not people:
        die(
            f"No people are registered yet under '{root}'. "
            "Register a profile first with 'person add --name ...'."
        )
    status, candidates = find_person_candidates(people, query)
    if status == "exact":
        return candidates[0]
    if status == "ambiguous":
        options = ", ".join(f"{c['name']} ({c['slug']})" for c in candidates)
        die(
            f"Ambiguous person reference '{query}'. Multiple profiles match: {options}. "
            "Ask the user to clarify and pass the exact slug."
        )
    registered = ", ".join(f"{p['name']} ({p['slug']})" for p in people)
    die(
        f"Person '{query}' not found. Registered profiles: {registered}. "
        "Confirm with the user or create a new profile with 'person add'."
    )


def ensure_person_workspace(root: Path, person: PersonRecord, lang: LanguageCode) -> Path:
    """Ensure a person's dossier folder and core files exist on disk."""
    person_dir = root / person["slug"]
    try:
        (person_dir / "diario").mkdir(parents=True, exist_ok=True)
        (person_dir / "referti").mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        die(f"Cannot initialize dossier folders for '{person['slug']}': {exc}")

    state_path = person_dir / "stato_attuale.md"
    if not state_path.exists():
        empty_facts: dict[StateSectionKey, list[FactEntry]] = {
            k: [] for k in STATE_FACT_SECTIONS
        }
        safe_write_text(
            state_path,
            render_state_markdown(person, empty_facts, [], lang),
        )

    pending_path = person_dir / "pendenze.md"
    if not pending_path.exists():
        safe_write_text(pending_path, render_pending_markdown(person, [], lang))

    audit_path = person_dir / "ingest.jsonl"
    if not audit_path.exists():
        try:
            audit_path.touch(exist_ok=True)
        except OSError as exc:
            die(f"Cannot create audit log '{audit_path}': {exc}")

    return person_dir


# ---------------------------------------------------------------------------
# Current Clinical State (stato_attuale.md) & Therapies
# ---------------------------------------------------------------------------


def render_state_markdown(
    person: PersonRecord,
    facts: dict[StateSectionKey, list[FactEntry]],
    therapies: Sequence[TherapyRecord],
    lang: LanguageCode,
) -> str:
    """Render stato_attuale.md with stable HTML markers and localized headings."""
    titles = STATE_SECTION_TITLES[lang]
    none_label = "_Nessuna voce registrata._" if lang == "it" else "_No entries recorded._"

    active_therapies = [t for t in therapies if t["status"] == "active"]
    stopped_therapies = [t for t in therapies if t["status"] == "stopped"]

    if lang == "en":
        active_header = "| ID | Medication / Treatment | Type | Dosage / Schedule | Started | Source | Notes |"
        stopped_header = "| ID | Medication / Treatment | Type | Dosage / Schedule | Started | Stopped | Reason / Notes | Source |"
    else:
        active_header = "| ID | Farmaco / Trattamento | Tipo | Posologia / Frequenza | Inizio | Fonte | Note |"
        stopped_header = "| ID | Farmaco / Trattamento | Tipo | Posologia / Frequenza | Inizio | Fine | Motivo / Note | Fonte |"

    lines: list[str] = [
        "---",
        f"schema_version: {SCHEMA_VERSION}",
        f"person_slug: {person['slug']}",
        f"name: {person['name']}",
        f"language: {lang}",
        f"updated_at: {now_iso()}",
        "---",
        "",
        f"# {titles['doc_title']} — {person['name']}",
        "",
    ]

    def append_fact_section(section_key: StateSectionKey) -> None:
        lines.append(f"## {titles[section_key]}")
        lines.append(f"<!-- section:{section_key} -->")
        entries = facts.get(section_key, [])
        if not entries:
            lines.append(none_label)
        else:
            for item in entries:
                date_part = f" _(agg. {item['date']})_" if lang == "it" else f" _(upd. {item['date']})_"
                src_label = "Fonte" if lang == "it" else "Source"
                lines.append(
                    f"- **{item['label']}:** {item['value']}{date_part} — [{src_label}]({item['source']})"
                )
        lines.append(f"<!-- /section:{section_key} -->")
        lines.append("")

    append_fact_section("biometrics")
    append_fact_section("vitals")
    append_fact_section("diagnoses")

    # Active therapies section
    lines.append(f"## {titles['therapies_active']}")
    lines.append("<!-- section:therapies_active -->")
    lines.append(active_header)
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for th in active_therapies:
        row = [
            escape_cell(th["id"]),
            escape_cell(th["name"]),
            escape_cell(th["kind"]),
            escape_cell(th["dosage"]),
            escape_cell(th["started"]),
            escape_cell(th["source"]),
            escape_cell(th["notes"]),
        ]
        lines.append("| " + " | ".join(row) + " |")
    lines.append("<!-- /section:therapies_active -->")
    lines.append("")

    # Discontinued therapies section
    lines.append(f"## {titles['therapies_stopped']}")
    lines.append("<!-- section:therapies_stopped -->")
    lines.append(stopped_header)
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for th in stopped_therapies:
        row = [
            escape_cell(th["id"]),
            escape_cell(th["name"]),
            escape_cell(th["kind"]),
            escape_cell(th["dosage"]),
            escape_cell(th["started"]),
            escape_cell(th["stopped"]),
            escape_cell(th["notes"]),
            escape_cell(th["source"]),
        ]
        lines.append("| " + " | ".join(row) + " |")
    lines.append("<!-- /section:therapies_stopped -->")
    lines.append("")

    append_fact_section("history")
    append_fact_section("lifestyle")

    return "\n".join(lines)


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


FACT_LINE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^-\s+\*\*(.+?):\*\*\s+(.+?)\s+_\((?:agg|upd)\.\s+(\d{4}-\d{2}-\d{2})\)_\s+—\s+\[[^\]]+\]\(([^)]+)\)\s*$"
)


def load_state(
    root: Path,
    person: PersonRecord,
    default_lang: LanguageCode = "it",
) -> tuple[dict[StateSectionKey, list[FactEntry]], list[TherapyRecord], LanguageCode]:
    """Parse stato_attuale.md into structured facts and therapy records."""
    person_dir = ensure_person_workspace(root, person, default_lang)
    state_path = person_dir / "stato_attuale.md"
    text = safe_read_text(state_path)
    lang = detect_document_language(text)

    facts: dict[StateSectionKey, list[FactEntry]] = {}
    for section_key in STATE_FACT_SECTIONS:
        block = extract_section_block(text, section_key)
        parsed_facts: list[FactEntry] = []
        for line in block:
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

    # Parse active therapies table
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
        if is_separator_row(cells):
            continue
        if not cells[0]:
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

    # Parse discontinued therapies table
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
        if is_separator_row(cells):
            continue
        if not cells[0]:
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

    return facts, therapies, lang


def next_therapy_id(therapies: Sequence[TherapyRecord]) -> str:
    """Compute the next sequential therapy ID (e.g., T-001)."""
    max_num = 0
    for th in therapies:
        m = THERAPY_ID_PATTERN.match(th["id"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"T-{max_num + 1:03d}"


# ---------------------------------------------------------------------------
# Pending Actions / Follow-ups (pendenze.md)
# ---------------------------------------------------------------------------


def render_pending_markdown(
    person: PersonRecord,
    items: Sequence[PendingRecord],
    lang: LanguageCode,
) -> str:
    """Render pendenze.md with open and closed follow-up tables."""
    open_items = [p for p in items if p["status"] in ("to-schedule", "scheduled")]
    closed_items = [p for p in items if p["status"] in ("completed", "cancelled")]

    # Sort open items by target_date (empty dates last), then ID
    open_items.sort(key=lambda p: (p["target_date"] or "9999-99-99", p["id"]))
    closed_items.sort(key=lambda p: (p["target_date"] or "", p["id"]), reverse=True)

    if lang == "en":
        title = f"# Pending Follow-ups & Reminders — {person['name']}"
        open_heading = "## Open Follow-ups"
        closed_heading = "## Completed / Cancelled"
        headers = "| ID | Status | Task / Visit | Window | Target Date | Source | Notes |"
    else:
        title = f"# Pendenze e Scadenze — {person['name']}"
        open_heading = "## Pendenze Aperte"
        closed_heading = "## Completate / Annullate"
        headers = "| ID | Stato | Visita / Attività | Finestra | Data Target | Fonte | Note |"

    def format_rows(rows: Sequence[PendingRecord]) -> list[str]:
        out: list[str] = [
            headers,
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
        for item in rows:
            display_status = STATUS_DISPLAY[lang][item["status"]]
            cells = [
                escape_cell(item["id"]),
                escape_cell(display_status),
                escape_cell(item["title"]),
                escape_cell(item["window"]),
                escape_cell(item["target_date"]),
                escape_cell(item["source"]),
                escape_cell(item["notes"]),
            ]
            out.append("| " + " | ".join(cells) + " |")
        return out

    lines: list[str] = [
        "---",
        f"schema_version: {SCHEMA_VERSION}",
        f"person_slug: {person['slug']}",
        f"name: {person['name']}",
        f"language: {lang}",
        f"updated_at: {now_iso()}",
        "---",
        "",
        title,
        "",
        open_heading,
        "<!-- section:pending_open -->",
        *format_rows(open_items),
        "<!-- /section:pending_open -->",
        "",
        closed_heading,
        "<!-- section:pending_closed -->",
        *format_rows(closed_items),
        "<!-- /section:pending_closed -->",
        "",
    ]
    return "\n".join(lines)


def load_pendings(
    root: Path,
    person: PersonRecord,
    default_lang: LanguageCode = "it",
) -> tuple[list[PendingRecord], LanguageCode]:
    """Parse pendenze.md into structured PendingRecord items."""
    person_dir = ensure_person_workspace(root, person, default_lang)
    pending_path = person_dir / "pendenze.md"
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
            if is_separator_row(cells):
                continue
            if not cells[0]:
                continue
            canonical_status = normalize_pending_status(cells[1])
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


def next_pending_id(items: Sequence[PendingRecord]) -> str:
    """Compute the next sequential pending ID (e.g., P-001)."""
    max_num = 0
    for item in items:
        m = PENDING_ID_PATTERN.match(item["id"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"P-{max_num + 1:03d}"


def enrich_pending_for_output(
    person: PersonRecord,
    item: PendingRecord,
    today_date: date,
) -> dict[str, object]:
    """Attach computed overdue and days_remaining fields for CLI output."""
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


# ---------------------------------------------------------------------------
# Yearly Append-Only Diary (diario/YYYY.md) & Audit Log (ingest.jsonl)
# ---------------------------------------------------------------------------


def append_audit_record(root: Path, person_slug: str, record: AuditRecord) -> Path:
    """Append an immutable JSON line to <person-slug>/ingest.jsonl."""
    audit_path = root / person_slug / "ingest.jsonl"
    try:
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        die(f"Failed to append to audit log '{audit_path}': {exc}")
    return audit_path


def render_diary_header(person: PersonRecord, year: str, lang: LanguageCode) -> str:
    """Create the initial header for a yearly diary file diario/YYYY.md."""
    if lang == "en":
        heading = f"# Clinical Diary {year} — {person['name']}"
        policy = "> Append-only chronological record. Past entries are never edited; corrections are added as new amendment entries."
    else:
        heading = f"# Diario Clinico {year} — {person['name']}"
        policy = "> Registro cronologico append-only. Le voci passate non vengono mai modificate; eventuali rettifiche si aggiungono come nuova voce."
    return "\n".join(
        [
            "---",
            f"schema_version: {SCHEMA_VERSION}",
            f"person_slug: {person['slug']}",
            f"name: {person['name']}",
            f"year: {year}",
            f"language: {lang}",
            "---",
            "",
            heading,
            "",
            policy,
            "",
            "<!-- entries:start -->",
            "",
        ]
    )


def render_diary_entry_block(entry: DiaryEntry, lang: LanguageCode) -> str:
    """Render a single immutable diary entry Markdown block."""
    if lang == "en":
        l_type = "Type"
        l_rtype = "Report Type"
        l_rec = "Recorded At"
        l_ev = "Evidence / Report"
        l_sum = "Summary"
        l_raw = "Original Note"
        l_act = "Action / Follow-up"
        l_am = "Amends Entry"
        none_act = "None"
    else:
        l_type = "Tipo"
        l_rtype = "Tipo referto"
        l_rec = "Registrato il"
        l_ev = "Fonte / Referto"
        l_sum = "Sintesi"
        l_raw = "Nota originale"
        l_act = "Azioni / Seguito"
        l_am = "Rettifica la voce"
        none_act = "Nessuna"

    lines: list[str] = [
        f'<a id="{entry["entry_id"]}"></a>',
        f"## {entry['event_date']} — {entry['title']}",
        f"- **ID:** `{entry['entry_id']}`",
        f"- **{l_type}:** `{entry['entry_type']}`",
    ]
    if entry["report_type"]:
        lines.append(f"- **{l_rtype}:** `{entry['report_type']}`")
    lines.extend(
        [
            f"- **{l_rec}:** `{entry['recorded_at']}`",
            f"- **{l_ev}:** {entry['evidence']}",
            f"- **{l_sum}:** {entry['summary']}",
        ]
    )
    if entry["raw_note"]:
        lines.append(f"- **{l_raw}:** «{entry['raw_note']}»")
    if entry["amends"]:
        lines.append(f"- **{l_am}:** `{entry['amends']}`")
    lines.append(f"- **{l_act}:** {entry['action'] or none_act}")
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def split_diary_blocks(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a diario/YYYY.md file into (header_before_entries, [(event_date, block_text)]).

    Existing entry blocks are preserved byte-for-byte so no past entry is ever altered.
    """
    marker = "<!-- entries:start -->"
    idx = text.find(marker)
    if idx == -1:
        # Fallback if marker was removed manually: treat whole file before first anchor as header
        anchor_match = ENTRY_ID_PATTERN.search(text)
        if not anchor_match:
            return text.rstrip() + "\n\n<!-- entries:start -->\n\n", []
        header = text[: anchor_match.start()].rstrip() + "\n\n<!-- entries:start -->\n\n"
        body = text[anchor_match.start() :]
    else:
        split_pos = idx + len(marker)
        header = text[:split_pos] + "\n\n"
        body = text[split_pos:].lstrip("\n")

    if not body.strip():
        return header, []

    matches = list(ENTRY_ID_PATTERN.finditer(body))
    if not matches:
        return header, []

    blocks: list[tuple[str, str]] = []
    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        chunk = body[start:end].strip() + "\n\n"
        date_match = re.search(r"(?m)^##\s+(\d{4}-\d{2}-\d{2})\s+—", chunk)
        ev_date = date_match.group(1) if date_match else "0000-00-00"
        blocks.append((ev_date, chunk))
    return header, blocks


def parse_diary_file(path: Path, person_dir: Path) -> list[DiaryEntry]:
    """Parse all DiaryEntry items from a yearly diary Markdown file."""
    text = safe_read_text(path)
    _, blocks = split_diary_blocks(text)
    rel_file = path.relative_to(person_dir).as_posix()
    entries: list[DiaryEntry] = []

    for ev_date, chunk in blocks:
        id_match = ENTRY_ID_PATTERN.search(chunk)
        entry_id = id_match.group(1) if id_match else ""
        heading_match = re.search(r"(?m)^##\s+\d{4}-\d{2}-\d{2}\s+—\s+(.+)$", chunk)
        title = heading_match.group(1).strip() if heading_match else ""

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


def append_diary_entry(
    root: Path,
    person: PersonRecord,
    event_date: str,
    title: str,
    entry_type: str,
    summary: str,
    evidence: str,
    raw_note: str,
    action: str,
    amends: str,
    custom_event_id: str | None,
    lang: LanguageCode,
    report_type: str = "",
) -> tuple[DiaryEntry, Path]:
    """Insert a brand-new immutable entry into diario/YYYY.md in reverse chronological order."""
    person_dir = ensure_person_workspace(root, person, lang)
    year = event_date[:4]
    diary_path = person_dir / "diario" / f"{year}.md"

    if diary_path.exists():
        existing_text = safe_read_text(diary_path)
        file_lang = detect_document_language(existing_text)
        header, blocks = split_diary_blocks(existing_text)
    else:
        file_lang = lang
        header = render_diary_header(person, year, file_lang)
        blocks = []

    # Collect all existing IDs in this file to guarantee strict uniqueness
    existing_ids: set[str] = set()
    for _, chunk in blocks:
        m = ENTRY_ID_PATTERN.search(chunk)
        if m:
            existing_ids.add(m.group(1))

    date_compact = event_date.replace("-", "")
    base_suffix = slugify(custom_event_id or title)[:48] or "evento"
    candidate_id = f"{date_compact}-{base_suffix}"
    counter = 2
    while candidate_id in existing_ids:
        candidate_id = f"{date_compact}-{base_suffix}-{counter}"
        counter += 1

    entry: DiaryEntry = {
        "entry_id": candidate_id,
        "event_date": event_date,
        "title": collapse_line(title),
        "entry_type": entry_type.strip().lower(),
        "report_type": report_type.strip().lower(),
        "recorded_at": now_iso(),
        "evidence": collapse_line(evidence),
        "summary": collapse_line(summary),
        "raw_note": collapse_line(raw_note),
        "action": collapse_line(action),
        "amends": collapse_line(amends),
        "diary_file": f"diario/{year}.md",
    }

    new_block = render_diary_entry_block(entry, file_lang)

    # Insert in reverse chronological position without altering any existing block text.
    insert_idx = len(blocks)
    for idx, (blk_date, _) in enumerate(blocks):
        if event_date >= blk_date:
            insert_idx = idx
            break
    blocks.insert(insert_idx, (event_date, new_block))

    final_content = header + "".join(chunk for _, chunk in blocks)
    safe_write_text(diary_path, final_content)
    return entry, diary_path


def load_all_diary_entries(
    root: Path,
    person: PersonRecord,
    year_filter: str | None = None,
) -> list[DiaryEntry]:
    """Load diary entries across all years (or a single year) in reverse chronological order."""
    person_dir = root / person["slug"]
    diario_dir = person_dir / "diario"
    if not diario_dir.is_dir():
        return []

    if year_filter:
        validate_year(year_filter)
        target_files = [diario_dir / f"{year_filter}.md"]
        files = [f for f in target_files if f.is_file()]
    else:
        files = sorted(diario_dir.glob("*.md"), reverse=True)

    all_entries: list[DiaryEntry] = []
    for fpath in files:
        all_entries.extend(parse_diary_file(fpath, person_dir))

    # Reverse chronological by event_date, then recorded_at
    all_entries.sort(key=lambda e: (e["event_date"], e["recorded_at"]), reverse=True)
    return all_entries


# ---------------------------------------------------------------------------
# Lazy-Loaded Report Types Registry (builtin references/ + BRAIN tipi_referto/)
# ---------------------------------------------------------------------------


def get_builtin_report_types_dir() -> Path:
    """Locate built-in report-type rule templates bundled inside this skill."""
    return Path(__file__).resolve().parent.parent / "references" / "report-types"


def get_brain_report_types_dir(root: Path) -> Path:
    """Locate user-defined / custom report-type rule templates inside BRAIN."""
    return root / "tipi_referto"


def parse_frontmatter_lines(markdown_text: str) -> dict[str, str]:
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


def parse_inline_yaml_list(raw: str) -> list[str]:
    """Parse a simple inline YAML list like '[a, b, c]' or comma-separated string."""
    cleaned = raw.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    items: list[str] = []
    for part in cleaned.split(","):
        token = part.strip().strip('"').strip("'")
        if token:
            items.append(token)
    return items


def parse_report_type_file(
    path: Path,
    source: Literal["brain", "builtin"],
) -> ReportTypeInfo:
    """Parse metadata from a single report-type Markdown rule file."""
    text = safe_read_text(path)
    fm = parse_frontmatter_lines(text)
    slug = fm.get("report_type", "").strip().lower() or path.stem.lower()
    title = fm.get("title", "").strip().strip('"').strip("'") or slug
    aliases = parse_inline_yaml_list(fm.get("aliases", ""))
    lang: LanguageCode = "en" if fm.get("language", "").strip().lower() == "en" else "it"
    return {
        "slug": slug,
        "title": title,
        "aliases": aliases,
        "language": lang,
        "source": source,
        "rule_path": str(path),
    }


def load_report_types(root: Path) -> list[ReportTypeInfo]:
    """Load canonical report-type schemas directly from ${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/.

    Seeds missing built-in starter templates into tipi_referto/ first so the BRAIN is always
    self-contained for any companion skill in the health domain.
    """
    seed_brain_report_types(root)
    catalog: dict[str, ReportTypeInfo] = {}

    # Fallback to builtin only if a file somehow couldn't be read from brain_dir
    builtin_dir = get_builtin_report_types_dir()
    if builtin_dir.is_dir():
        for fpath in sorted(builtin_dir.glob("*.md")):
            info = parse_report_type_file(fpath, "builtin")
            catalog[info["slug"]] = info

    brain_dir = get_brain_report_types_dir(root)
    if brain_dir.is_dir():
        for fpath in sorted(brain_dir.glob("*.md")):
            info = parse_report_type_file(fpath, "brain")
            catalog[info["slug"]] = info

    return [catalog[k] for k in sorted(catalog.keys())]


def find_report_type_candidates(
    report_types: Sequence[ReportTypeInfo],
    query: str,
) -> tuple[Literal["exact", "ambiguous", "not_found"], list[ReportTypeInfo]]:
    """Match a report type query against slugs, titles, and aliases."""
    norm_q = normalize_lookup(query)
    if not norm_q:
        return "not_found", []

    # 1. Exact slug match
    for rt in report_types:
        if normalize_lookup(rt["slug"]) == norm_q:
            return "exact", [rt]

    # 2. Exact title or alias match
    exact_matches: list[ReportTypeInfo] = []
    for rt in report_types:
        pool = [normalize_lookup(rt["title"]), *(normalize_lookup(a) for a in rt["aliases"])]
        if norm_q in pool:
            exact_matches.append(rt)
    if len(exact_matches) == 1:
        return "exact", exact_matches
    if len(exact_matches) > 1:
        return "ambiguous", exact_matches

    # 3. Partial fallback: only when the user query is a substring of a known slug/title/alias
    # (Never check `item in norm_q`, otherwise a short generic alias like 'visita' would
    # falsely swallow a brand-new specialized type such as 'visita-oculistica'.)
    partial_matches: list[ReportTypeInfo] = []
    for rt in report_types:
        haystack = [
            normalize_lookup(rt["slug"]),
            normalize_lookup(rt["title"]),
            *(normalize_lookup(a) for a in rt["aliases"]),
        ]
        if any(norm_q in item for item in haystack if item):
            partial_matches.append(rt)
    if len(partial_matches) == 1:
        return "exact", partial_matches
    if len(partial_matches) > 1:
        return "ambiguous", partial_matches
    return "not_found", []


def extract_summary_report_type(path: Path) -> str:
    """Read report_type from a .summary.md file frontmatter (or inline marker) if present."""
    if not path.is_file():
        return ""
    text = safe_read_text(path)
    fm = parse_frontmatter_lines(text)
    if "report_type" in fm:
        return fm["report_type"].strip().strip("`")
    match = re.search(r"(?m)^-\s+\*\*(?:Tipo referto|Report Type):\*\*\s*`?([^`\n]+)`?", text)
    return match.group(1).strip() if match else ""


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def cmd_init(args: CliArgs) -> None:
    """Initialize ${BRAIN_HEALTHRECORDS_PATH}, SCHEMA.md, persone.md, and starter tipi_referto/."""
    root = get_health_root()
    init_lang: LanguageCode = args.lang or "it"
    registry_path = ensure_root_initialized(root, init_lang)
    people, lang = load_people(root)
    report_types = load_report_types(root)
    emit_json(
        {
            "status": "ok",
            "schema_version": SCHEMA_VERSION,
            "root": str(root),
            "schema_path": str(root / "SCHEMA.md"),
            "registry_path": str(registry_path),
            "report_types_dir": str(get_brain_report_types_dir(root)),
            "report_types_count": len(report_types),
            "language": lang,
            "people_count": len(people),
        }
    )


def cmd_person_list(_args: CliArgs) -> None:
    """List registered people and report any directory/registry discrepancies."""
    root = get_health_root()
    people, lang = load_people(root)
    registered_slugs = {p["slug"] for p in people}

    # Check for unregistered subfolders on disk (excluding reserved root directories)
    disk_slugs: set[str] = set()
    try:
        for child in root.iterdir():
            if (
                child.is_dir()
                and not child.name.startswith(".")
                and child.name not in RESERVED_ROOT_DIRS
            ):
                disk_slugs.add(child.name)
    except OSError as exc:
        die(f"Cannot inspect directory '{root}': {exc}")

    missing_folders = sorted(registered_slugs - disk_slugs)
    unregistered_folders = sorted(disk_slugs - registered_slugs)

    emit_json(
        {
            "status": "ok",
            "root": str(root),
            "language": lang,
            "people": people,
            "discrepancies": {
                "missing_folders": missing_folders,
                "unregistered_folders": unregistered_folders,
            },
        }
    )


def cmd_person_resolve(args: CliArgs) -> None:
    """Resolve a person name, slug, or alias to a canonical profile."""
    root = get_health_root()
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


def cmd_person_add(args: CliArgs) -> None:
    """Register a new family member and bootstrap their dossier folder."""
    root = get_health_root()
    name = (args.name or "").strip()
    if not name:
        die("--name is required.")

    slug = (args.slug or "").strip() or slugify(name)
    if not SLUG_PATTERN.match(slug):
        die(f"Invalid person slug '{slug}'. Use lowercase kebab-case (e.g., mario-rossi).")
    if slug in RESERVED_ROOT_DIRS:
        die(f"Slug '{slug}' is reserved for internal healthdossier storage.")

    birth_date = (args.birth_date or "").strip()
    if birth_date:
        validate_date(birth_date, "--birth-date")

    people, registry_lang = load_people(root)
    if any(p["slug"] == slug for p in people):
        die(f"A person with slug '{slug}' is already registered.")

    # Deduplicate aliases while checking for collisions with existing people
    raw_aliases = args.alias or []
    aliases: list[str] = []
    seen_alias_norm: set[str] = set()
    existing_aliases: dict[str, str] = {}
    for existing in people:
        for ex_alias in existing["aliases"]:
            existing_aliases[normalize_lookup(ex_alias)] = existing["slug"]

    for alias in raw_aliases:
        cleaned = alias.strip()
        if not cleaned:
            continue
        norm = normalize_lookup(cleaned)
        if norm in existing_aliases:
            die(
                f"Alias '{cleaned}' is already assigned to '{existing_aliases[norm]}'. "
                "Choose a distinct alias to prevent subject ambiguity."
            )
        if norm not in seen_alias_norm:
            seen_alias_norm.add(norm)
            aliases.append(cleaned)

    person: PersonRecord = {
        "slug": slug,
        "name": name,
        "aliases": aliases,
        "relation": (args.relation or "").strip(),
        "birth_date": birth_date,
        "doctor": (args.doctor or "").strip(),
        "notes": (args.notes or "").strip(),
    }

    target_lang: LanguageCode = args.lang or registry_lang
    people.append(person)
    save_people(root, people, registry_lang)
    person_dir = ensure_person_workspace(root, person, target_lang)

    emit_json(
        {
            "status": "created",
            "person": person,
            "dossier_path": str(person_dir),
            "files": {
                "state": str(person_dir / "stato_attuale.md"),
                "pending": str(person_dir / "pendenze.md"),
                "diary_dir": str(person_dir / "diario"),
                "reports_dir": str(person_dir / "referti"),
                "audit_log": str(person_dir / "ingest.jsonl"),
            },
        }
    )


def cmd_person_update(args: CliArgs) -> None:
    """Update profile metadata or aliases for an existing registered person."""
    root = get_health_root()
    target = resolve_person_strict(root, args.person)
    people, registry_lang = load_people(root)

    # Map aliases of all OTHER people to prevent collisions
    other_aliases: dict[str, str] = {}
    for p in people:
        if p["slug"] == target["slug"]:
            continue
        for a in p["aliases"]:
            other_aliases[normalize_lookup(a)] = p["slug"]

    updated: PersonRecord | None = None
    for idx, p in enumerate(people):
        if p["slug"] != target["slug"]:
            continue
        new_rec: PersonRecord = {
            "slug": p["slug"],
            "name": (args.name.strip() if args.name else p["name"]),
            "aliases": list(p["aliases"]),
            "relation": (args.relation.strip() if args.relation is not None else p["relation"]),
            "birth_date": p["birth_date"],
            "doctor": (args.doctor.strip() if args.doctor is not None else p["doctor"]),
            "notes": (args.notes.strip() if args.notes is not None else p["notes"]),
        }
        if args.birth_date is not None:
            bd = args.birth_date.strip()
            if bd:
                validate_date(bd, "--birth-date")
            new_rec["birth_date"] = bd

        if args.remove_alias:
            to_remove = {normalize_lookup(a) for a in args.remove_alias}
            new_rec["aliases"] = [
                a for a in new_rec["aliases"] if normalize_lookup(a) not in to_remove
            ]

        if args.add_alias:
            existing_norm = {normalize_lookup(a) for a in new_rec["aliases"]}
            for a in args.add_alias:
                cleaned = a.strip()
                if not cleaned:
                    continue
                norm = normalize_lookup(cleaned)
                if norm in other_aliases:
                    die(
                        f"Alias '{cleaned}' is already assigned to '{other_aliases[norm]}'."
                    )
                if norm not in existing_norm:
                    new_rec["aliases"].append(cleaned)
                    existing_norm.add(norm)

        people[idx] = new_rec
        updated = new_rec
        break

    if updated is None:
        die(f"Person '{target['slug']}' disappeared during update.")

    save_people(root, people, registry_lang)
    emit_json({"status": "updated", "person": updated})


def cmd_log_add(args: CliArgs) -> None:
    """Append a new immutable entry to diario/YYYY.md and ingest.jsonl."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)

    ev_date = (args.date or "").strip() or today_iso()
    validate_date(ev_date, "--date")

    title = (args.title or "").strip()
    summary = (args.summary or "").strip()
    if not title:
        die("--title is required.")
    if not summary:
        die("--summary is required.")

    entry_type = (args.entry_type or "nota").strip().lower()
    if entry_type not in VALID_LOG_TYPES:
        die(f"Invalid --type '{entry_type}'. Allowed: {', '.join(VALID_LOG_TYPES)}.")

    default_evidence = (
        "Nota riportata dall'utente"
        if registry_lang == "it"
        else "Self-reported note"
    )
    evidence = (args.evidence or "").strip() or default_evidence
    raw_note = (args.raw_note or "").strip()
    action_text = (args.action_text or "").strip()
    amends = (args.amends or "").strip()

    entry, diary_path = append_diary_entry(
        root=root,
        person=person,
        event_date=ev_date,
        title=title,
        entry_type=entry_type,
        summary=summary,
        evidence=evidence,
        raw_note=raw_note,
        action=action_text,
        amends=amends,
        custom_event_id=args.event_id,
        lang=registry_lang,
    )

    audit_kind: Literal["log", "report", "amendment"] = (
        "amendment" if amends or entry_type in ("rettifica", "amendment") else "log"
    )
    audit_rec: AuditRecord = {
        "ingested_at": entry["recorded_at"],
        "kind": audit_kind,
        "person_slug": person["slug"],
        "event_date": ev_date,
        "entry_id": entry["entry_id"],
        "diary_file": entry["diary_file"],
        "source_type": args.source_type,
        "report_type": "",
        "title": entry["title"],
        "raw_note": raw_note,
        "report_file": "",
        "summary_file": "",
        "sha256": "",
    }
    append_audit_record(root, person["slug"], audit_rec)

    emit_json(
        {
            "status": "logged",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "entry": entry,
            "diary_path": str(diary_path),
            "source_link": f"{entry['diary_file']}#{entry['entry_id']}",
        }
    )


def cmd_log_list(args: CliArgs) -> None:
    """List diary entries for a person."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    entries = load_all_diary_entries(root, person, args.year)

    if args.entry_type:
        wanted = args.entry_type.strip().lower()
        entries = [e for e in entries if e["entry_type"] == wanted]

    total = len(entries)
    limited = entries[: max(1, args.limit)]
    emit_json(
        {
            "status": "ok",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "total": total,
            "returned": len(limited),
            "entries": limited,
        }
    )


def cmd_log_search(args: CliArgs) -> None:
    """Search diary entries by keyword for one person or across all people."""
    root = get_health_root()
    query = (args.query or "").strip()
    if not query:
        die("--query is required for log search.")
    norm_query = normalize_lookup(query)

    if args.all_people:
        people, _ = load_people(root)
        target_people = people
    else:
        target_people = [resolve_person_strict(root, args.person)]

    matches: list[dict[str, object]] = []
    for person in target_people:
        entries = load_all_diary_entries(root, person, args.year)
        for entry in entries:
            if args.entry_type and entry["entry_type"] != args.entry_type.strip().lower():
                continue
            blob = " ".join(
                [
                    entry["title"],
                    entry["summary"],
                    entry["raw_note"],
                    entry["evidence"],
                    entry["action"],
                    entry["entry_type"],
                ]
            )
            if norm_query in normalize_lookup(blob):
                matches.append(
                    {
                        "person_slug": person["slug"],
                        "person_name": person["name"],
                        "source_link": f"{entry['diary_file']}#{entry['entry_id']}",
                        **entry,
                    }
                )

    matches.sort(
        key=lambda m: (str(m["event_date"]), str(m["recorded_at"])),
        reverse=True,
    )
    emit_json(
        {
            "status": "ok",
            "query": query,
            "count": len(matches),
            "matches": matches[: max(1, args.limit)],
        }
    )


def cmd_report_type_list(_args: CliArgs) -> None:
    """List all known report types (lightweight catalog for lazy loading)."""
    root = get_health_root()
    ensure_root_initialized(root)
    types = load_report_types(root)
    emit_json(
        {
            "status": "ok",
            "count": len(types),
            "builtin_dir": str(get_builtin_report_types_dir()),
            "brain_dir": str(get_brain_report_types_dir(root)),
            "report_types": types,
        }
    )


def cmd_report_type_resolve(args: CliArgs) -> None:
    """Check whether a report type query matches a known type or is new."""
    root = get_health_root()
    ensure_root_initialized(root)
    query = (args.query or "").strip()
    if not query:
        die("--query must not be empty.")
    types = load_report_types(root)
    status, candidates = find_report_type_candidates(types, query)
    emit_json(
        {
            "status": status,
            "is_known": status == "exact",
            "query": query,
            "report_type": candidates[0] if status == "exact" else None,
            "candidates": candidates,
        }
    )


def cmd_report_type_show(args: CliArgs) -> None:
    """Lazy-load and return the full extraction rule Markdown for one report type."""
    root = get_health_root()
    ensure_root_initialized(root)
    wanted = (args.report_type or "").strip().lower()
    if not wanted:
        die("--type is required (e.g., --type analisi-sangue).")
    types = load_report_types(root)
    matched: ReportTypeInfo | None = None
    for rt in types:
        if rt["slug"] == wanted:
            matched = rt
            break
    if matched is None:
        known = ", ".join(rt["slug"] for rt in types) or "none"
        die(
            f"Unknown report type '{wanted}'. Known types: {known}. "
            "Run the new-report-type onboarding flow with the user and create it via 'report-type create'."
        )
    content = safe_read_text(Path(matched["rule_path"]))
    emit_json(
        {
            "status": "ok",
            "report_type": matched,
            "rules_markdown": content,
        }
    )


def cmd_report_type_create(args: CliArgs) -> None:
    """Create or update a reusable report-type rule file under ${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/."""
    root = get_health_root()
    _, registry_lang = load_people(root)

    title = (args.title or "").strip()
    if not title:
        die("--title is required.")

    slug = (args.slug or "").strip().lower() or slugify(title)
    if not SLUG_PATTERN.match(slug):
        die(f"Invalid report-type slug '{slug}'. Use lowercase kebab-case (e.g., visita-oculistica).")

    # Resolve rules Markdown body from --rules-file or --rules-text
    body = ""
    if args.rules_file:
        src_path = Path(args.rules_file).expanduser().resolve()
        if not src_path.is_file():
            die(f"--rules-file not found: '{src_path}'.")
        body = safe_read_text(src_path).strip()
    elif args.rules_text:
        body = args.rules_text.strip()
    else:
        die("Provide either --rules-text or --rules-file containing the extraction rules and template.")

    brain_dir = get_brain_report_types_dir(root)
    dest_path = brain_dir / f"{slug}.md"
    if dest_path.exists() and not args.overwrite:
        die(
            f"Report type rule '{dest_path}' already exists. "
            "Pass --overwrite only after user confirmation to update an existing rule."
        )

    aliases: list[str] = []
    seen_norm: set[str] = set()
    for raw_alias in args.alias or []:
        cleaned = raw_alias.strip()
        if cleaned and normalize_lookup(cleaned) not in seen_norm:
            seen_norm.add(normalize_lookup(cleaned))
            aliases.append(cleaned)

    target_lang: LanguageCode = args.lang or registry_lang

    # Strip any duplicate frontmatter if caller already included one in body
    body_lines = body.splitlines()
    if body_lines and body_lines[0].strip() == "---":
        try:
            closing_idx = body_lines[1:].index("---") + 2
            body = "\n".join(body_lines[closing_idx:]).lstrip("\n")
        except ValueError:
            pass

    aliases_yaml = ", ".join(aliases)
    full_md = "\n".join(
        [
            "---",
            f"report_type: {slug}",
            f"title: {collapse_line(title)}",
            f"aliases: [{aliases_yaml}]",
            f"language: {target_lang}",
            f"updated_at: {now_iso()}",
            "---",
            "",
            body,
            "",
        ]
    )
    safe_write_text(dest_path, full_md)

    info = parse_report_type_file(dest_path, "brain")
    emit_json(
        {
            "status": "updated" if args.overwrite else "created",
            "report_type": info,
        }
    )


def cmd_report_save(args: CliArgs) -> None:
    """Save a raw report (optional) + companion .summary.md, log it in diario and ingest.jsonl."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    person_dir = ensure_person_workspace(root, person, registry_lang)

    # Guard: --report-type must match a known built-in or BRAIN report-type rule
    raw_rtype = (args.report_type or "").strip().lower()
    if not raw_rtype:
        die(
            "--report-type is required. First check 'report-type list' or 'report-type resolve'; "
            "if it is a new report type, confirm extraction fields with the user and register it via 'report-type create'."
        )
    known_types = load_report_types(root)
    known_by_slug = {rt["slug"]: rt for rt in known_types}
    if raw_rtype not in known_by_slug:
        available = ", ".join(sorted(known_by_slug.keys())) or "none"
        die(
            f"Unknown --report-type '{raw_rtype}'. Known types: {available}. "
            "Inform the user this is a new report type, propose extraction fields for confirmation, "
            "and register the rule with 'report-type create' before running 'report save'."
        )
    resolved_rtype = known_by_slug[raw_rtype]

    if not args.date:
        die(
            "--date (YYYY-MM-DD) is required and must be the actual exam/report date "
            "(never guess the exam date; ask the user if unreadable)."
        )
    validate_date(args.date, "--date")

    title = (args.title or "").strip()
    diary_summary = (args.diary_summary or "").strip()
    if not title:
        die("--title is required.")
    if not diary_summary:
        die("--diary-summary is required.")

    # Resolve summary Markdown content from --summary-text or --summary-file
    summary_body = ""
    if args.summary_file:
        src_summary_path = Path(args.summary_file).expanduser().resolve()
        if not src_summary_path.is_file():
            die(f"--summary-file not found: '{src_summary_path}'.")
        summary_body = safe_read_text(src_summary_path).strip()
    elif args.summary_text:
        summary_body = args.summary_text.strip()
    else:
        die("Provide either --summary-text or --summary-file for the companion .summary.md.")

    referti_dir = person_dir / "referti"
    date_compact = args.date.replace("-", "")
    base_slug = slugify(args.report_name or title)[:48] or "referto"
    stem_base = f"{date_compact}-{base_slug}"
    if args.amended:
        stem_base = f"{stem_base}-AMENDED"

    # Copy raw source file if provided, handling filename collisions cleanly
    saved_report_rel = ""
    saved_report_path: Path | None = None
    file_hash = ""
    chosen_stem = stem_base

    if args.source_file:
        src_file = Path(args.source_file).expanduser().resolve()
        if not src_file.is_file():
            die(f"--source-file not found: '{src_file}'.")
        ext = src_file.suffix.lower() or ".bin"
        candidate_stem = stem_base
        idx = 2
        while (
            (referti_dir / f"{candidate_stem}{ext}").exists()
            or (referti_dir / f"{candidate_stem}.summary.md").exists()
        ):
            candidate_stem = f"{stem_base}-{idx}"
            idx += 1
        chosen_stem = candidate_stem
        dest_file = referti_dir / f"{chosen_stem}{ext}"
        try:
            shutil.copy2(src_file, dest_file)
        except OSError as exc:
            die(f"Failed to copy report '{src_file}' to '{dest_file}': {exc}")
        saved_report_path = dest_file
        saved_report_rel = f"referti/{dest_file.name}"
        file_hash = sha256_file(dest_file)
    else:
        candidate_stem = stem_base
        idx = 2
        while (referti_dir / f"{candidate_stem}.summary.md").exists():
            candidate_stem = f"{stem_base}-{idx}"
            idx += 1
        chosen_stem = candidate_stem

    # Write companion structured summary Markdown
    summary_path = referti_dir / f"{chosen_stem}.summary.md"
    summary_rel = f"referti/{summary_path.name}"
    safe_write_text(summary_path, summary_body + "\n")

    # Build relative evidence links from diario/YYYY.md (one directory below person root)
    state_path = person_dir / "stato_attuale.md"
    person_lang = (
        detect_document_language(safe_read_text(state_path))
        if state_path.is_file()
        else registry_lang
    )
    summary_label = "Summary" if person_lang == "en" else "Sintesi"
    amended_suffix = " (Amended)" if person_lang == "en" else " (Rettifica)"

    evidence_parts: list[str] = []
    if saved_report_rel:
        evidence_parts.append(f"[{Path(saved_report_rel).name}](../{saved_report_rel})")
    evidence_parts.append(f"[{summary_label}](../{summary_rel})")
    evidence_str = " · ".join(evidence_parts)

    entry_type = (
        ("amendment" if person_lang == "en" else "rettifica")
        if args.amended
        else ("report" if person_lang == "en" else "referto")
    )
    entry, diary_path = append_diary_entry(
        root=root,
        person=person,
        event_date=args.date,
        title=f"{title}{amended_suffix}" if args.amended else title,
        entry_type=entry_type,
        summary=diary_summary,
        evidence=evidence_str,
        raw_note=(args.raw_note or "").strip(),
        action=(args.action_text or "").strip(),
        amends=(args.amends or "").strip(),
        custom_event_id=base_slug,
        lang=person_lang,
        report_type=resolved_rtype["slug"],
    )

    audit_rec: AuditRecord = {
        "ingested_at": entry["recorded_at"],
        "kind": "amendment" if args.amended else "report",
        "person_slug": person["slug"],
        "event_date": args.date,
        "entry_id": entry["entry_id"],
        "diary_file": entry["diary_file"],
        "source_type": "amended-document" if args.amended else "document",
        "report_type": resolved_rtype["slug"],
        "title": entry["title"],
        "raw_note": (args.raw_note or "").strip(),
        "report_file": saved_report_rel,
        "summary_file": summary_rel,
        "sha256": file_hash,
    }
    append_audit_record(root, person["slug"], audit_rec)

    emit_json(
        {
            "status": "saved",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "report_type": resolved_rtype["slug"],
            "report_path": str(saved_report_path) if saved_report_path else "",
            "report_rel": saved_report_rel,
            "summary_path": str(summary_path),
            "summary_rel": summary_rel,
            "sha256": file_hash,
            "diary_path": str(diary_path),
            "diary_entry": entry,
            "source_link": summary_rel,
        }
    )


def cmd_report_list(args: CliArgs) -> None:
    """List saved reports and companion summaries for a person, optionally filtered by report type."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    referti_dir = root / person["slug"] / "referti"
    if not referti_dir.is_dir():
        emit_json(
            {
                "status": "ok",
                "person_slug": person["slug"],
                "reports": [],
            }
        )
        return

    files = sorted(
        (p for p in referti_dir.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=lambda p: p.name,
        reverse=True,
    )

    # Map stem -> report_type from companion .summary.md files
    stem_to_rtype: dict[str, str] = {}
    for fpath in files:
        if fpath.name.endswith(".summary.md"):
            stem = fpath.name[: -len(".summary.md")]
            stem_to_rtype[stem] = extract_summary_report_type(fpath)

    wanted_rtype = (args.report_type or "").strip().lower()
    items: list[dict[str, object]] = []
    for fpath in files:
        is_summary = fpath.name.endswith(".summary.md")
        stem = fpath.name[: -len(".summary.md")] if is_summary else fpath.stem
        rtype = stem_to_rtype.get(stem, "")
        if wanted_rtype and rtype != wanted_rtype:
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
    emit_json(
        {
            "status": "ok",
            "person_slug": person["slug"],
            "person_name": person["name"],
            "report_type_filter": wanted_rtype,
            "count": len(items),
            "reports": items,
        }
    )


def compute_pending_schedule(
    due_date_str: str | None,
    within_months: int | None,
    within_days: int | None,
    reference_date_str: str | None,
    window_text: str | None,
    lang: LanguageCode,
) -> tuple[str, str]:
    """Resolve target_date and human window description from pending schedule flags."""
    ref_date = validate_date(reference_date_str, "--reference-date") if reference_date_str else date.today()
    target_date = ""
    window = (window_text or "").strip()

    if due_date_str:
        parsed_due = validate_date(due_date_str, "--due-date")
        target_date = parsed_due.isoformat()
        if not window:
            window = target_date
    elif within_months is not None:
        computed = add_months(ref_date, within_months)
        target_date = computed.isoformat()
        if not window:
            if lang == "en":
                unit = "month" if within_months == 1 else "months"
                window = f"Within {within_months} {unit} (from {ref_date.isoformat()})"
            else:
                unit = "mese" if within_months == 1 else "mesi"
                window = f"Entro {within_months} {unit} (da {ref_date.isoformat()})"
    elif within_days is not None:
        if within_days <= 0:
            die(f"--within-days must be a positive integer, got {within_days}.")
        computed = date.fromordinal(ref_date.toordinal() + within_days)
        target_date = computed.isoformat()
        if not window:
            if lang == "en":
                unit = "day" if within_days == 1 else "days"
                window = f"Within {within_days} {unit} (from {ref_date.isoformat()})"
            else:
                unit = "giorno" if within_days == 1 else "giorni"
                window = f"Entro {within_days} {unit} (da {ref_date.isoformat()})"

    return target_date, window


def cmd_pending_add(args: CliArgs) -> None:
    """Add a new pending visit, test, or follow-up to pendenze.md."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    items, lang = load_pendings(root, person, registry_lang)

    title = (args.title or "").strip()
    source = (args.source or "").strip()
    if not title:
        die("--title is required.")
    if not source:
        die("--source is required to guarantee 100% traceability (e.g., diario/2026.md#id or referti/...).")

    canonical_status: PendingStatusCanonical = (
        normalize_pending_status(args.status) if args.status else "to-schedule"
    )
    if canonical_status not in ("to-schedule", "scheduled"):
        die("New pending items must have status 'da-prenotare'/'to-schedule' or 'prenotata'/'scheduled'.")

    target_date, window = compute_pending_schedule(
        due_date_str=args.due_date,
        within_months=args.within_months,
        within_days=args.within_days,
        reference_date_str=args.reference_date,
        window_text=args.window,
        lang=lang,
    )

    new_item: PendingRecord = {
        "id": next_pending_id(items),
        "status": canonical_status,
        "status_display": STATUS_DISPLAY[lang][canonical_status],
        "title": title,
        "window": window,
        "target_date": target_date,
        "source": source,
        "notes": (args.notes or "").strip(),
    }
    items.append(new_item)
    pending_path = root / person["slug"] / "pendenze.md"
    safe_write_text(pending_path, render_pending_markdown(person, items, lang))

    emit_json(
        {
            "status": "added",
            "pending_path": str(pending_path),
            "item": enrich_pending_for_output(person, new_item, date.today()),
        }
    )


def cmd_pending_list(args: CliArgs) -> None:
    """List pending follow-ups for a single person or across the entire family."""
    root = get_health_root()
    if args.all_people:
        target_people, registry_lang = load_people(root)
    else:
        _, registry_lang = load_people(root)
        target_people = [resolve_person_strict(root, args.person)]

    due_before: date | None = (
        validate_date(args.due_before, "--due-before") if args.due_before else None
    )
    today_d = date.today()
    results: list[dict[str, object]] = []

    for person in target_people:
        items, _ = load_pendings(root, person, registry_lang)
        for item in items:
            if not args.include_closed and item["status"] in ("completed", "cancelled"):
                continue
            if due_before is not None:
                if not item["target_date"] or not DATE_PATTERN.match(item["target_date"]):
                    continue
                if datetime.strptime(item["target_date"], "%Y-%m-%d").date() > due_before:
                    continue
            results.append(enrich_pending_for_output(person, item, today_d))

    results.sort(
        key=lambda r: (
            str(r["target_date"] or "9999-99-99"),
            str(r["person_slug"]),
            str(r["id"]),
        )
    )
    emit_json(
        {
            "status": "ok",
            "scope": "all-people" if args.all_people else target_people[0]["slug"],
            "count": len(results),
            "items": results,
        }
    )


def cmd_pending_update(args: CliArgs) -> None:
    """Update status, schedule, or notes on an existing pending item."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    items, lang = load_pendings(root, person, registry_lang)

    target_id = (args.item_id or "").strip().upper()
    if not target_id:
        die("--id is required (e.g., P-001).")

    found_idx: int | None = None
    for idx, item in enumerate(items):
        if item["id"].upper() == target_id:
            found_idx = idx
            break
    if found_idx is None:
        die(f"Pending item '{target_id}' not found for '{person['slug']}'.")

    item = items[found_idx]
    if args.status:
        new_st = normalize_pending_status(args.status)
        item["status"] = new_st
        item["status_display"] = STATUS_DISPLAY[lang][new_st]

    if (
        args.due_date is not None
        or args.within_months is not None
        or args.within_days is not None
        or args.window is not None
    ):
        new_target, new_window = compute_pending_schedule(
            due_date_str=args.due_date,
            within_months=args.within_months,
            within_days=args.within_days,
            reference_date_str=args.reference_date,
            window_text=args.window,
            lang=lang,
        )
        if new_target:
            item["target_date"] = new_target
        if new_window:
            item["window"] = new_window

    if args.title:
        item["title"] = args.title.strip()
    if args.source:
        item["source"] = args.source.strip()
    if args.notes is not None:
        item["notes"] = args.notes.strip()

    pending_path = root / person["slug"] / "pendenze.md"
    safe_write_text(pending_path, render_pending_markdown(person, items, lang))
    emit_json(
        {
            "status": "updated",
            "pending_path": str(pending_path),
            "item": enrich_pending_for_output(person, item, date.today()),
        }
    )


def cmd_pending_complete(args: CliArgs) -> None:
    """Mark a pending item as completed and move it to the closed table."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    items, lang = load_pendings(root, person, registry_lang)

    target_id = (args.item_id or "").strip().upper()
    if not target_id:
        die("--id is required (e.g., P-001).")

    comp_date = (args.completed_date or "").strip() or today_iso()
    validate_date(comp_date, "--completed-date")

    found: PendingRecord | None = None
    for item in items:
        if item["id"].upper() == target_id:
            item["status"] = "completed"
            item["status_display"] = STATUS_DISPLAY[lang]["completed"]
            item["target_date"] = comp_date
            if args.source:
                item["source"] = args.source.strip()
            if args.outcome:
                prefix = f"[{comp_date}] "
                item["notes"] = (
                    f"{item['notes']} | {prefix}{args.outcome.strip()}"
                    if item["notes"]
                    else f"{prefix}{args.outcome.strip()}"
                )
            found = item
            break

    if found is None:
        die(f"Pending item '{target_id}' not found for '{person['slug']}'.")

    pending_path = root / person["slug"] / "pendenze.md"
    safe_write_text(pending_path, render_pending_markdown(person, items, lang))
    emit_json(
        {
            "status": "completed",
            "pending_path": str(pending_path),
            "item": enrich_pending_for_output(person, found, date.today()),
        }
    )


def cmd_therapy_add(args: CliArgs) -> None:
    """Add an active medication or treatment to stato_attuale.md."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)

    name = (args.name or "").strip()
    dosage = (args.dosage or "").strip()
    source = (args.source or "").strip()
    if not name:
        die("--name is required.")
    if not dosage:
        die("--dosage is required.")
    if not source:
        die("--source is required to guarantee 100% traceability.")

    kind = (args.kind or ("farmaco" if lang == "it" else "medication")).strip().lower()
    if kind not in VALID_THERAPY_KINDS:
        die(f"Invalid --kind '{kind}'. Allowed: {', '.join(VALID_THERAPY_KINDS)}.")

    started = (args.started or "").strip() or today_iso()
    validate_date(started, "--started")

    new_therapy: TherapyRecord = {
        "id": next_therapy_id(therapies),
        "name": name,
        "kind": kind,
        "dosage": dosage,
        "started": started,
        "stopped": "",
        "status": "active",
        "source": source,
        "notes": (args.notes or "").strip(),
    }
    therapies.append(new_therapy)
    state_path = root / person["slug"] / "stato_attuale.md"
    safe_write_text(state_path, render_state_markdown(person, facts, therapies, lang))

    emit_json(
        {
            "status": "added",
            "person_slug": person["slug"],
            "state_path": str(state_path),
            "therapy": new_therapy,
        }
    )


def cmd_therapy_stop(args: CliArgs) -> None:
    """Move an active medication/treatment to the discontinued table in stato_attuale.md."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)

    target_id = (args.item_id or "").strip().upper()
    reason = (args.reason or "").strip()
    if not target_id:
        die("--id is required (e.g., T-001).")
    if not reason:
        die("--reason is required when stopping a therapy or treatment.")

    stopped = (args.stopped or "").strip() or today_iso()
    validate_date(stopped, "--stopped")

    found: TherapyRecord | None = None
    for th in therapies:
        if th["id"].upper() == target_id:
            if th["status"] == "stopped":
                die(f"Therapy '{target_id}' is already marked as stopped.")
            th["status"] = "stopped"
            th["stopped"] = stopped
            th["notes"] = f"{reason} ({th['notes']})" if th["notes"] else reason
            if args.source:
                th["source"] = args.source.strip()
            found = th
            break

    if found is None:
        die(f"Therapy '{target_id}' not found for '{person['slug']}'.")

    state_path = root / person["slug"] / "stato_attuale.md"
    safe_write_text(state_path, render_state_markdown(person, facts, therapies, lang))

    emit_json(
        {
            "status": "stopped",
            "person_slug": person["slug"],
            "state_path": str(state_path),
            "therapy": found,
        }
    )


def cmd_therapy_list(args: CliArgs) -> None:
    """List active (and optionally stopped) therapies for one person or the whole family."""
    root = get_health_root()
    if args.all_people:
        target_people, registry_lang = load_people(root)
    else:
        _, registry_lang = load_people(root)
        target_people = [resolve_person_strict(root, args.person)]

    out: list[dict[str, object]] = []
    for person in target_people:
        _, therapies, _ = load_state(root, person, registry_lang)
        for th in therapies:
            if not args.include_stopped and th["status"] != "active":
                continue
            out.append(
                {
                    "person_slug": person["slug"],
                    "person_name": person["name"],
                    **th,
                }
            )

    emit_json(
        {
            "status": "ok",
            "scope": "all-people" if args.all_people else target_people[0]["slug"],
            "count": len(out),
            "therapies": out,
        }
    )


def cmd_state_show(args: CliArgs) -> None:
    """Return structured clinical state and therapies for a person."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)
    state_path = root / person["slug"] / "stato_attuale.md"

    emit_json(
        {
            "status": "ok",
            "person": person,
            "language": lang,
            "state_path": str(state_path),
            "facts": facts,
            "therapies_active": [t for t in therapies if t["status"] == "active"],
            "therapies_stopped": [t for t in therapies if t["status"] == "stopped"],
        }
    )


def cmd_state_add_fact(args: CliArgs) -> None:
    """Add or update a traceable clinical fact in stato_attuale.md."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)

    section = args.section
    if section not in STATE_FACT_SECTIONS:
        die(f"Invalid --section. Allowed: {', '.join(STATE_FACT_SECTIONS)}.")

    label = (args.label or "").strip()
    value = (args.value or "").strip()
    source = (args.source or "").strip()
    if not label or not value:
        die("--label and --value are required.")
    if not source:
        die("--source is required to guarantee 100% traceability.")

    fact_date = (args.date or "").strip() or today_iso()
    validate_date(fact_date, "--date")

    new_fact: FactEntry = {
        "label": label,
        "value": value,
        "date": fact_date,
        "source": source,
    }

    section_list = facts[section]
    replaced = False
    if args.replace_label:
        norm_lbl = normalize_lookup(label)
        for idx, existing in enumerate(section_list):
            if normalize_lookup(existing["label"]) == norm_lbl:
                section_list[idx] = new_fact
                replaced = True
                break
    if not replaced:
        section_list.append(new_fact)

    state_path = root / person["slug"] / "stato_attuale.md"
    safe_write_text(state_path, render_state_markdown(person, facts, therapies, lang))
    emit_json(
        {
            "status": "updated" if replaced else "added",
            "person_slug": person["slug"],
            "section": section,
            "fact": new_fact,
            "state_path": str(state_path),
        }
    )


def cmd_state_remove_fact(args: CliArgs) -> None:
    """Remove a clinical fact by label from a section of stato_attuale.md."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)

    section = args.section
    if section not in STATE_FACT_SECTIONS:
        die(f"Invalid --section. Allowed: {', '.join(STATE_FACT_SECTIONS)}.")
    label = (args.label or "").strip()
    if not label:
        die("--label is required.")

    norm_lbl = normalize_lookup(label)
    before = len(facts[section])
    facts[section] = [
        f for f in facts[section] if normalize_lookup(f["label"]) != norm_lbl
    ]
    removed_count = before - len(facts[section])
    if removed_count == 0:
        die(f"No fact with label '{label}' found in section '{section}' for '{person['slug']}'.")

    state_path = root / person["slug"] / "stato_attuale.md"
    safe_write_text(state_path, render_state_markdown(person, facts, therapies, lang))
    emit_json(
        {
            "status": "removed",
            "person_slug": person["slug"],
            "section": section,
            "label": label,
            "removed_count": removed_count,
        }
    )


def cmd_overview(args: CliArgs) -> None:
    """Generate a consolidated snapshot for one person or a family-wide dashboard."""
    root = get_health_root()
    today_d = date.today()

    if args.all_people:
        people, registry_lang = load_people(root)
        summaries: list[dict[str, object]] = []
        all_open_pendings: list[dict[str, object]] = []
        for person in people:
            _, therapies, _ = load_state(root, person, registry_lang)
            pendings, _ = load_pendings(root, person, registry_lang)
            open_p = [
                enrich_pending_for_output(person, p, today_d)
                for p in pendings
                if p["status"] in ("to-schedule", "scheduled")
            ]
            all_open_pendings.extend(open_p)
            active_th = [t for t in therapies if t["status"] == "active"]
            summaries.append(
                {
                    "slug": person["slug"],
                    "name": person["name"],
                    "relation": person["relation"],
                    "active_therapies_count": len(active_th),
                    "active_therapies": active_th,
                    "open_pendings_count": len(open_p),
                }
            )
        all_open_pendings.sort(
            key=lambda r: (str(r["target_date"] or "9999-99-99"), str(r["person_slug"]))
        )
        emit_json(
            {
                "status": "ok",
                "scope": "all-people",
                "people_count": len(people),
                "people": summaries,
                "open_pendings": all_open_pendings,
            }
        )
        return

    person = resolve_person_strict(root, args.person)
    _, registry_lang = load_people(root)
    facts, therapies, lang = load_state(root, person, registry_lang)
    pendings, _ = load_pendings(root, person, registry_lang)
    recent_entries = load_all_diary_entries(root, person)[: max(1, args.recent_logs)]
    referti_dir = root / person["slug"] / "referti"
    report_count = (
        sum(
            1
            for p in referti_dir.iterdir()
            if p.is_file() and not p.name.endswith(".summary.md") and not p.name.startswith(".")
        )
        if referti_dir.is_dir()
        else 0
    )

    open_p = [
        enrich_pending_for_output(person, p, today_d)
        for p in pendings
        if p["status"] in ("to-schedule", "scheduled")
    ]
    emit_json(
        {
            "status": "ok",
            "scope": person["slug"],
            "language": lang,
            "person": person,
            "facts": facts,
            "active_therapies": [t for t in therapies if t["status"] == "active"],
            "open_pendings": open_p,
            "recent_diary": recent_entries,
            "reports_count": report_count,
        }
    )


def cmd_audit_list(args: CliArgs) -> None:
    """Read immutable ingestion audit records from ingest.jsonl."""
    root = get_health_root()
    person = resolve_person_strict(root, args.person)
    audit_path = root / person["slug"] / "ingest.jsonl"
    if not audit_path.is_file():
        emit_json(
            {
                "status": "ok",
                "person_slug": person["slug"],
                "records": [],
            }
        )
        return

    records: list[dict[str, object]] = []
    for line_no, raw_line in enumerate(safe_read_text(audit_path).splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            loaded: object = json.loads(stripped)
            if isinstance(loaded, dict):
                records.append({str(k): v for k, v in loaded.items()})
        except json.JSONDecodeError as exc:
            die(f"Corrupted JSON line {line_no} in '{audit_path}': {exc}")

    records.reverse()
    emit_json(
        {
            "status": "ok",
            "person_slug": person["slug"],
            "total": len(records),
            "records": records[: max(1, args.limit)],
        }
    )


# ---------------------------------------------------------------------------
# Argument parser construction
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build the strictly flag-based CLI parser."""
    parser = argparse.ArgumentParser(
        prog="healthdossier.py",
        description="Deterministic multi-person health dossier manager for Hermes Agent.",
    )
    sub = parser.add_subparsers(dest="group", required=True)

    # init
    p_init = sub.add_parser("init", help="Initialize ${BRAIN_HEALTHRECORDS_PATH} and persone.md.")
    p_init.add_argument("--lang", choices=("it", "en"), default="it", help="Default template language.")

    # person
    p_person = sub.add_parser("person", help="Manage family member profiles and aliases.")
    sub_person = p_person.add_subparsers(dest="action", required=True)

    sub_person.add_parser("list", help="List registered people and detect folder discrepancies.")

    p_p_res = sub_person.add_parser("resolve", help="Resolve a name, slug, or alias.")
    p_p_res.add_argument("--query", required=True, help="Name, slug, relation, or alias to resolve.")

    p_p_add = sub_person.add_parser("add", help="Register a new person and bootstrap their dossier.")
    p_p_add.add_argument("--name", required=True, help="Full display name (e.g., 'Mario Rossi').")
    p_p_add.add_argument("--slug", help="Optional canonical kebab-case slug (auto-derived if omitted).")
    p_p_add.add_argument("--alias", action="append", help="Repeatable alias (e.g., --alias mamma --alias madre).")
    p_p_add.add_argument("--relation", help="Relationship label (e.g., io, moglie, madre, figlio).")
    p_p_add.add_argument("--birth-date", help="Optional birth date in YYYY-MM-DD format.")
    p_p_add.add_argument("--doctor", help="Optional primary doctor or pediatrician.")
    p_p_add.add_argument("--notes", help="Optional administrative notes.")
    p_p_add.add_argument("--lang", choices=("it", "en"), default=None, help="Dossier template language (inherits registry language if omitted).")

    p_p_upd = sub_person.add_parser("update", help="Update profile fields or aliases for a person.")
    p_p_upd.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_p_upd.add_argument("--name", help="Updated display name.")
    p_p_upd.add_argument("--add-alias", action="append", help="Repeatable alias to add.")
    p_p_upd.add_argument("--remove-alias", action="append", help="Repeatable alias to remove.")
    p_p_upd.add_argument("--relation", help="Updated relation.")
    p_p_upd.add_argument("--birth-date", help="Updated birth date (YYYY-MM-DD or empty to clear).")
    p_p_upd.add_argument("--doctor", help="Updated doctor name.")
    p_p_upd.add_argument("--notes", help="Updated notes.")

    # log
    p_log = sub.add_parser("log", help="Append-only yearly clinical diary commands.")
    sub_log = p_log.add_subparsers(dest="action", required=True)

    p_l_add = sub_log.add_parser("add", help="Append a new immutable entry to diario/YYYY.md.")
    p_l_add.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_l_add.add_argument("--date", help="Event date in YYYY-MM-DD format (defaults to today; supports historical dates).")
    p_l_add.add_argument("--title", required=True, help="Concise title for the event.")
    p_l_add.add_argument("--type", dest="entry_type", default="nota", help=f"Event type ({', '.join(VALID_LOG_TYPES)}).")
    p_l_add.add_argument("--summary", required=True, help="Structured summary of what happened.")
    p_l_add.add_argument("--raw-note", help="Verbatim original user note or voice transcription.")
    p_l_add.add_argument(
        "--source-type",
        choices=("user-note", "voice-note", "document", "amended-document"),
        default="user-note",
        help="Origin of the ingested entry for ingest.jsonl.",
    )
    p_l_add.add_argument("--evidence", help="Source description or relative link.")
    p_l_add.add_argument("--action", dest="action_text", help="Required follow-up or next step.")
    p_l_add.add_argument("--amends", help="Existing diary entry ID being amended (append-only correction).")
    p_l_add.add_argument("--event-id", help="Optional custom slug suffix for the anchor ID.")

    p_l_list = sub_log.add_parser("list", help="List diary entries for a person.")
    p_l_list.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_l_list.add_argument("--year", help="Optional 4-digit year filter (YYYY).")
    p_l_list.add_argument("--type", dest="entry_type", help="Optional event type filter.")
    p_l_list.add_argument("--limit", type=int, default=20, help="Maximum entries to return.")

    p_l_search = sub_log.add_parser("search", help="Search diary history by keyword.")
    p_l_search.add_argument("--person", help="Person slug, name, or alias (omit only with --all-people).")
    p_l_search.add_argument("--all-people", action="store_true", help="Search across all family members.")
    p_l_search.add_argument("--query", required=True, help="Case- and accent-insensitive keyword.")
    p_l_search.add_argument("--year", help="Optional 4-digit year filter (YYYY).")
    p_l_search.add_argument("--type", dest="entry_type", help="Optional event type filter.")
    p_l_search.add_argument("--limit", type=int, default=30, help="Maximum matches to return.")

    # report-type
    p_rt = sub.add_parser("report-type", help="Manage lazy-loaded report-type extraction rules.")
    sub_rt = p_rt.add_subparsers(dest="action", required=True)

    sub_rt.add_parser("list", help="List known report types (built-in + BRAIN custom rules).")

    p_rt_res = sub_rt.add_parser("resolve", help="Check if a report description/slug matches a known type.")
    p_rt_res.add_argument("--query", required=True, help="Report type name, slug, or keyword to resolve.")

    p_rt_show = sub_rt.add_parser("show", help="Lazy-load the full Markdown extraction rules for one report type.")
    p_rt_show.add_argument("--type", dest="report_type", required=True, help="Report type slug (e.g., analisi-sangue).")

    p_rt_create = sub_rt.add_parser("create", help="Save a new (or updated) report-type rule under tipi_referto/.")
    p_rt_create.add_argument("--slug", help="Kebab-case slug (auto-derived from --title if omitted).")
    p_rt_create.add_argument("--title", required=True, help="Human-readable report type title.")
    p_rt_create.add_argument("--alias", action="append", help="Repeatable alias for recognition (e.g., --alias oculista).")
    p_rt_create.add_argument("--rules-text", help="Markdown extraction rules and .summary.md template.")
    p_rt_create.add_argument("--rules-file", help="Path to a Markdown file containing the extraction rules.")
    p_rt_create.add_argument("--lang", choices=("it", "en"), default=None, help="Rule language (inherits registry language if omitted).")
    p_rt_create.add_argument("--overwrite", action="store_true", help="Overwrite an existing custom rule file in tipi_referto/.")

    # report
    p_rep = sub.add_parser("report", help="Save and list medical reports and summaries.")
    sub_rep = p_rep.add_subparsers(dest="action", required=True)

    p_r_save = sub_rep.add_parser("save", help="Save report asset + .summary.md and log to diary & audit.")
    p_r_save.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_r_save.add_argument("--report-type", required=True, help="Known report-type slug (verified against built-in + tipi_referto/).")
    p_r_save.add_argument("--date", required=True, help="Actual exam/report date in YYYY-MM-DD format.")
    p_r_save.add_argument("--title", required=True, help="Human-readable report title.")
    p_r_save.add_argument("--source-file", help="Path to raw PDF/image report to copy into referti/.")
    p_r_save.add_argument("--report-name", help="Short filename slug (derived from --title if omitted).")
    p_r_save.add_argument("--summary-text", help="Markdown content for the companion .summary.md.")
    p_r_save.add_argument("--summary-file", help="Path to a Markdown file to use as companion .summary.md.")
    p_r_save.add_argument("--diary-summary", required=True, help="Concise clinical summary for the diary entry.")
    p_r_save.add_argument("--raw-note", help="Optional verbatim user message.")
    p_r_save.add_argument("--action", dest="action_text", help="Optional recommended follow-up.")
    p_r_save.add_argument("--amended", action="store_true", help="Save as an amended report (-AMENDED suffix).")
    p_r_save.add_argument("--amends", help="Optional previous diary entry ID being amended.")

    p_r_list = sub_rep.add_parser("list", help="List saved report files and summaries.")
    p_r_list.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_r_list.add_argument("--report-type", help="Optional filter by report-type slug.")

    # pending
    p_pend = sub.add_parser("pending", help="Manage pending visits, exams, and follow-ups.")
    sub_pend = p_pend.add_subparsers(dest="action", required=True)

    p_pe_add = sub_pend.add_parser("add", help="Add a pending visit/follow-up to pendenze.md.")
    p_pe_add.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_pe_add.add_argument("--title", required=True, help="Pending visit or task description.")
    p_pe_add.add_argument("--status", default="da-prenotare", help="Initial status: da-prenotare | prenotata.")
    p_pe_add.add_argument("--due-date", help="Exact due/appointment date (YYYY-MM-DD).")
    p_pe_add.add_argument("--within-months", type=int, help="Relative window in months (e.g., 6 for 'entro 6 mesi').")
    p_pe_add.add_argument("--within-days", type=int, help="Relative window in days.")
    p_pe_add.add_argument("--reference-date", help="Anchor date (YYYY-MM-DD) for --within-months/--within-days.")
    p_pe_add.add_argument("--window", help="Human-readable timeframe label (e.g., 'Entro 6 mesi').")
    p_pe_add.add_argument("--source", required=True, help="Source diary/report link for traceability.")
    p_pe_add.add_argument("--notes", help="Optional details (doctor, clinic, preparation).")

    p_pe_list = sub_pend.add_parser("list", help="List pending follow-ups for one person or everyone.")
    p_pe_list.add_argument("--person", help="Person slug, name, or alias (omit only with --all-people).")
    p_pe_list.add_argument("--all-people", action="store_true", help="List pending items across the entire family.")
    p_pe_list.add_argument("--include-closed", action="store_true", help="Include completed and cancelled items.")
    p_pe_list.add_argument("--due-before", help="Only include items with target date <= YYYY-MM-DD.")

    p_pe_upd = sub_pend.add_parser("update", help="Update an existing pending item.")
    p_pe_upd.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_pe_upd.add_argument("--id", dest="item_id", required=True, help="Pending item ID (e.g., P-001).")
    p_pe_upd.add_argument("--title", help="Updated title.")
    p_pe_upd.add_argument("--status", help="Updated status (da-prenotare, prenotata, completata, annullata).")
    p_pe_upd.add_argument("--due-date", help="Updated target date (YYYY-MM-DD).")
    p_pe_upd.add_argument("--within-months", type=int, help="Recompute target date N months from reference date.")
    p_pe_upd.add_argument("--within-days", type=int, help="Recompute target date N days from reference date.")
    p_pe_upd.add_argument("--reference-date", help="Reference date (YYYY-MM-DD) for relative recomputation.")
    p_pe_upd.add_argument("--window", help="Updated timeframe label.")
    p_pe_upd.add_argument("--source", help="Updated source reference.")
    p_pe_upd.add_argument("--notes", help="Updated notes.")

    p_pe_comp = sub_pend.add_parser("complete", help="Mark a pending item as completed.")
    p_pe_comp.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_pe_comp.add_argument("--id", dest="item_id", required=True, help="Pending item ID (e.g., P-001).")
    p_pe_comp.add_argument("--completed-date", help="Completion date (YYYY-MM-DD, defaults to today).")
    p_pe_comp.add_argument("--outcome", help="Brief completion note or result.")
    p_pe_comp.add_argument("--source", help="Diary/report reference for the completed visit.")

    # therapy
    p_th = sub.add_parser("therapy", help="Manage active and discontinued medications/treatments.")
    sub_th = p_th.add_subparsers(dest="action", required=True)

    p_t_add = sub_th.add_parser("add", help="Add an active medication or treatment.")
    p_t_add.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_t_add.add_argument("--name", required=True, help="Medication or treatment name.")
    p_t_add.add_argument("--kind", help=f"Kind ({', '.join(VALID_THERAPY_KINDS)}).")
    p_t_add.add_argument("--dosage", required=True, help="Dosage, frequency, or treatment schedule.")
    p_t_add.add_argument("--started", help="Start date in YYYY-MM-DD format (defaults to today).")
    p_t_add.add_argument("--source", required=True, help="Source diary/report link for traceability.")
    p_t_add.add_argument("--notes", help="Optional clinical notes.")

    p_t_stop = sub_th.add_parser("stop", help="Stop an active therapy and move it to discontinued.")
    p_t_stop.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_t_stop.add_argument("--id", dest="item_id", required=True, help="Therapy ID (e.g., T-001).")
    p_t_stop.add_argument("--stopped", help="Stop date in YYYY-MM-DD format (defaults to today).")
    p_t_stop.add_argument("--reason", required=True, help="Reason for stopping or replacement therapy.")
    p_t_stop.add_argument("--source", help="Optional diary/report reference for discontinuation.")

    p_t_list = sub_th.add_parser("list", help="List therapies for one person or the whole family.")
    p_t_list.add_argument("--person", help="Person slug, name, or alias (omit only with --all-people).")
    p_t_list.add_argument("--all-people", action="store_true", help="List therapies across all family members.")
    p_t_list.add_argument("--include-stopped", action="store_true", help="Include discontinued therapies.")

    # state
    p_st = sub.add_parser("state", help="Inspect or update current clinical state facts.")
    sub_st = p_st.add_subparsers(dest="action", required=True)

    p_s_show = sub_st.add_parser("show", help="Show parsed stato_attuale.md for a person.")
    p_s_show.add_argument("--person", required=True, help="Person slug, name, or unique alias.")

    p_s_add = sub_st.add_parser("add-fact", help="Add or replace a traceable fact in stato_attuale.md.")
    p_s_add.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_s_add.add_argument("--section", choices=STATE_FACT_SECTIONS, required=True, help="Target clinical section.")
    p_s_add.add_argument("--label", required=True, help="Fact label (e.g., 'Peso', 'Allergie').")
    p_s_add.add_argument("--value", required=True, help="Fact value (e.g., '74 kg').")
    p_s_add.add_argument("--source", required=True, help="Source diary/report link for traceability.")
    p_s_add.add_argument("--date", help="Observation date (YYYY-MM-DD, defaults to today).")
    p_s_add.add_argument("--replace-label", action="store_true", help="Replace existing fact with the same label.")

    p_s_rem = sub_st.add_parser("remove-fact", help="Remove a fact from stato_attuale.md.")
    p_s_rem.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_s_rem.add_argument("--section", choices=STATE_FACT_SECTIONS, required=True, help="Target clinical section.")
    p_s_rem.add_argument("--label", required=True, help="Fact label to remove.")

    # overview
    p_ov = sub.add_parser("overview", help="Consolidated view for one person or family dashboard.")
    p_ov.add_argument("--person", help="Person slug, name, or alias (omit only with --all-people).")
    p_ov.add_argument("--all-people", action="store_true", help="Show family-wide therapies & pending dashboard.")
    p_ov.add_argument("--recent-logs", type=int, default=5, help="Number of recent diary entries to include.")

    # audit
    p_aud = sub.add_parser("audit", help="Inspect immutable ingestion audit log (ingest.jsonl).")
    sub_aud = p_aud.add_subparsers(dest="action", required=True)
    p_a_list = sub_aud.add_parser("list", help="List recent audit records for a person.")
    p_a_list.add_argument("--person", required=True, help="Person slug, name, or unique alias.")
    p_a_list.add_argument("--limit", type=int, default=20, help="Maximum records to return.")

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Parse CLI arguments and dispatch to the matching command handler."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=CliArgs())

    try:
        if args.group == "init":
            cmd_init(args)
        elif args.group == "person":
            if args.action == "list":
                cmd_person_list(args)
            elif args.action == "resolve":
                cmd_person_resolve(args)
            elif args.action == "add":
                cmd_person_add(args)
            elif args.action == "update":
                cmd_person_update(args)
        elif args.group == "log":
            if args.action == "add":
                cmd_log_add(args)
            elif args.action == "list":
                cmd_log_list(args)
            elif args.action == "search":
                cmd_log_search(args)
        elif args.group == "report-type":
            if args.action == "list":
                cmd_report_type_list(args)
            elif args.action == "resolve":
                cmd_report_type_resolve(args)
            elif args.action == "show":
                cmd_report_type_show(args)
            elif args.action == "create":
                cmd_report_type_create(args)
        elif args.group == "report":
            if args.action == "save":
                cmd_report_save(args)
            elif args.action == "list":
                cmd_report_list(args)
        elif args.group == "pending":
            if args.action == "add":
                cmd_pending_add(args)
            elif args.action == "list":
                cmd_pending_list(args)
            elif args.action == "update":
                cmd_pending_update(args)
            elif args.action == "complete":
                cmd_pending_complete(args)
        elif args.group == "therapy":
            if args.action == "add":
                cmd_therapy_add(args)
            elif args.action == "stop":
                cmd_therapy_stop(args)
            elif args.action == "list":
                cmd_therapy_list(args)
        elif args.group == "state":
            if args.action == "show":
                cmd_state_show(args)
            elif args.action == "add-fact":
                cmd_state_add_fact(args)
            elif args.action == "remove-fact":
                cmd_state_remove_fact(args)
        elif args.group == "overview":
            cmd_overview(args)
        elif args.group == "audit":
            if args.action == "list":
                cmd_audit_list(args)
        else:
            die(f"Unknown command group '{args.group}'.")
    except KeyboardInterrupt:
        die("Operation interrupted by user.")


if __name__ == "__main__":
    main()

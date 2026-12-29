"""Deterministic stdlib-only bookkeeping helper for the Personal Finance LLM Wiki.

Completely database-agnostic: never opens SQLite directly (the RAG database is
owned exclusively by the `kb-finanza` MCP server). Operates purely on the
filesystem layout under `${BRAIN_PERSONALFINANCEKB_PATH}`:
- `init`: create Wiki folders, `index.md`, `log.md`, and `SCHEMA.md` (v2).
- `pending-raw`: diff `raw/<source>/` against `transcripts/<source>/`.
- `missing-episodes`: diff `transcripts/<source>/` against `episodes/<source>/`.
- `rebuild-index`: deterministically regenerate `index.md` from YAML frontmatter.
- `append-log`: append a timestamped audit entry to `log.md`.
- `lint`: check missing episode cards, frontmatter validity, broken links, and orphans.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Final, Literal, Sequence, TypedDict

WIKI_SUBDIRS: Final[tuple[str, ...]] = (
    "raw",
    "transcripts",
    "episodes",
    "sources",
    "concepts",
    "comparisons",
)

# Matches standard Markdown links `[label](target)` while ignoring external URLs/anchors.
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)(?:#[^)\s]*)?\)")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Header patterns matching kb-embeddings parsers for extracting (date, title) from .txt files.
_STAR_HEADER_RE = re.compile(
    r"^\*{2}\s*\[(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\]\s*(?P<title>.+?)\s*(?:\*{2})?$"
)
_BRACKET_LINE_RE = re.compile(
    r"^\[(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\]\s*(?P<title>.+)$"
)
_PREFIX_DATE_LINE_RE = re.compile(
    r"^(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\s*[-–—|:]\s*(?P<title>.+)$"
)
_KV_TITLE_RE = re.compile(r"^(?:title|titolo)\s*:\s*(?P<val>.+)$", re.IGNORECASE)
_KV_DATE_RE = re.compile(
    r"^(?:date|data)\s*:\s*(?P<val>\d{8}|\d{4}-\d{2}-\d{2})$", re.IGNORECASE
)
_FILENAME_DATE_RE = re.compile(
    r"^(?P<date>\d{8}|\d{4}-\d{2}-\d{2})[\s_-]+(?P<title>.+)$"
)


class CliArgs(argparse.Namespace):
    """Typed argparse namespace for wiki_ops CLI commands."""

    command: str
    root: str | None
    force: bool
    source: str | None
    limit: int
    order: Literal["asc", "desc"]
    action: str | None
    summary: str | None


class PendingRawItem(TypedDict):
    """Raw transcript under raw/<source>/ that does not yet have a cleaned mirror in transcripts/."""

    source: str
    raw_file_path: str
    transcript_file_path: str


class PendingRawReport(TypedDict):
    """Output payload for `pending-raw`."""

    raw_file_count: int
    cleaned_transcript_count: int
    pending_count: int
    returned_count: int
    files: list[PendingRawItem]


class MissingEpisodeItem(TypedDict):
    """Metadata for a cleaned transcript that does not yet have a Wiki episode card."""

    source: str
    episode_date: str
    title: str
    transcript_file_path: str
    expected_card_path: str


class MissingEpisodesReport(TypedDict):
    """Output payload for `missing-episodes`."""

    transcript_count: int
    existing_card_count: int
    missing_count: int
    returned_count: int
    episodes: list[MissingEpisodeItem]


class PageMetadata(TypedDict):
    """Parsed frontmatter metadata for a Wiki Markdown page."""

    rel_path: str
    page_type: str
    title: str
    source: str
    episode_date: str
    updated: str
    summary: str


class LintIssue(TypedDict):
    """Single structural lint finding."""

    kind: str
    path: str
    detail: str


class LintReport(TypedDict):
    """Structured JSON report produced by `lint`."""

    brain_root: str
    ok: bool
    transcript_count: int
    episode_card_count: int
    missing_episode_cards_count: int
    missing_episode_cards_sample: list[str]
    issue_count: int
    issues: list[LintIssue]


def resolve_brain_root(explicit_root: str | None) -> Path:
    """Resolve the Personal Finance BRAIN root from --root or env var."""
    raw = explicit_root or os.environ.get("BRAIN_PERSONALFINANCEKB_PATH")
    if not raw:
        raise RuntimeError(
            "Environment variable BRAIN_PERSONALFINANCEKB_PATH is not set "
            "(and --root was not provided)."
        )
    return Path(raw).expanduser().resolve()


def slugify(text: str, *, max_len: int = 64) -> str:
    """Convert an Italian episode title into a clean ASCII kebab-case slug."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_SLUG_RE.sub("-", ascii_text).strip("-")
    if not slug:
        return "episode"
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "episode"


def _normalize_date(raw_date: str) -> str:
    """Normalize YYYYMMDD or YYYY-MM-DD into strict ISO YYYY-MM-DD."""
    compact = raw_date.strip()
    if len(compact) == 8 and compact.isdigit():
        return f"{compact[0:4]}-{compact[4:6]}-{compact[6:8]}"
    return compact


def _extract_transcript_header(file_path: Path) -> tuple[str, str]:
    """Extract (episode_date, title) from a transcript header or filename."""
    try:
        # Read only the first 16 lines to stay fast even on huge transcripts.
        with file_path.open("r", encoding="utf-8") as fh:
            head_lines = [fh.readline().lstrip("\ufeff").strip() for _ in range(16)]
    except OSError:
        head_lines = []

    non_empty = [line for line in head_lines if line]
    if non_empty:
        first = non_empty[0]
        for pattern in (_STAR_HEADER_RE, _BRACKET_LINE_RE, _PREFIX_DATE_LINE_RE):
            match = pattern.match(first)
            if match is not None:
                ep_date = _normalize_date(match.group("date"))
                title = _MULTI_SPACE_RE.sub(" ", match.group("title")).strip()
                return ep_date, title

        # Key-value header fallback (Title/Titolo + Date/Data).
        kv_title: str | None = None
        kv_date: str | None = None
        for line in non_empty[:6]:
            t_match = _KV_TITLE_RE.match(line)
            if t_match is not None:
                kv_title = _MULTI_SPACE_RE.sub(" ", t_match.group("val")).strip()
            d_match = _KV_DATE_RE.match(line)
            if d_match is not None:
                kv_date = _normalize_date(d_match.group("val"))
        if kv_title and kv_date:
            return kv_date, kv_title

    # Filename fallback (e.g. 2026-11-26_episode-title.txt).
    fn_match = _FILENAME_DATE_RE.match(file_path.stem)
    if fn_match is not None:
        ep_date = _normalize_date(fn_match.group("date"))
        title = _MULTI_SPACE_RE.sub(
            " ", fn_match.group("title").replace("_", " ").replace("-", " ")
        ).strip()
        return ep_date, title

    return "0000-00-00", file_path.stem


def parse_frontmatter(md_text: str) -> dict[str, str]:
    """Parse flat key: value fields from a YAML frontmatter block (stdlib-only)."""
    lines = md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    result: dict[str, str] = {}
    for line in lines[1:]:
        stripped = line.strip()
        if stripped == "---":
            break
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, val = stripped.partition(":")
        clean_key = key.strip()
        clean_val = val.strip()
        if (
            len(clean_val) >= 2
            and clean_val[0] == clean_val[-1]
            and clean_val[0] in ("'", '"')
        ):
            clean_val = clean_val[1:-1]
        result[clean_key] = clean_val
    return result


def _expected_card_rel_path(source: str, episode_date: str, title: str) -> str:
    """Compute canonical relative path for an episode card."""
    return f"episodes/{source}/{episode_date}-{slugify(title)}.md"


def _scan_existing_episode_cards(brain_root: Path) -> tuple[set[str], set[str]]:
    """Return sets of covered transcript relative paths and card relative paths."""
    covered_transcripts: set[str] = set()
    covered_cards: set[str] = set()
    episodes_dir = brain_root / "episodes"
    if not episodes_dir.is_dir():
        return covered_transcripts, covered_cards

    for md_file in sorted(episodes_dir.rglob("*.md")):
        rel = md_file.relative_to(brain_root).as_posix()
        covered_cards.add(rel)
        try:
            fm = parse_frontmatter(md_file.read_text(encoding="utf-8"))
        except OSError:
            continue
        transcript_ref = fm.get("transcript_file", "").strip()
        if transcript_ref:
            covered_transcripts.add(transcript_ref)
    return covered_transcripts, covered_cards


def _default_schema_v2() -> str:
    """Return starter SCHEMA.md (v2) covering both RAG conventions and LLM Wiki."""
    return """---
schema_version: 2
domain: personalfinance
collection: kb-finanza
mcp_server: kb-embeddings
active_embedding_model: minishlab/potion-multilingual-128M
default_language: it
---

# Schema — Personal Finance Knowledge Base & LLM Wiki (`kb-finanza`)

Contratto condiviso del BRAIN di finanza personale (`${BRAIN_PERSONALFINANCEKB_PATH}`).
Il database SQLite RAG è gestito esclusivamente dal server MCP `kb-finanza` (configurato in `config.yaml`).

## 1. Layout directory
- `raw/<podcast-slug>/*.txt`: trascrizioni originali **100% immutabili** (incluse pubblicità/promo).
- `transcripts/<podcast-slug>/*.txt`: trascrizioni **pulite** (senza pubblicità/promo), speculari a `raw/`, indicizzate nel RAG via MCP `kb-finanza`.
- `index.md`: catalogo rigenerabile delle pagine Wiki.
- `log.md`: registro cronologico append-only delle operazioni.
- `episodes/<podcast-slug>/<YYYY-MM-DD>-<slug>.md`: schede episodio 1:1 immutabili.
- `sources/<podcast-slug>.md`: profilo autore/podcast e timeline dei cambi di posizione.
- `concepts/<tema>.md`: pagine tematiche multi-fonte (posizioni separate per fonte, cronologia datata append-only, accordi/disaccordi).
- `comparisons/<slug>.md`: confronti mirati tra strumenti o autori.

## 2. Tassonomia temi pilastro (`concepts/`)
`asset-allocation`, `fondo-emergenza`, `etf-azionari`, `etf-obbligazionari`, `btp`, `oro`, `previdenza-complementare`, `fisco`, `broker`, `inflazione-tassi`.

## 3. Regole di provenance e confine epistemico
1. Ogni affermazione nella Wiki cita esplicitamente `[Fonte | Titolo Episodio | YYYY-MM-DD]`.
2. Mai fondere due podcast in un riassunto unico nelle pagine `concepts/`.
3. Mai sovrascrivere in silenzio posizioni passate quando un autore cambia idea: appendere la nuova data.
4. Le risposte Q&A separano sempre **Sezione 1 (Dal corpus / Wiki)** da **Sezione 2 (Note aggiuntive del modello)**.
"""


def cmd_init(brain_root: Path, *, force: bool = False) -> dict[str, object]:
    """Initialize Wiki folders, SCHEMA.md, index.md, and log.md idempotently."""
    brain_root.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    for subdir in WIKI_SUBDIRS:
        target = brain_root / subdir
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
            created.append(f"{subdir}/")

    schema_path = brain_root / "SCHEMA.md"
    if force or not schema_path.exists():
        schema_path.write_text(_default_schema_v2(), encoding="utf-8")
        created.append("SCHEMA.md")

    index_path = brain_root / "index.md"
    if force or not index_path.exists():
        index_path.write_text(
            "# Personal Finance LLM Wiki — Indice\n\n"
            "_Nessuna pagina indicizzata. Esegui `rebuild-index` dopo aver creato le prime pagine._\n",
            encoding="utf-8",
        )
        created.append("index.md")

    log_path = brain_root / "log.md"
    if force or not log_path.exists():
        today = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        log_path.write_text(
            "# Personal Finance LLM Wiki — Log operazioni\n\n"
            f"- **{today}** [init] Inizializzata struttura LLM Wiki.\n",
            encoding="utf-8",
        )
        created.append("log.md")

    return {"brain_root": str(brain_root), "created": created}


def cmd_pending_raw(
    brain_root: Path,
    *,
    source: str | None = None,
    limit: int = 10,
) -> PendingRawReport:
    """List raw/<source>/*.txt files that do not yet have a cleaned mirror in transcripts/."""
    raw_root = brain_root / "raw"
    transcripts_root = brain_root / "transcripts"
    if not raw_root.is_dir():
        return PendingRawReport(
            raw_file_count=0,
            cleaned_transcript_count=0,
            pending_count=0,
            returned_count=0,
            files=[],
        )

    if source:
        source_dirs = [raw_root / source] if (raw_root / source).is_dir() else []
    else:
        source_dirs = sorted(p for p in raw_root.iterdir() if p.is_dir())

    total_raw = 0
    total_cleaned = 0
    pending: list[PendingRawItem] = []

    for src_dir in source_dirs:
        src_slug = src_dir.name
        for raw_file in sorted(src_dir.rglob("*.txt")):
            total_raw += 1
            rel_inside_src = raw_file.relative_to(src_dir)
            clean_target = transcripts_root / src_slug / rel_inside_src
            if clean_target.is_file():
                total_cleaned += 1
                continue
            pending.append(
                PendingRawItem(
                    source=src_slug,
                    raw_file_path=str(raw_file),
                    transcript_file_path=str(clean_target),
                )
            )

    clamped_limit = max(1, limit)
    returned = pending[:clamped_limit]
    return PendingRawReport(
        raw_file_count=total_raw,
        cleaned_transcript_count=total_cleaned,
        pending_count=len(pending),
        returned_count=len(returned),
        files=returned,
    )


def cmd_missing_episodes(
    brain_root: Path,
    *,
    source: str | None = None,
    limit: int = 10,
    order: Literal["asc", "desc"] = "desc",
) -> MissingEpisodesReport:
    """Compare transcripts/<source>/*.txt against episodes/<source>/*.md cards."""
    transcripts_root = brain_root / "transcripts"
    covered_transcripts, covered_cards = _scan_existing_episode_cards(brain_root)

    if not transcripts_root.is_dir():
        return MissingEpisodesReport(
            transcript_count=0,
            existing_card_count=len(covered_cards),
            missing_count=0,
            returned_count=0,
            episodes=[],
        )

    if source:
        source_dirs = (
            [transcripts_root / source]
            if (transcripts_root / source).is_dir()
            else []
        )
    else:
        source_dirs = sorted(p for p in transcripts_root.iterdir() if p.is_dir())

    total_transcripts = 0
    missing: list[MissingEpisodeItem] = []

    for src_dir in source_dirs:
        src_slug = src_dir.name
        for txt_file in sorted(src_dir.rglob("*.txt")):
            total_transcripts += 1
            rel_transcript = txt_file.relative_to(brain_root).as_posix()
            ep_date, ep_title = _extract_transcript_header(txt_file)
            expected_rel = _expected_card_rel_path(src_slug, ep_date, ep_title)

            if rel_transcript in covered_transcripts or expected_rel in covered_cards:
                continue

            missing.append(
                MissingEpisodeItem(
                    source=src_slug,
                    episode_date=ep_date,
                    title=ep_title,
                    transcript_file_path=str(txt_file),
                    expected_card_path=str(brain_root / expected_rel),
                )
            )

    missing.sort(
        key=lambda item: (item["episode_date"], item["source"], item["title"]),
        reverse=(order == "desc"),
    )
    clamped_limit = max(1, limit)
    returned = missing[:clamped_limit]
    return MissingEpisodesReport(
        transcript_count=total_transcripts,
        existing_card_count=len(covered_cards),
        missing_count=len(missing),
        returned_count=len(returned),
        episodes=returned,
    )


def _collect_wiki_pages(brain_root: Path) -> list[PageMetadata]:
    """Collect frontmatter metadata for all Markdown pages across Wiki sections."""
    pages: list[PageMetadata] = []
    for section in ("sources", "concepts", "comparisons", "episodes"):
        sec_dir = brain_root / section
        if not sec_dir.is_dir():
            continue
        for md_file in sorted(sec_dir.rglob("*.md")):
            rel = md_file.relative_to(brain_root).as_posix()
            try:
                fm = parse_frontmatter(md_file.read_text(encoding="utf-8"))
            except OSError:
                fm = {}
            pages.append(
                PageMetadata(
                    rel_path=rel,
                    page_type=fm.get("type", section.rstrip("s")),
                    title=fm.get("title", md_file.stem),
                    source=fm.get("source", ""),
                    episode_date=fm.get("episode_date", ""),
                    updated=fm.get("updated", ""),
                    summary=fm.get("summary", ""),
                )
            )
    return pages


def cmd_rebuild_index(brain_root: Path) -> dict[str, object]:
    """Deterministically regenerate index.md from all Wiki page frontmatters."""
    pages = _collect_wiki_pages(brain_root)
    sources = [p for p in pages if p["rel_path"].startswith("sources/")]
    concepts = [p for p in pages if p["rel_path"].startswith("concepts/")]
    comparisons = [p for p in pages if p["rel_path"].startswith("comparisons/")]
    episodes = [p for p in pages if p["rel_path"].startswith("episodes/")]
    episodes.sort(key=lambda p: (p["episode_date"], p["rel_path"]), reverse=True)

    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines: list[str] = [
        "# Personal Finance LLM Wiki — Indice",
        "",
        f"_Aggiornato automaticamente il {now_str}. Totale pagine: {len(pages)}._",
        "",
    ]

    def _render_section(heading: str, items: Sequence[PageMetadata]) -> None:
        lines.append(f"## {heading} ({len(items)})")
        if not items:
            lines.append("- _Nessuna pagina presente._")
            lines.append("")
            return
        for item in items:
            prefix = ""
            if item["source"] and item["episode_date"]:
                prefix = f"`{item['episode_date']}` [`{item['source']}`] "
            elif item["source"]:
                prefix = f"[`{item['source']}`] "
            summary_part = f" — {item['summary']}" if item["summary"] else ""
            lines.append(f"- {prefix}[{item['title']}]({item['rel_path']}){summary_part}")
        lines.append("")

    _render_section("Fonti / Podcast", sources)
    _render_section("Concetti Pilastro", concepts)
    _render_section("Confronti", comparisons)
    _render_section("Schede Episodio", episodes)

    index_path = brain_root / "index.md"
    index_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "index_path": str(index_path),
        "total_pages": len(pages),
        "sources": len(sources),
        "concepts": len(concepts),
        "comparisons": len(comparisons),
        "episodes": len(episodes),
    }


def cmd_append_log(brain_root: Path, *, action: str, summary: str) -> dict[str, str]:
    """Append a timestamped audit entry to log.md."""
    log_path = brain_root / "log.md"
    if not log_path.exists():
        log_path.write_text("# Personal Finance LLM Wiki — Log operazioni\n\n", encoding="utf-8")

    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"- **{timestamp}** [{action.strip()}] {summary.strip()}\n"
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    return {"log_path": str(log_path), "entry": entry.strip()}


def cmd_lint(brain_root: Path) -> LintReport:
    """Run deterministic structural health checks across the Wiki filesystem."""
    issues: list[LintIssue] = []

    for required_file in ("SCHEMA.md", "index.md", "log.md"):
        if not (brain_root / required_file).is_file():
            issues.append(
                LintIssue(
                    kind="missing_core_file",
                    path=required_file,
                    detail=f"Core Wiki file '{required_file}' is missing. Run `init`.",
                )
            )

    index_text = ""
    index_path = brain_root / "index.md"
    if index_path.is_file():
        index_text = index_path.read_text(encoding="utf-8")

    pages = _collect_wiki_pages(brain_root)
    for page in pages:
        abs_path = brain_root / page["rel_path"]
        try:
            content = abs_path.read_text(encoding="utf-8")
        except OSError as exc:
            issues.append(
                LintIssue(kind="read_error", path=page["rel_path"], detail=str(exc))
            )
            continue

        fm = parse_frontmatter(content)
        if not fm:
            issues.append(
                LintIssue(
                    kind="missing_frontmatter",
                    path=page["rel_path"],
                    detail="File is missing a YAML frontmatter block.",
                )
            )
        else:
            for req_key in ("type", "title"):
                if not fm.get(req_key):
                    issues.append(
                        LintIssue(
                            kind="incomplete_frontmatter",
                            path=page["rel_path"],
                            detail=f"Missing required frontmatter field '{req_key}'.",
                        )
                    )
            if page["rel_path"].startswith("episodes/"):
                for ep_key in ("source", "episode_date"):
                    if not fm.get(ep_key):
                        issues.append(
                            LintIssue(
                                kind="incomplete_frontmatter",
                                path=page["rel_path"],
                                detail=f"Episode card missing '{ep_key}' in frontmatter.",
                            )
                        )

        for match in _MD_LINK_RE.finditer(content):
            target = match.group(1)
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved_target = (abs_path.parent / target).resolve()
            if not resolved_target.exists():
                issues.append(
                    LintIssue(
                        kind="broken_link",
                        path=page["rel_path"],
                        detail=f"Broken relative link target: '{target}'",
                    )
                )

        if index_text and page["rel_path"] not in index_text:
            issues.append(
                LintIssue(
                    kind="orphan_page",
                    path=page["rel_path"],
                    detail="Page is not referenced in index.md. Run `rebuild-index`.",
                )
            )

    missing_report = cmd_missing_episodes(brain_root, limit=20)
    missing_sample = [
        f"[{ep['source']} | {ep['episode_date']}] {ep['title']}"
        for ep in missing_report["episodes"]
    ]

    return LintReport(
        brain_root=str(brain_root),
        ok=len(issues) == 0 and missing_report["missing_count"] == 0,
        transcript_count=missing_report["transcript_count"],
        episode_card_count=missing_report["existing_card_count"],
        missing_episode_cards_count=missing_report["missing_count"],
        missing_episode_cards_sample=missing_sample,
        issue_count=len(issues),
        issues=issues,
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="wiki_ops.py",
        description="Database-agnostic bookkeeping helper for the Personal Finance LLM Wiki.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Optional override for BRAIN_PERSONALFINANCEKB_PATH.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize Wiki folders, SCHEMA.md, index.md, and log.md.")
    p_init.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing SCHEMA.md, index.md, and log.md.",
    )

    p_raw = sub.add_parser(
        "pending-raw",
        help="List raw/<source>/*.txt files not yet cleaned into transcripts/<source>/.",
    )
    p_raw.add_argument("--source", default=None, help="Optional canonical podcast slug filter.")
    p_raw.add_argument("--limit", type=int, default=10, help="Maximum files to return (default 10).")

    p_miss = sub.add_parser(
        "missing-episodes",
        help="List cleaned transcripts in transcripts/<source>/ without a card in episodes/.",
    )
    p_miss.add_argument("--source", default=None, help="Optional canonical podcast slug filter.")
    p_miss.add_argument("--limit", type=int, default=10, help="Maximum episodes to return (default 10).")
    p_miss.add_argument(
        "--order",
        choices=("desc", "asc"),
        default="desc",
        help="Chronological order for returned missing episodes (default: desc).",
    )

    sub.add_parser("rebuild-index", help="Regenerate index.md deterministically from frontmatter.")

    p_log = sub.add_parser("append-log", help="Append a dated operation entry to log.md.")
    p_log.add_argument("--action", required=True, help="Short action tag (e.g. ingest, backfill, compile, lint).")
    p_log.add_argument("--summary", required=True, help="Human-readable summary of the operation.")

    sub.add_parser("lint", help="Run deterministic structural health checks on the Wiki.")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=CliArgs())

    try:
        brain_root = resolve_brain_root(args.root)
        if args.command == "init":
            payload: object = cmd_init(brain_root, force=args.force)
        elif args.command == "pending-raw":
            payload = cmd_pending_raw(
                brain_root,
                source=args.source,
                limit=args.limit,
            )
        elif args.command == "missing-episodes":
            payload = cmd_missing_episodes(
                brain_root,
                source=args.source,
                limit=args.limit,
                order=args.order,
            )
        elif args.command == "rebuild-index":
            payload = cmd_rebuild_index(brain_root)
        elif args.command == "append-log":
            if not args.action or not args.summary:
                parser.error("--action and --summary are required for append-log.")
            payload = cmd_append_log(brain_root, action=args.action, summary=args.summary)
        elif args.command == "lint":
            payload = cmd_lint(brain_root)
        else:
            parser.error(f"Unknown command: {args.command}")
            return

        print(json.dumps(payload, indent=2, ensure_ascii=False))
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

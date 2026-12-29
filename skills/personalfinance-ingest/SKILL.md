---
name: personalfinance-ingest
description: Use this skill when the user wants to ingest new personal finance podcast transcripts into both the SQLite RAG database (via kb-personalfinance MCP) and the LLM Wiki, initialize or backfill Wiki episode/source/concept/comparison pages from existing episodes, rebuild index.md, or lint the Personal Finance BRAIN.
author: Rainbowbreeze
license: MIT
version: 1.0.0
metadata:
  hermes:
    tags: [personalfinance, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_PERSONALFINANCEKB_PATH
    prompt: Where is your personal finance knowledge base stored (containing raw/ transcripts and the LLM Wiki)?
    help: Root directory for the personal finance BRAIN (immutable raw transcripts, cleaned transcripts, SCHEMA.md, and LLM Wiki folders)
    required_for: full functionality
---

# Personal Finance Ingestion & LLM Wiki Maintenance (`personalfinance-ingest`)

You manage ingestion and maintenance of the Personal Finance BRAIN under `${BRAIN_PERSONALFINANCEKB_PATH}/`, keeping **both layers** cleanly decoupled yet synchronized:
1. **Layer 1 — Deterministic RAG (`kb-personalfinance` MCP)**: updated via the **`kb-personalfinance`** MCP tool `ingest_documents` (idempotent via SHA-256, zero LLM tokens; the underlying SQLite file path is owned exclusively by the MCP server).
2. **Layer 2 — LLM Wiki (`episodes/`, `sources/`, `concepts/`, `comparisons/`, `index.md`, `log.md`)**: structured Markdown synthesis maintained with strict per-source separation, append-only dated timelines, and explicit `[Fonte | Titolo Episodio | YYYY-MM-DD]` provenance.

## When to Use
Invoke this skill whenever the user asks to:
- ingest one or more new podcast `.txt` transcripts into both RAG and Wiki;
- initialize the Personal Finance LLM Wiki (`SCHEMA.md`, `index.md`, `log.md`, folders);
- backfill episode cards (`episodes/`) for cleaned transcripts already present in `transcripts/`;
- compile or update `sources/<podcast-slug>.md`, `concepts/<tema>.md`, or `comparisons/<slug>.md`;
- rebuild `index.md` or run a structural + semantic `lint` on the Wiki.

## Non-Negotiable Domain Invariants
1. **RAG First, Always Decoupled**: When ingesting new `.txt` files, ALWAYS run `ingest_documents` on `kb-personalfinance` first. Even if the Wiki step is skipped or interrupted, the RAG index remains up-to-date.
2. **Immutable `raw/` & Cleaned `transcripts/`**: NEVER edit or overwrite files under `${BRAIN_PERSONALFINANCEKB_PATH}/raw/<source>/` (they are the permanent, unmodified originals with ads intact). Save ad-cleaned versions to the mirrored path `${BRAIN_PERSONALFINANCEKB_PATH}/transcripts/<source>/<filename>.txt` (preserving the `** [YYYYMMDD] ... **` header and 100% of genuine editorial text) and always point `ingest_documents` at `transcripts/`. Episode cards in `episodes/<source>/<YYYY-MM-DD>-<slug>.md` are 1:1 snapshots of a single episode.
3. **Never Fuse Different Sources**: In `concepts/<tema>.md`, every podcast/author MUST have its own dedicated subsection. Never blend two podcasts into a single combined summary.
4. **Append-Only Chronology**: When an author updates or reverses a stance in a newer episode, NEVER silently overwrite the older claim. Keep the dated timeline entry and append the new dated stance.
5. **100% Provenance**: Every claim, position, or stance change in `sources/`, `concepts/`, and `comparisons/` MUST cite `[Fonte | Titolo Episodio | YYYY-MM-DD]` (and link to the episode card when present).
6. **Page Thresholds & Mass-Update Guardrail**:
   - Create a `concepts/<topic>.md` page ONLY when a topic is central to at least 1 episode or discussed in 2+ episodes—never for passing mentions.
   - Only use canonical topic slugs from `SCHEMA.md` (add new topics to `SCHEMA.md` first before using them).
   - Keep synthesis pages scannable (~200 lines max); propose splitting longer pages into focused sub-pages with cross-links.
   - Ask the user for confirmation before modifying 10+ existing synthesis pages in a single operation.
7. **Language**: Write all Wiki content and user-facing replies in **Italian**. Wrap any URL in angle brackets (`<https://...>`).

## Session Orientation (Always Do First on an Existing Wiki)
Before creating, compiling, or linting synthesis pages (`sources/`, `concepts/`, `comparisons/`), ALWAYS orient yourself first:
1. Read `${BRAIN_PERSONALFINANCEKB_PATH}/SCHEMA.md` (conventions and canonical topic taxonomy).
2. Read `${BRAIN_PERSONALFINANCEKB_PATH}/index.md` (lean catalog of existing synthesis pages and per-source episode counts; read `episodes/INDEX.md` only when browsing individual episode cards).
3. Read the last 20–30 lines of `${BRAIN_PERSONALFINANCEKB_PATH}/log.md` to see recent activity and avoid duplicating work.

## Deterministic Helper Script
Use the bundled stdlib-only script `<path-to-skill>/scripts/wiki_ops.py` via `python3` for all mechanical bookkeeping (it reads `${BRAIN_PERSONALFINANCEKB_PATH}` automatically):
- `python3 <path-to-skill>/scripts/wiki_ops.py init`
- `python3 <path-to-skill>/scripts/wiki_ops.py pending-raw --limit 10 [--source <slug>]`
- `python3 <path-to-skill>/scripts/wiki_ops.py missing-episodes --limit 10 [--source <slug>] [--order desc|asc]`
- `python3 <path-to-skill>/scripts/wiki_ops.py rebuild-index`
- `python3 <path-to-skill>/scripts/wiki_ops.py append-log --action <action> --summary "<text>"`
- `python3 <path-to-skill>/scripts/wiki_ops.py lint`

Read `references/templates.md` (relative to this skill directory) before creating or editing any Wiki page so frontmatter YAML and section layouts match the exact schema.

---

## Workflows

### Mode 1 — Initialize the LLM Wiki (First Time)
1. Run:
   ```bash
   python3 <path-to-skill>/scripts/wiki_ops.py init
   ```
2. Report the created structure (`SCHEMA.md`, `index.md`, `log.md`, `raw/`, `transcripts/`, `episodes/`, `sources/`, `concepts/`, `comparisons/`) and run `pending-raw --limit 5` (and `missing-episodes --limit 5`) to show how many episodes are ready for backfill.

---

### Mode 2 — Ingest New Episode(s) (Full Pipeline: `raw/` → Clean `transcripts/` → RAG → Wiki)
Use this for 1–5 new podcast `.txt` files (the steady-state workflow):
1. **Preserve immutable original in `raw/`**: Ensure the original unmodified `.txt` file is saved under `${BRAIN_PERSONALFINANCEKB_PATH}/raw/<source>/<filename>.txt`. If the user pasted raw text or gave a temporary path, save it into `raw/<source>/` first without modifying it (ask for the canonical `<source>` slug if ambiguous; check `list_sources()` via MCP).
2. **Create cleaned mirror in `transcripts/<source>/<filename>.txt`**:
   - Read `${BRAIN_PERSONALFINANCEKB_PATH}/raw/<source>/<filename>.txt` and check for:
     - **Dynamic programmatic ads** (pre-roll, mid-roll, post-roll unrelated to the podcast—e.g. cars, corporate vouchers, "clicca sul banner", toll-free numbers);
     - **Explicit sponsor / promo reads** (e.g., *"sponsor di questo episodio"*, discount codes, *"cliccate sul link in descrizione per aprire un conto con N mesi gratis"*).
   - **Strict guardrail**: NEVER remove genuine editorial content (e.g., an actual comparison or review of brokers/ETFs/banks) and NEVER alter the header line (`** [YYYYMMDD] ... **`). When in doubt, keep the passage.
   - Write the cleaned text silently to `${BRAIN_PERSONALFINANCEKB_PATH}/transcripts/<source>/<filename>.txt` (do not include a breakdown or count of removed ads in the user summary or `log.md`).
3. **Update RAG via MCP (`kb-personalfinance`)**:
   - Call `ingest_documents(input_path="${BRAIN_PERSONALFINANCEKB_PATH}/transcripts/<source>/<filename>.txt", source="<source>", base_dir="${BRAIN_PERSONALFINANCEKB_PATH}")`.
   - If `ingest_documents` is not available in the active toolset, stop and inform the user that `kb-personalfinance` MCP needs to be updated/restarted (or fall back to RAG-only instructions in `personalfinance-kb/references/mcp-setup.md`).
   - Verify `errors == 0`.
4. **Create the episode card**:
   - Read `references/templates.md`.
   - Write `${BRAIN_PERSONALFINANCEKB_PATH}/episodes/<source>/<YYYY-MM-DD>-<slug>.md` with full YAML frontmatter (`type: episode`, `source`, `episode_date`, `title`, `transcript_file`, `topics`, `instruments`, `summary`) and structured takeaways—excluding any ads, sponsor reads, or generic subscribe/newsletter CTAs.
5. **Update synthesis pages (targeted)**:
   - Update `${BRAIN_PERSONALFINANCEKB_PATH}/sources/<source>.md` (create if missing) by appending any new recurring principles or dated stance changes.
   - For each pillar topic genuinely covered in the episode (see taxonomy in `references/templates.md`), update `${BRAIN_PERSONALFINANCEKB_PATH}/concepts/<tema>.md` under that source's dedicated section—appending the dated entry without overwriting earlier history.
6. **Finalize bookkeeping**:
   - Run `python3 <path-to-skill>/scripts/wiki_ops.py rebuild-index`
   - Run `python3 <path-to-skill>/scripts/wiki_ops.py append-log --action ingest --summary "Ingerito <source> <YYYY-MM-DD>: <title> (RAG + Wiki)"`
7. Reply concisely in Italian summarizing what was indexed via `kb-personalfinance` and which Wiki pages were created/updated.

---

### Mode 3 — Backfill Historical Episodes in Batches (from `raw/` or `transcripts/`)
Use this to process historical episodes in clean batches (default 5–10 episodes per batch):
1. **Check what is pending**:
   - If rebuilding from original `raw/` files (cleaning ads into `transcripts/` + ingesting via `kb-personalfinance` MCP + creating `episodes/` cards):
     ```bash
     python3 <path-to-skill>/scripts/wiki_ops.py pending-raw --limit 10 [--source <slug>]
     ```
   - If episodes are already cleaned in `transcripts/` (only Wiki `episodes/` cards are missing):
     ```bash
     python3 <path-to-skill>/scripts/wiki_ops.py missing-episodes --limit 10 [--source <slug>]
     ```
2. Read `references/templates.md`.
3. For each episode returned in the batch:
   - If coming from `pending-raw`: read `raw_file_path`, write the ad-cleaned mirror to `transcript_file_path` (same strict guardrail as Mode 2, never touching `raw/`), call `ingest_documents(input_path="<transcript_file_path>", source="<source>", base_dir="${BRAIN_PERSONALFINANCEKB_PATH}")`, and write the episode card in `episodes/<source>/`.
   - If coming from `missing-episodes`: read `transcript_file_path` and write the concise episode card at `expected_card_path`.
   - Do **not** rewrite `sources/` or `concepts/` on every single historical episode during bulk backfill—focus on completing accurate `transcripts/`, RAG entries, and `episodes/` cards first.
4. Once the batch is written:
   - Run `python3 <path-to-skill>/scripts/wiki_ops.py rebuild-index`
   - Run `python3 <path-to-skill>/scripts/wiki_ops.py append-log --action backfill --summary "Processati <N> episodi storici (<source>)"`
5. Report how many episodes were processed in this batch and how many remain pending.

---

### Mode 4 — Compile / Refresh `sources/`, `concepts/`, and `comparisons/`
Use this after backfilling episode cards (or when the user asks to synthesize a specific source, pillar concept, or comparison):
1. Read `references/templates.md` and `${BRAIN_PERSONALFINANCEKB_PATH}/index.md`.
2. Read the relevant episode cards in `episodes/` to identify every pertinent episode and its chronological order.
3. **Verify against original transcripts via `kb-personalfinance` MCP**: call `search_documents` (filtered by `source` / date windows when needed) and `get_document_context` on key passages to confirm exact figures, tax rules, nuances, and quotes directly from the original transcripts—never rely solely on a summary of a summary.
4. Write or update:
   - `sources/<source>.md`: author philosophy, recurring principles, chronological stance timeline.
   - `concepts/<tema>.md`: **separate subsection per `source`**, dated chronology, dedicated *Accordi e disaccordi tra podcast* section, and `[Fonte | Titolo Episodio | YYYY-MM-DD]` provenance on every claim.
   - `comparisons/<slug>.md`: structured side-by-side comparison across instruments or authors.
5. Run `rebuild-index` and `append-log --action compile --summary "..."`.

---

### Mode 5 — Periodic Wiki Lint
1. Run the deterministic structural check:
   ```bash
   python3 <path-to-skill>/scripts/wiki_ops.py lint
   ```
2. Review the JSON report (missing episode cards vs `transcripts/`, missing/incomplete frontmatter, unknown topics outside `SCHEMA.md` taxonomy, synthesis pages > 200 lines, broken relative links, orphan pages in `index.md`/`episodes/INDEX.md`, graph orphans with 0 inbound links, and `log.md` rotation > 500 entries).
3. Perform a **semantic lint** on `index.md`, `sources/`, and `concepts/`:
   - Identify duplicate/overlapping concept pages that should be merged.
   - Identify unflagged contradictions within the same author's timeline (same `source`, conflicting claims across different dates without an explicit timeline note).
4. Present a concise Italian report grouped into **Problemi strutturali** and **Osservazioni semantiche**, and ask before making destructive merges or deletions.

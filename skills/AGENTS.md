# Agent Skills Directory Rules

The following rules apply to all AI agents operating within the `skills/` directory and its subdirectories.

## 1. Target Runtime: Hermes Agent Context
All skills in this repository are built to be installed and executed inside **Hermes Agent** (typically via `hermes skills tap` / `hermes skills install` into `${HERMES_HOME}/skills/`, e.g., `~/.hermes/skills/`). When designing, creating, or updating any skill, you MUST take the specific Hermes Agent runtime context into account:
- **Progressive Disclosure & Skill Discovery:** Hermes indexes skills from `SKILL.md` frontmatter (`name`, `description`, `metadata.hermes`) and loads the full `SKILL.md` body and supporting files on demand. Keep `description` clear and trigger-oriented, keep `SKILL.md` focused, and move lengthy reference docs or templates into `references/` and `assets/`.
- **Runtime Environment & Paths:** Do not assume the skill runs from this Git repository or that non-standard CLI tools (such as `uv`) or third-party Python packages are installed inside Hermes Agent. Always resolve bundled `scripts/`, `references/`, and `assets/` dynamically relative to the installed skill directory, and read user data paths exclusively from declared environment variables (see Sections 5 and 6).
- **Hermes Channels, Inputs & Automation:** Account for how Hermes interacts with the user across CLI and messaging gateways (e.g., Discord, Slack, Telegram), including chat formatting constraints (such as angle-bracket URLs), voice notes arriving as local speech-to-text (STT) transcriptions in the text queue, and unattended cron runs (see Section 7).
- **Skills Hub Security Scanner:** Hermes scans skills during installation (`hermes skills install`) for exfiltration and unsafe execution patterns. Scripts and instructions must follow minimal-environment and safe-execution practices so skills install cleanly without security warnings (see Section 6).
- **Update Detection (`hermes skills update`):** Hermes compares the `version` field in `SKILL.md` to decide whether to update an installed skill. Always bump `version` according to Section 3 whenever modifying a skill.

## 2. Skill Validation Rule
When checking or validating a skill, ensure its YAML frontmatter and folder structure strictly adheres to the accepted cross-platform formats:
- **agentskills.io Standard**: You must lazy-load and validate the frontmatter and folder structure against the standard defined at `https://agentskills.io`.
- **Hermes Agent Format**: Ensure the frontmatter satisfies the specific format accepted by Hermes Agents, as defined in their official documentation at `https://hermes-agent.nousresearch.com/docs/user-guide/features/skills#skillmd-format`.

These controls must be done **only when explicitly requested by the user to "audit" or "validate" a skill**

## 3. Mandatory Frontmatter Metadata
In addition to the standard format requirements, every skill created or validated in this directory MUST contain the following fields in its `SKILL.md` YAML frontmatter. These are strictly enforced and should not be altered during creation:
- **`name`**: Name of the skill, a slug in kebab-case with the same name of the directory which contains the SKILL.md file.
- **`description`**: A brief description of the capability, and when to use it (a clear trigger condition (e.g. "Use this skill when the user asks to add, query, or remove a social event").
- **`author`**: Must be set to `Rainbowbreeze`.
- **`license`**: Must be set to `MIT`.
- **`version`**: The initial version of a skill must be explicitly set to `1.0.0`. Subsequent updates must follow semantic versioning:
  - **Patch Version (e.g., 1.1.0 -> 1.1.1)**: Increment the last number for minor textual updates or typo fixes in the skill instructions.
  - **Minor Version (e.g., 1.1.0 -> 1.2.0)**: Increment the middle number when there is a change in the logic, workflow, or behavior of the skill.
  - **Major Version (e.g., 1.2.0 -> 2.0.0)**: ONLY the user can decide to increment the major version (e.g., during a major refactor or complete logic overhaul). The agent must not increment the major version on its own.

## 4. New Skill Creation Process
When a user asks to create a new skill, you must follow this process:
1. **Query the User**: First, explicitly ask the user what the skill should do. 
2. **Propose the Metadata**: Based on their reply, propose a skill name (formatted as a valid skill slug, e.g., `my-new-skill`) and a carefully crafted `description`. The description must clearly state what the skill does and exactly when it should be triggered. Do not create the files until the user approves the proposed name and description.
3. **Propose the Implementation**: After the name and description are approved, propose a directory structure (e.g., `scripts/`, `assets/`) and a step-by-step implementation plan. Wait for a second round of approval before writing any files.

## 5. Environment Variables
When referencing or utilizing environment variables within scripts, markdown instructions, or configurations, every environmental variable MUST be enclosed in curly braces (graph parentheses), for example: `${BRAIN_ROOT}`.

Furthermore, every environmental variable present in the `SKILL.md` and any associated files in the skill's folder MUST be declared at the **top level** of the YAML frontmatter under `required_environment_variables` (not nested inside `metadata.hermes`), matching the Hermes frontmatter format.

Example of how to declare variables:
```yaml
metadata:
  hermes:
    tags: [health]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_HEALTHRECORDS_PATH
    prompt: Where can I store the medical health records of your family?
    help: Path to store the health records files
    required_for: full functionality
```

## 6. Scripting & Code Quality Rules
When writing or maintaining Python or shell scripts within the `scripts/` folder of any skill:
- **Standard Library First & Python Execution:** Prefer implementing skill Python scripts using **only the Python standard library** (zero third-party dependencies) whenever feasible.
  - **Stdlib-only skills:** If a skill's Python scripts use only the Python standard library, `SKILL.md` MUST invoke them directly with `python3` (e.g., `python3 <path-to-skill>/scripts/my_script.py ...`) instead of `uv` / `uv run`, because `uv` is not installed inside `hermes-agent`.
  - **Skills with third-party dependencies:** Only when external packages are strictly unavoidable, document and invoke them using `uv run --with <package>` (or the environment's dedicated virtual environment `python3` when `uv` is unavailable), and never assume third-party packages are globally installed.
- **Shell Script Execution (No `+x` Assumption):** Because `hermes skills install` and `hermes skills update` do not guarantee preservation of executable permissions (`+x`) on files under `${HERMES_HOME}/skills/`, `SKILL.md` instructions and wrapper shims MUST invoke bundled shell scripts explicitly via the interpreter (e.g., `bash <path-to-skill>/scripts/my_script.sh` or `exec bash "..."`) rather than executing them directly.
- **Absolute Path Resolution:** Scripts must never use hardcoded absolute paths or rely on relative `../` paths for data storage. They must always read the storage location dynamically from the Environment Variables defined in the `SKILL.md` frontmatter (e.g., `os.environ.get("BRAIN_ROOT_PATH")`).
- **Graceful Error Handling:** Scripts should never fail silently. If a script encounters an error (e.g., missing file, network timeout), it must print a clear, human-readable error message to `stderr` so the agent can read the error and explain the problem to the user.
- **Standardized CLI Arguments:** All Python scripts must use the standard library `argparse` with clear `--help` descriptions. Positional arguments should be avoided in favor of explicit flags (e.g., `--title`, `--url`) to prevent the LLM from passing arguments in the wrong order.
- **Strict Static Typing:** All Python code generated for skills (including unit tests) must use strict type annotations compatible with `mypy --strict` and `pyright` strict mode: include `from __future__ import annotations`, annotate every function/method parameter and return type (including `-> None`), parameterize generic types (e.g., `dict[str, str]`, `Sequence[str]`, `tempfile.TemporaryDirectory[str]`), prefer `TypedDict`, `Literal`, `Final`, and typed `argparse.Namespace` subclasses over broad dicts or untyped `Any`.
- **Minimal Environment & Security Scanner Hygiene:** Never copy, iterate over, or dump the full process environment (e.g., avoid `os.environ.copy()`, `dict(os.environ)`, `os.environ.items()`, `env`, or `printenv`), as this risks exposing unrelated secrets and triggers high-severity exfiltration warnings during Hermes Agent skill installation. Read only the specific environment variables declared in `SKILL.md` via `os.environ.get("VAR_NAME")`. In tests and subprocess calls, pass a minimal explicit dictionary containing only `os.defpath` and the required skill variables (e.g., `{"PATH": os.defpath, "BRAIN_PROJECTS_PATH": str(tmp_path)}`). Avoid risky execution patterns (`shell=True`, `os.system`, `eval`, `exec`).

## 7. Screen Formatting & Output Rules
When generating responses and interacting with the user on the screen:
- **Repository Documentation Language:** Repository-level documentation (`AGENTS.md` and `README.md`) must always be written in English, regardless of the instructions or language used inside the individual skill folders.
- **Anti-Spam Link Previews:** Whenever an agent outputs a URL to a chat platform (like Discord or Slack), it MUST wrap the URL in angle brackets (e.g., `<https://example.com>`). This suppresses massive, unwanted link previews that clutter the screen.
- **The "Silent Cron" Rule:** If a skill is designed to run automatically (like a daily digest or fetcher) and it finds no new data, the agent MUST output exactly `[SILENT]` and nothing else. This prevents the agent from sending empty "I found nothing today!" messages to the user every day.

## 8. Prompt & Instruction Writing
When drafting the `SKILL.md` file instructions:
- **Explicit Trigger Conditions:** Every `SKILL.md` must have a `## Trigger` or `## When to use` section clearly defining the exact phrasing or context in which the LLM should invoke the skill.
- **Step-by-Step Determinism:** Complex operations must be broken down into numbered lists (e.g., 1. Check Duplicates, 2. Fetch Data, 3. Write File). Agents perform much more reliably when instructions are numbered rather than written as paragraphs.
- **Strict Output Templates:** When a skill produces a structured report, status check, or summary, include an explicit Markdown output template and instruct the agent to omit conversational filler.
- **External Resource & Dependency Fallbacks:** When a skill relies on external URLs or other skills, define explicit fallback and error-handling steps (e.g., searching the main domain and notifying the user if a URL 404s/changes, or halting with a clear error if a required companion skill is missing).

## 9. Domain Consistency & Grouping
When creating or modifying skills in this repository, they must adhere to the repository-wide category/tag convention and, when belonging to a specific logical domain, to the shared variables and assets below:

### Standard Category & Tag
- Every skill in this repository MUST set `metadata.hermes.category` to **`rainbowskills`** and include **`rainbowskills`** in `metadata.hermes.tags`.

### Registered Logical Domains
Skills belonging to a shared domain should also include their domain identifier in `metadata.hermes.tags` and follow these domain rules:
- **`GAS`**: Skills managing the Gruppo Acquisto Solidale (e.g., `gas-process-updates`, `gas-send-daily-updates`).
- **`healthdossier`**: Skills sharing the multi-person family health dossier BRAIN using the `healthdossier-*` naming prefix (e.g., `healthdossier-ingest` dedicated strictly to ingestion and dossier maintenance, `healthdossier-status` for read-only patient status and queries, and future skills like `healthdossier-reminders` for proactive due-date checks).
- **`manga`**: Skills managing manga and webtoon chapter discovery, syncing, and storage inside the shared manga BRAIN library (e.g., `manga-survive-as-barbarian`).
- **`personalfinance`**: Skills managing the personal finance knowledge base, LLM Wiki, and podcast Q&A domain (e.g., `personalfinance-kb` for read-only Q&A, `personalfinance-ingest` for RAG + LLM Wiki ingestion, backfill, and lint).
- **`yellowfamily`**: Skills managing the Yellow Family domain (e.g., `yellowfamily-agenda-tomorrow`, `yellowfamily-inbox-triage`).

### Common Environment Variables
Skills within a specific group must tap into these registered environment variables:
- **`GAS`**:
  - `${BRAIN_ROOT_PATH}`: Root of the GAS BRAIN knowledge base.
  - `${AGENTMAIL_API_KEY}`: API key for the GAS mailbox (used by the AgentMail MCP server).
- **`healthdossier`**:
  - `${BRAIN_HEALTHRECORDS_PATH}`: Root of the multi-person family health dossier BRAIN (including shared schemas, family registry, report-type definitions, and per-person dossiers).
- **`manga`**:
  - `${BRAIN_MANGA_PATH}`: Root of the manga and webtoon BRAIN library (containing per-series folders, downloaded chapters, and state files).
- **`personalfinance`**:
  - `${BRAIN_PERSONALFINANCEKB_PATH}`: Root of the personal finance BRAIN (SQLite RAG database `finanza.db`, immutable podcast transcripts under `raw/<podcast-slug>/`, `SCHEMA.md`, and future LLM Wiki).
- **`yellowfamily`**:
  - `${YELLOWFAMILY_CALENDAR_ID}`: Calendar ID for Yellow Family events.

### Shared Folders & Domain Conventions
Skills must reference the shared folders and conventions for their group instead of creating redundant definitions:
- **`GAS`**:
  - **Shared BRAIN Folders (under `${BRAIN_ROOT_PATH}/`, contents in Italian)**:
    - `${BRAIN_ROOT_PATH}/bulletin/`: Daily public-facing bulletins.
  - **Domain Conventions**:
    - Skill instructions (`SKILL.md`) are written in **English**, while all generated files, saved BRAIN data, bulletins, outgoing emails, and user-facing communications **must remain in Italian**.
    - All date calculations for bulletins and order deadlines must use the **`Europe/Rome` (CET/CEST)** timezone.
- **`healthdossier`**:
  - **BRAIN-First Shared Schema Architecture (under `${BRAIN_HEALTHRECORDS_PATH}/`)**:
    - `${BRAIN_HEALTHRECORDS_PATH}/SCHEMA.md`: Self-describing schema contract (`schema_version: 1`) documenting directory layout, HTML section/table markers, column layouts, diary anchor IDs, and `ingest.jsonl` fields.
    - `${BRAIN_HEALTHRECORDS_PATH}/persone.md`: Canonical family registry and alias mapping (`<!-- table:people -->`).
    - `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/<type-slug>.md`: Canonical lazy-loaded report-type extraction schemas (seeded from starter templates on init and evolved organically inside the BRAIN so all `healthdossier-*` skills share the same definitions).
    - `${BRAIN_HEALTHRECORDS_PATH}/<person-slug>/`: Per-person dossier containing `stato_attuale.md`, `pendenze.md`, `diario/YYYY.md`, `referti/`, and `ingest.jsonl`.
  - **Multi-Skill Collaboration & Ownership Rules**:
    - **`healthdossier-ingest`** is the primary **ingestion and maintenance skill** responsible for bootstrapping `${BRAIN_HEALTHRECORDS_PATH}/`, registering people, ingesting notes/reports, updating pending follow-ups, and reconciling `stato_attuale.md`.
    - **Building additional `healthdossier-*` skills:** Companion skills in this domain (such as `healthdossier-status` for read-only patient status and queries) MUST use the `healthdossier-*` slug prefix, include `healthdossier` and `rainbowskills` in `metadata.hermes.tags`, declare `${BRAIN_HEALTHRECORDS_PATH}` in `required_environment_variables`, and read the BRAIN files directly according to `SCHEMA.md` instead of importing private scripts from another installed skill.
    - **Read-Only First & Write Invariants:** Companion skills should prefer read-only access to `${BRAIN_HEALTHRECORDS_PATH}/`. Any `healthdossier-*` skill that writes data MUST uphold the domain invariants: strict person disambiguation, strictly append-only `diario/YYYY.md` and `ingest.jsonl`, 100% source traceability for clinical facts/therapies/pendings, and explicit human confirmation before modifying `stato_attuale.md`.
    - **Language & Schema Governance:** Skill instructions (`SKILL.md`) and CLI flags are written in **English**, while all BRAIN contents and user-facing replies preserve the **language of the user's input or document** (defaulting to Italian). Whenever the shared BRAIN layout or markers change in a breaking way, increment `schema_version` in `SCHEMA.md` and align all dependent `healthdossier-*` skills.
- **`personalfinance`**:
  - **Shared BRAIN Layout (under `${BRAIN_PERSONALFINANCEKB_PATH}/`)**:
    - `${BRAIN_PERSONALFINANCEKB_PATH}/SCHEMA.md`: Self-describing contract for the collection (active embedding model, chunking settings, transcript formats, and LLM Wiki taxonomy/conventions).
    - `${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db`: SQLite RAG database managed by the domain-agnostic MCP server (`mcp-servers/kb-embeddings`, exposed in Hermes as `kb-personalfinance`).
    - `${BRAIN_PERSONALFINANCEKB_PATH}/raw/<podcast-slug>/`: Immutable original `.txt` episode transcripts (unmodified, including ads/promos).
    - `${BRAIN_PERSONALFINANCEKB_PATH}/transcripts/<podcast-slug>/`: Ad-cleaned `.txt` transcripts mirroring `raw/<podcast-slug>/`, indexed into `finanza.db`.
    - `${BRAIN_PERSONALFINANCEKB_PATH}/index.md`, `log.md`, `episodes/`, `sources/`, `concepts/`, `comparisons/`: Phase 2 LLM Wiki synthesis layer (maintained by `personalfinance-ingest` and read by `personalfinance-kb`).
  - **Embedding & Runtime Conventions**:
    - Default embedding model for this collection: **`minishlab/potion-multilingual-128M`** (tracked at runtime in `meta.active_embedding_model` inside `finanza.db` and documented in `${BRAIN_PERSONALFINANCEKB_PATH}/SCHEMA.md`).
    - Local ONNX model cache MUST reuse Hermes's cache directory (`${HERMES_HOME}/cache/fastembed`), without creating an external cache directory.
    - The generic MCP server code lives outside `skills/` in sibling directory `mcp-servers/kb-embeddings` and is installed on the Hermes host under `${HERMES_HOME}/mcp-servers/kb-embeddings`.
  - **Language & Epistemic Boundary**:
    - Skill instructions (`SKILL.md`) and CLI flags are written in **English**, while user-facing answers default to **Italian** (matching the podcast corpus).
    - Answers MUST strictly maintain a **two-level epistemic boundary**: Section 1 exclusively from the podcast corpus with `[Fonte | Titolo Episodio | YYYY-MM-DD]` citations; Section 2 clearly labeled as general model knowledge (only when useful or requested).

## 10. How to Add New Rules in the Future
To add new rules that apply globally to all skills in this folder, simply edit this `AGENTS.md` file and append the new rule in the most appropriate section.

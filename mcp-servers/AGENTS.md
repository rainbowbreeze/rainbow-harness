# MCP Servers Directory Rules

The following rules apply to all AI agents operating within the `mcp-servers/` directory and its subdirectories.

## 1. Target Runtime: Hermes Agent Context
All MCP servers in this directory are designed to run locally alongside **Hermes Agent** (installed under `${HERMES_HOME}/mcp-servers/<server-name>/` and registered under `mcp_servers:` in `${HERMES_HOME}/config.yaml`). When designing, creating, or updating any MCP server, you MUST take the Hermes Agent runtime context into account:
- **Core Isolation:** Never modify Hermes Agent core files or install third-party packages into `/opt/hermes/.venv`. Each MCP server MUST run inside its own isolated virtual environment (`${HERMES_HOME}/mcp-servers/<server-name>/.venv`) managed via `uv`.
- **Direct Executable Invocation:** In `config.yaml`, always point `command:` directly to the installed entrypoint inside the server's `.venv` (e.g., `${HERMES_HOME}/mcp-servers/<server-name>/.venv/bin/<server-name>`), rather than invoking `uv run` on every startup. This guarantees fast startup, offline reliability, and zero stray output.
- **Stdio Protocol Hygiene:** MCP servers communicating over `stdio` MUST reserve `stdout` strictly for JSON-RPC frames. All startup banners, progress logs, warnings, and errors MUST be written exclusively to `stderr`.
- **Domain-Agnostic Engines, Isolated Instances:** Keep reusable MCP server code completely agnostic to any single domain. Isolate data per project/domain by registering separate MCP server instances in `config.yaml` pointing to separate databases or storage roots (e.g., `kb-personalfinance` -> `finanza.db`, `kb-other` -> `other.db`).
- **Companion Skill Integration:** MCP servers live here (outside `skills/`) so they can be shared across multiple skills without violating skill isolation or triggering skill-installer security issues. Companion skills in `skills/` should detect missing MCP tools and guide the user step-by-step through local installation.

## 2. Package Structure & Mandatory Metadata
Every MCP server under `mcp-servers/<server-slug>/` MUST follow a clean, standard Python package layout:
- **Directory name**: kebab-case slug matching the package/CLI name (e.g., `kb-embeddings`).
- **Standard files**:
  - `pyproject.toml` (with `hatchling` or standard PEP 621 build metadata, `author = "Rainbowbreeze"`, `license = "MIT"`, `[project.scripts]` CLI entrypoint, and `pytest`/`mypy` dev dependencies).
  - `README.md` (written in **English**, documenting architecture, installation, CLI commands, and exposed MCP tools).
  - `install.sh` (executable, idempotent installer from the local Git clone into `${HERMES_HOME}/mcp-servers/<server-slug>/.venv` using `uv`).
  - `src/<python_package>/` (cleanly modularized source code).
  - `tests/` (offline-runnable `pytest` suite).
- **Versioning**: Follow semantic versioning (`0.1.0` during initial development or `1.0.0` at first stable release):
  - **Patch (`x.y.Z`)**: Bug fixes, documentation updates, or minor internal refinements.
  - **Minor (`x.Y.0`)**: New backward-compatible tools, CLI options, or capabilities.
  - **Major (`X.0.0`)**: ONLY the user may decide to increment the major version (e.g., breaking tool schemas or database layout changes).

## 3. New MCP Server Creation Process (Measure Twice, Cut Once)
When a user asks to create a new MCP server, follow this process before writing code:
1. **Inspect Real Inputs & Clarify Scope**: Ask what the server must do and inspect real data samples (e.g., file headers, schemas, API payloads) before designing parsers or storage.
2. **Propose Architecture & Contracts**: Propose the server slug, storage schema, exact MCP tool signatures (names, parameters, structured JSON outputs), and runtime dependencies. Wait for user approval.
3. **Propose Directory Layout & Phased Plan**: Propose the module layout and incremental verification plan. Wait for approval before creating files, and complete/verify each phase before starting the next.

## 4. Installation, Environment Variables & Cache Conventions
- **Environment Variable Syntax**: Every environment variable referenced in scripts, docs, or templates MUST be enclosed in curly braces, e.g., `${HERMES_HOME}`, `${BRAIN_PERSONALFINANCEKB_PATH}`.
- **Idempotent Local-Clone Installer (`install.sh`)**:
  - Must check that `uv` is available on `PATH`.
  - Must create or upgrade `${HERMES_HOME}/mcp-servers/<server-slug>/.venv` from the local clone directory.
  - Must print a ready-to-paste `mcp_servers:` YAML snippet for `${HERMES_HOME}/config.yaml` without silently modifying `config.yaml`.
- **Shared Hermes Cache**: Any downloaded models, indexes, or caches MUST live inside Hermes's cache directory (`${HERMES_HOME}/cache/<subdir>`, e.g., `${HERMES_HOME}/cache/fastembed`), never in a separate ad-hoc cache directory outside `${HERMES_HOME}`.
- **Separation of Code and Data**: Never store user data, SQLite databases, or raw files inside the MCP server installation directory. Read data locations via explicit CLI flags (`--db`, `--input`, etc.) or declared environment variables, and store portable relative paths inside databases whenever possible.

## 5. Coding, Typing & Security Hygiene
All Python code in `mcp-servers/` MUST adhere to these standards:
- **Strict Static Typing**: Compatible with `mypy --strict` and `pyright` strict mode. Include `from __future__ import annotations`, annotate all function/method parameters and return types (including `-> None`), parameterize generics, and prefer `TypedDict`, `Literal`, `Final`, `dataclass(frozen=True)`, and typed `argparse.Namespace` subclasses over untyped dicts or `Any`.
- **Abundant Comments & Graceful Error Handling**: Document non-obvious invariants and edge cases with clear comments. Never fail silently: CLI errors must print clear human-readable diagnostics to `stderr` with non-zero exit codes, and MCP tools should degrade gracefully with structured `warnings` fields where appropriate (e.g., lexical FTS5 fallback when embeddings are missing).
- **Standardized CLI Arguments**: Use `argparse` with explicit named flags (`--db`, `--input`, `--source`, `--model`) and clear `--help` descriptions rather than fragile positional arguments.
- **Minimal Environment & Safe Execution**: Never copy, iterate over, or dump the full process environment (`os.environ.copy()`, `dict(os.environ)`, `env`, `printenv`). Read only the specific variables needed via `os.environ.get("VAR_NAME")`. Avoid `shell=True`, `os.system`, `eval`, and `exec`.

## 6. Testing & Verification Standards
- **Offline Deterministic Test Suite**: Every MCP server MUST ship a `pytest` suite under `tests/` that runs cleanly offline without downloading external model weights or hitting live networks (use deterministic fakes/mocks for embedders or external services).
- **Required Coverage Areas**:
  - Real-sample input parsing and invalid-input rejection.
  - Idempotency (re-running ingestion on unchanged inputs performs zero writes; modifying a single input updates only that record cleanly).
  - Strict filter enforcement (SQL/metadata filters must never leak out-of-range records).
  - Graceful fallback paths (e.g., missing vectors or degraded backends) and cache invalidation.
- **Repository Documentation Language**: All repository-level documentation (`AGENTS.md`, `README.md`) MUST be written in **English**.

## 7. Registered MCP Servers
Keep this registry updated whenever a new MCP server is added to `mcp-servers/`:
- **`kb-embeddings`** (`mcp-servers/kb-embeddings/`):
  - **Purpose**: Domain-agnostic local hybrid RAG engine (SQLite FTS5 BM25 + NumPy L2-normalized float32 cosine similarity with Reciprocal Rank Fusion) exposed as a stdio MCP server (`search_documents`, `get_document_context`, `list_sources`, `list_episodes`, `ingest_documents`).
  - **Cache**: Reuses `${HERMES_HOME}/cache/fastembed` (overridable via `FASTEMBED_CACHE_PATH`).
  - **Active Instances & Companion Skills**:
    - `kb-personalfinance`: Bound to `${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db` (`minishlab/potion-multilingual-128M`), consumed by `skills/personalfinance-kb/` (read-only Q&A) and `skills/personalfinance-ingest/` (RAG + LLM Wiki ingestion).

## 8. How to Add New Rules in the Future
To add new rules that apply globally to all MCP servers in this folder, simply edit this `AGENTS.md` file and append the new rule in the most appropriate section.

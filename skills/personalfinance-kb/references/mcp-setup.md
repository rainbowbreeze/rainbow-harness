# Local MCP Server Setup Guide (`kb-personalfinance`, from Local Clone)

Use this guide when the `kb-personalfinance` MCP tools (`search_documents`, `get_document_context`, `list_sources`, `list_episodes`) are **not available** in the current session.

**Interaction rule**: Do NOT dump all steps at once if the user has to run them manually. Propose proceeding **one step at a time**, waiting for confirmation before moving to the next step (unless the user explicitly asks for the full guide upfront). Communicate with the user in Italian.

---

## Step 1 — Verify Prerequisites and Local Clone Path
Ask the user for the path to their local clone of `rainbow-harness` (e.g., `/path/to/rainbow-harness`) and verify that `uv` is available:

```bash
which uv
ls -la <CLONE_PATH>/mcp-servers/kb-embeddings
```

Expected: `uv` is available on `PATH` and `mcp-servers/kb-embeddings` contains `install.sh` and `pyproject.toml`.

---

## Step 2 — Install `kb-embeddings` into `${HERMES_HOME}/mcp-servers/kb-embeddings`
Have the user run the idempotent installer script from the local clone (reuses Hermes's shared cache at `${HERMES_HOME}/cache/fastembed` without creating external cache directories):

```bash
chmod +x <CLONE_PATH>/mcp-servers/kb-embeddings/install.sh
<CLONE_PATH>/mcp-servers/kb-embeddings/install.sh
```

This creates (or upgrades) the virtual environment in `${HERMES_HOME}/mcp-servers/kb-embeddings/.venv` and prints a ready-to-paste `config.yaml` snippet.

---

## Step 3 — Prepare `${BRAIN_PERSONALFINANCEKB_PATH}` and `SCHEMA.md`
Verify that the BRAIN root directory exists with transcripts organized by podcast slug:

```text
${BRAIN_PERSONALFINANCEKB_PATH}/
├── SCHEMA.md
├── raw/
│   ├── the-bull/                 # immutable original .txt transcripts (with ads)
│   └── <other-podcast>/
└── transcripts/
    ├── the-bull/                 # ad-cleaned .txt transcripts -> indexed into RAG
    └── <other-podcast>/
```

Create (if not already present) `${BRAIN_PERSONALFINANCEKB_PATH}/SCHEMA.md` documenting the selected embedding model (`minishlab/potion-multilingual-128M`), chunking settings, and indexed sources.

---

## Step 4 — Register `kb-personalfinance` in `${HERMES_HOME}/config.yaml`
Add the `kb-personalfinance` block under `mcp_servers:` in `${HERMES_HOME}/config.yaml`, using **fully expanded absolute paths** (do not leave unexpanded `${...}` variables in `command` or `args`):

```yaml
mcp_servers:
  kb-personalfinance:
    command: /absolute/path/to/hermes/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings
    args:
      - serve
      - --db
      - ${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db
      - --server-name
      - kb-personalfinance
    env:
      FASTEMBED_CACHE_PATH: /absolute/path/to/hermes/cache/fastembed
```

*(Any SQLite filename/path can be chosen for `--db`; it is owned exclusively by the MCP server.)*

---

## Step 5 — Run Initial Ingestion (Optional CLI Bulk Load)
For large initial backfills, the user can either use `personalfinance-ingest` (which cleans ads into `transcripts/` and calls `ingest_documents` via MCP) or run the CLI directly on cleaned transcripts:

```bash
FASTEMBED_CACHE_PATH="${HERMES_HOME}/cache/fastembed" \
"${HERMES_HOME}/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings" ingest \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --input "${BRAIN_PERSONALFINANCEKB_PATH}/transcripts/the-bull" \
  --base-dir "${BRAIN_PERSONALFINANCEKB_PATH}" \
  --source the-bull \
  --model minishlab/potion-multilingual-128M
```

Verify database coverage with:

```bash
"${HERMES_HOME}/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings" stats \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db"
```

---

## Step 6 — Restart Hermes Agent and Verify
1. Restart Hermes Agent (CLI / Discord / Telegram gateway) so it loads the new `kb-personalfinance` MCP server.
2. Ask a test question (e.g., *"Quali podcast sono presenti nella knowledge base di finanza personale?"*) so the agent invokes `list_sources()` and confirms the integration works end-to-end.

# kb-embeddings

Domain-agnostic local hybrid RAG engine (**SQLite FTS5 + NumPy L2-normalized float32 embeddings**) exposed as a stdio **MCP server** for Hermes Agent.

Each collection runs as its own isolated MCP server instance pointing to a dedicated SQLite `.db` file (e.g., `kb-personalfinance` -> `${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db`).

## Architecture Highlights
- **No external DB server**: SQLite stdlib (FTS5 `unicode61 remove_diacritics 2`) + NumPy in-memory cosine similarity (cached with `PRAGMA data_version` invalidation).
- **Multi-model embeddings table**: `chunk_embeddings(chunk_id, model_name, dimensions, vector)` supports blue/green model switches (`reindex-embeddings` -> `prune-embeddings`) without touching texts or FTS5.
- **Graceful FTS5 fallback**: if vectors for the active model are missing, search automatically degrades to lexical FTS5 and returns a `warnings` field.
- **Contextual Header**: `Fonte: <source> | Data: <episode_date> | Episodio: <title>` is prepended only during embedding computation.
- **Shared Hermes Cache**: ONNX models downloaded by `fastembed` are cached under `${HERMES_HOME}/cache/fastembed` (or `FASTEMBED_CACHE_PATH` if explicitly set).

## Installation on the Hermes Host (Local Clone)

```bash
chmod +x mcp-servers/kb-embeddings/install.sh
./mcp-servers/kb-embeddings/install.sh
```

This creates/updates `${HERMES_HOME}/mcp-servers/kb-embeddings/.venv` using `uv` and prints the exact `mcp_servers` block for `${HERMES_HOME}/config.yaml`.

## CLI Commands

```bash
KB_BIN="${HERMES_HOME:-$HOME/.hermes}/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings"

# 1. Ingest a podcast folder (idempotent via SHA-256)
"${KB_BIN}" ingest \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --input "${BRAIN_PERSONALFINANCEKB_PATH}/raw/the-bull" \
  --base-dir "${BRAIN_PERSONALFINANCEKB_PATH}" \
  --source the-bull \
  --model minishlab/potion-multilingual-128M

# 2. Check database statistics and vector coverage
"${KB_BIN}" stats --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db"

# 3. Switch / compute embeddings for another model without re-ingesting texts
"${KB_BIN}" reindex-embeddings \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --model minishlab/potion-multilingual-128M \
  --set-active

# 4. Remove old unused model vectors
"${KB_BIN}" prune-embeddings \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --keep-model minishlab/potion-multilingual-128M \
  --vacuum

# 5. Run the stdio MCP server (normally launched by Hermes Agent;
#    auto-unloads ONNX model from RAM after 180s idle by default)
"${KB_BIN}" serve \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --server-name kb-personalfinance \
  --idle-unload-seconds 180
```

## Exposed MCP Tools
1. `search_documents(query, source?, date_from?, date_to?, sort_by="relevance", limit=8)`
2. `get_document_context(episode_id, chunk_index, window=1)`
3. `list_sources()`
4. `list_episodes(source?, date_from?, date_to?, limit=20, offset=0)`
5. `ingest_documents(input_path, source, base_dir?, model?)` *(disabled when launched with `--read-only`)*

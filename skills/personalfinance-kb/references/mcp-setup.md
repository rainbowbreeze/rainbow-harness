# Guida installazione server MCP `kb-finanza` (da clone locale)

Usa questa guida quando i tool del server MCP `kb-finanza` (`search_documents`, `get_document_context`, `list_sources`, `list_episodes`) **non sono disponibili** nella sessione corrente.

**Regola di interazione**: NON incollare tutti i passi in un muro di testo se l'utente deve eseguirli manualmente. Proponi di procedere **un passo alla volta**, attendendo conferma prima di passare al successivo (salvo che l'utente chieda esplicitamente l'intera guida in una volta).

---

## Passo 1 — Verifica prerequisiti e percorso del clone locale
Chiedi all'utente il percorso del suo clone locale di `rainbow-harness` (es. `/percorso/a/rainbow-harness`) e verifica che `uv` sia disponibile:

```bash
which uv
ls -la <CLONE_PATH>/mcp-servers/kb-embeddings
```

Atteso: `uv` presente sul PATH e cartella `mcp-servers/kb-embeddings` visibile con `install.sh` e `pyproject.toml`.

---

## Passo 2 — Installa `kb-embeddings` dentro `${HERMES_HOME}/mcp-servers/kb-embeddings`
Fai eseguire lo script idempotente di installazione dal clone locale (usa la cache condivisa di Hermes in `${HERMES_HOME}/cache/fastembed` senza creare cartelle di cache esterne):

```bash
chmod +x <CLONE_PATH>/mcp-servers/kb-embeddings/install.sh
<CLONE_PATH>/mcp-servers/kb-embeddings/install.sh
```

Lo script crea (o aggiorna) il venv in `${HERMES_HOME}/mcp-servers/kb-embeddings/.venv` e stampa il blocco pronto per `config.yaml`.

---

## Passo 3 — Prepara la directory BRAIN `${BRAIN_PERSONALFINANCEKB_PATH}` e `SCHEMA.md`
Assicurati che esista la cartella radice della collection con le trascrizioni `.txt` organizzate per podcast:

```text
${BRAIN_PERSONALFINANCEKB_PATH}/
├── SCHEMA.md
├── finanza.db                    # creato dal primo ingest
├── raw/
│   ├── the-bull/                 # file .txt originali immutabili (con pubblicità)
│   └── <altro-podcast>/
└── transcripts/
    ├── the-bull/                 # file .txt puliti (senza pubblicità) -> indicizzati nel RAG
    └── <altro-podcast>/
```

Crea (se non esiste già) `${BRAIN_PERSONALFINANCEKB_PATH}/SCHEMA.md` documentando il modello di embedding scelto (`minishlab/potion-multilingual-128M`), la dimensione chunk e le fonti indicizzate.

---

## Passo 4 — Esegui il primo `ingest` delle trascrizioni
Lancia l'indicizzazione (idempotente via SHA-256) per ciascun podcast presente sotto `${BRAIN_PERSONALFINANCEKB_PATH}/raw/`. Al primo avvio `fastembed` scaricherà il modello `minishlab/potion-multilingual-128M` dentro `${HERMES_HOME}/cache/fastembed`.

```bash
"${HERMES_HOME}/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings" ingest \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db" \
  --input "${BRAIN_PERSONALFINANCEKB_PATH}/raw/the-bull" \
  --base-dir "${BRAIN_PERSONALFINANCEKB_PATH}" \
  --source the-bull \
  --model minishlab/potion-multilingual-128M
```

Verifica poi lo stato del database:

```bash
"${HERMES_HOME}/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings" stats \
  --db "${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db"
```

---

## Passo 5 — Registra `kb-finanza` in `${HERMES_HOME}/config.yaml`
Aggiungi il blocco `kb-finanza` sotto `mcp_servers:` in `${HERMES_HOME}/config.yaml`, usando **percorsi espansi assoluti** (es. `/home/utente/.hermes/...` al posto delle variabili se la tua configurazione YAML non espande env var):

```yaml
mcp_servers:
  kb-finanza:
    command: /percorso/assoluto/hermes/mcp-servers/kb-embeddings/.venv/bin/kb-embeddings
    args:
      - serve
      - --db
      - /percorso/assoluto/brain/personalfinance/finanza.db
      - --server-name
      - kb-finanza
    env:
      FASTEMBED_CACHE_PATH: /percorso/assoluto/hermes/cache/fastembed
```

---

## Passo 6 — Riavvia Hermes Agent e verifica
1. Riavvia Hermes Agent (CLI / gateway Discord / Telegram) in modo che carichi il nuovo server MCP `kb-finanza`.
2. Fai una domanda di prova (es. *"Quali podcast sono presenti nella knowledge base di finanza personale?"*) così l'agente può chiamare `list_sources()` e confermare che l'integrazione funziona.

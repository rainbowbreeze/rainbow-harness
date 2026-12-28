---
name: healthdossier-status
description: "Query and synthesis of a family member's health dossier: current clinical state, active and discontinued medications, open pending follow-ups, and report summaries. Use it to verify a patient's medical status, before medical visits, when monitoring chronic therapies, or to check unresolved health issues."
version: 1.0.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [healthdossier, health, medical, query, status, read-only, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_HEALTHRECORDS_PATH
    prompt: Where can I store the medical health records of your family?
    help: Path to store the health records files
    required_for: full functionality
---

# Health Dossier Status & Query (Read-Only)

Dedicated **read-only consultation and synthesis skill** for the **`healthdossier`** domain. It reads `${BRAIN_HEALTHRECORDS_PATH}/` directly according to `SCHEMA.md` via a zero-dependency Python CLI (`scripts/healthdossier_status.py`) without modifying any file and without depending on `healthdossier-ingest`.

> [!NOTE]
> **Strict Read-Only Scope:** This skill NEVER creates, edits, or deletes files in `${BRAIN_HEALTHRECORDS_PATH}/`. If the user wants to add a new note, upload a report, update therapies, or record a pending follow-up, hand off or advise using `healthdossier-ingest`.

## When to Use
Invoke this skill whenever the user asks to **check, review, search, or summarize** health information:
- Check a person's complete medical situation (*"Com'è la situazione di mamma?"*, *"Dammi lo stato clinico di Mario"*).
- Prepare a concise **pre-visit brief** before seeing a doctor (*"Preparami un riepilogo per la visita cardiologica di domani"*).
- Review active or discontinued medications and treatments (*"Che medicine sta prendendo papà?"*).
- Check open or overdue pending visits/exams (*"Quali visite ha in sospeso Giulia?"*, *"Cosa c'è in scadenza in famiglia?"*).
- Search historical episodes in the clinical diary across years (*"Quando ha avuto la febbre Luca?"*).
- Inspect past medical report summaries (*"Mostrami gli ultimi esami del sangue di Anna"*).

---

## Core Rules & Invariants

1. **Strict Read-Only Execution:**
   - Dynamically resolve `<path-to-skill>/scripts/healthdossier_status.py` relative to this skill directory and invoke it with `python3 <path-to-skill>/scripts/healthdossier_status.py <command> ...`.
   - Never write to `${BRAIN_HEALTHRECORDS_PATH}/`. If the directory or `persone.md` does not exist yet, report clearly that no health dossier has been initialized yet (suggesting `healthdossier-ingest`).
2. **Environment Check:**
   - Verify `${BRAIN_HEALTHRECORDS_PATH}` is set and non-empty. If missing, halt and ask the user to configure `${BRAIN_HEALTHRECORDS_PATH}`.
3. **Preserve User Language:**
   - Although this `SKILL.md` and CLI flags are in English, respond in the **language of the user's request** (e.g., Italian when asked in Italian) and preserve original clinical terminology and exact measured values verbatim — never invent, extrapolate, or alter clinical numbers.
4. **Strict Person Disambiguation:**
   - Always resolve the requested person via `resolve --query "<name-or-alias>"` before querying.
   - If `status` is `ambiguous` or `not_found`, list the matching/registered profiles and ask the user to clarify rather than guessing.
5. **Schema Compatibility & Error Reporting:**
   - If the CLI reports a `schema.warning` (e.g., `schema_version` mismatch), mention the warning briefly to the user.
   - If the CLI exits non-zero, read `stderr` and report the exact error clearly.
6. **Chat Link Hygiene:**
   - Wrap any external URLs in angle brackets (`<https://...>`).

---

## Step-by-Step Query Procedures

### 1. Resolve the Target Person (Single-Person Queries)
1. Run:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py resolve --query "<name-or-alias>"
   ```
2. If `status == "exact"`, use `person.slug`. If `ambiguous` or `not_found`, run `people` if needed and ask the user to disambiguate.

### 2. Full Patient Status or Pre-Visit Brief
1. Fetch the complete structured situation for the resolved person:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py status \
     --person "<slug>" \
     --recent-logs 5 \
     --include-stopped
   ```
   *(Add `--include-closed` if the user also asks about recently completed follow-ups.)*
2. Present the findings using the **Patient Status Template** (or the compact **Pre-Visit Brief Template** when the user is preparing for a medical appointment). Flag any overdue pending items clearly.

### 3. Search Historical Diary (`diario/YYYY.md`)
1. Query across all years (or filter by `--year` / `--type` / `--query`):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py diary \
     --person "<slug>" \
     --query "<keyword>" \
     --limit 20
   ```
2. Summarize matching episodes chronologically with exact event dates, event types, and linked evidence.

### 4. Inspect Saved Medical Reports (`referti/`)
1. List available reports (optionally filtered by `--report-type`):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py reports \
     --person "<slug>" \
     --report-type "<optional-type-slug>"
   ```
2. Read the exact `.summary.md` file(s) needed to answer specific biomarker or finding questions:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py reports \
     --person "<slug>" \
     --read "<YYYYMMDD-name.summary.md>"
   ```

### 5. Family-Wide Overview
1. When the user asks about the whole family (e.g., active medications across family members or upcoming/overdue follow-ups):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier_status.py family
   ```
   *(Optionally pass `--due-before YYYY-MM-DD` to focus on imminent deadlines.)*
2. Present the result using the **Family Dashboard Template**.

---

## Output Templates

Omit conversational filler when presenting structured status views. Adapt headings to the user's language (Italian shown below).

### Patient Status Template
```markdown
### Stato Sanitario — [Nome Persona]
**Profilo:** [Relazione] · Nascita: [Data o n/d] · Medico: [Medico o n/d]

#### Terapie e Trattamenti Attivi
| ID | Farmaco / Trattamento | Tipo | Posologia | Inizio | Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T-001 | ... | ... | ... | YYYY-MM-DD | ... |
*(Omettere tabella e scrivere "Nessuna terapia attiva" se vuoto)*

#### Pendenze Aperte
- **[ID] [Titolo]** — Stato: `[stato]` · Scadenza: `[data target / finestra]` *(evidenziare `SCADUTA` se `overdue: true`)*

#### Quadro Clinico Attuale
- **Diagnosi attive:** ...
- **Parametri vitali recenti:** ...
- **Biometria e allergie:** ...
- **Anamnesi remota / Stile di vita:** ...

#### Ultimi Eventi del Diario
- **YYYY-MM-DD** (`[tipo]`) — [Titolo]: [Sintesi breve]

#### Referti Recenti
- `YYYYMMDD-...summary.md` (`[report_type]`)
```

### Pre-Visit Brief Template (Compact)
```markdown
### Scheda Pre-Visita — [Nome Persona]
- **Dati base:** Nascita `[data]` · Allergie: `[allergie o nessuna]` · Medico: `[medico]`
- **Diagnosi attive:** [elenco sintetico]
- **Terapie attive:** [Farmaco — posologia — inizio]
- **Terapie concluse rilevanti:** [Farmaco — periodo — motivo]
- **Ultimi parametri / esami rilevanti:** [valori con data]
- **Pendenze / Quesiti aperti:** [visite o controlli pendenti]
```

### Family Dashboard Template
```markdown
### Panoramica Familiare — Terapie e Pendenze

#### Pendenze Aperte (ordinate per scadenza)
| Persona | ID | Stato | Visita / Attività | Scadenza | Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [Nome] | P-001 | da-prenotare | ... | YYYY-MM-DD | ... |

#### Terapie Attive per Persona
- **[Nome]:** [Farmaco — posologia] *(oppure "Nessuna terapia attiva")*
```

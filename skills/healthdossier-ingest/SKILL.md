---
name: healthdossier-ingest
description: "Ingest and maintain multi-person family health dossiers under ${BRAIN_HEALTHRECORDS_PATH}/: register family members, log notes/symptoms/visits/historical episodes to an append-only yearly diary, ingest medical reports/images with lazy-loaded report-type schemas, track pending follow-ups, and reconcile medications/treatments and clinical state. Use this skill when the user wants to add, record, upload, amend, or update health information for themselves or a family member."
version: 1.5.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [healthdossier, health, medical, ingestion, reports, symptoms, medications, follow-ups, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_HEALTHRECORDS_PATH
    prompt: Where can I store the medical health records of your family?
    help: Path to store the health records files
    required_for: full functionality
---

# Health Dossier Ingestion & Maintenance

Dedicated **ingestion and dossier-maintenance skill** for the **`healthdossier`** domain. It manages multi-person family health dossiers under `${BRAIN_HEALTHRECORDS_PATH}/` through a deterministic, stdlib-only Python CLI (`scripts/healthdossier.py`) and maintains the self-describing BRAIN schema (`SCHEMA.md`, `persone.md`, `tipi_referto/`) so future read-only companion `healthdossier-*` skills (such as `healthdossier-reminders` or `healthdossier-analysis`) can consume the dossiers independently.

> [!NOTE]
> **Scope Boundary (Ingestion Only):** This skill focuses exclusively on **ingesting, structuring, amending, and maintaining** patient records in `${BRAIN_HEALTHRECORDS_PATH}/`. Read-only patient analysis, dynamic visualizations, and periodic due-date monitoring are delegated to separate read-only `healthdossier-*` companion skills reading the shared BRAIN directly.

## When to Use
Invoke this skill whenever the user wants to **record, ingest, or update** health information:
- Register a new family member or update their aliases, birth date, or doctor (*io*, *mamma*, *papà*, *moglie*, *figli*).
- Log a medical note, symptom, doctor visit, vaccine, surgery, or historical resolved health episode (e.g., *"Due anni fa Luca ha avuto due settimane di febbre, poi gli è passata"*).
- Upload or share a medical report (*referto di analisi*), specialist consultation, imaging report, or photo of a document (including clinic amendments).
- Start, modify, or discontinue a medication, supplement, or specific treatment (*farmaci*, *terapie*, *fisioterapia*).
- Add, schedule, update, or complete a pending follow-up (*pendenze*, e.g., *"visita oculistica da prenotare entro 6 mesi"*).
- Correct or amend previously logged health information.

---

## Core Rules & Invariants

1. **Preserve Input & Document Language:**
   - Although this `SKILL.md` and CLI flags are in English, **all dossier content, diary entries, clinical facts, pending titles, report summaries, and user-facing replies MUST match the language of the user's input or uploaded document** (e.g., Italian when the user speaks or uploads in Italian).
   - Canonical filenames (`SCHEMA.md`, `persone.md`, `tipi_referto/`, `stato_attuale.md`, `pendenze.md`, `diario/YYYY.md`, `referti/`, `ingest.jsonl`) stay fixed for cross-skill compatibility. Pass `--lang it` (default) or `--lang en` when initializing dossiers. Never force-translate clinical notes or reports.
2. **CLI-Only Data Mutation:**
   - Dynamically resolve `<path-to-skill>/scripts/healthdossier.py` relative to this skill directory and invoke it directly with `python3 <path-to-skill>/scripts/healthdossier.py <command> ...`.
   - **Never hand-edit** `SCHEMA.md`, `persone.md`, `tipi_referto/*.md`, `stato_attuale.md`, `pendenze.md`, `diario/YYYY.md`, or `ingest.jsonl`. Always use the CLI so `schema_version`, append-only immutability, naming rules, SHA-256 hashing, and alias uniqueness are guaranteed.
   - If the CLI exits non-zero, read `stderr` and report the exact issue clearly to the user.
3. **Environment Check:**
   - Before any operation, verify `${BRAIN_HEALTHRECORDS_PATH}` is set and non-empty. If missing, halt immediately and ask the user to configure `${BRAIN_HEALTHRECORDS_PATH}`.
4. **Strict Multi-Person Resolution (Zero Guessing):**
   - Every ingestion MUST belong to an explicitly resolved person.
   - If the user omits the person or uses an ambiguous reference (e.g., a shared surname or *"aggiungi questa pressione"* when multiple profiles exist), **stop and ask the user to clarify** before writing any data.
5. **Dual Write Cadence (Diary vs. Clinical State):**
   - **Diary & Audit Log (`diario/YYYY.md` + `ingest.jsonl`) — Append-Only, Immediate:** Every ingested note, voice transcription, past episode, or report is logged immediately with its event date, ingestion timestamp, and verbatim `--raw-note` (never edit or delete past entries; corrections are added as new amendment entries via `--amends`).
   - **Clinical State (`stato_attuale.md`) — Human Confirmation Required:** **NEVER** run `therapy add`, `therapy stop`, `state add-fact`, or `state remove-fact` without explicitly proposing the exact updates and getting the user's approval first.
6. **100% Traceability:**
   - Every fact in `stato_attuale.md`, every therapy, and every pending follow-up in `pendenze.md` MUST pass `--source` pointing to its diary anchor (`diario/YYYY.md#<entry-id>`) or report summary (`referti/YYYYMMDD-<slug>.summary.md`).
7. **Voice Notes / STT & Chat Formatting:**
   - When an input arrives as a voice note / STT transcription, set `--source-type voice-note`, keep the raw text in `--raw-note`, and fix obvious phonetic typos only in `--title` / `--summary` (ask if any medical term, drug name, dosage, or number is unclear — never guess clinical numbers).
   - Wrap any external URLs printed to chat platforms in angle brackets (`<https://...>`).

---

## Shared BRAIN Contract (`${BRAIN_HEALTHRECORDS_PATH}/`)

All schemas and data live directly inside `${BRAIN_HEALTHRECORDS_PATH}/` (`schema_version: 1`) so companion read-only `healthdossier-*` skills can inspect the BRAIN autonomously without coupling to this skill's directory:

```text
${BRAIN_HEALTHRECORDS_PATH}/
├── SCHEMA.md                      # Self-describing shared schema contract (markers, columns, JSONL spec)
├── persone.md                     # Family registry: slug, full name, aliases, relation, birth date, doctor
├── tipi_referto/                  # Canonical lazy-loaded report-type schemas (<type-slug>.md)
└── <person-slug>/                 # Canonical lowercase kebab-case folder (e.g., mario-rossi)
    ├── stato_attuale.md           # Current clinical snapshot, vitals, diagnoses, active & stopped therapies, history, lifestyle
    ├── pendenze.md                # Open & completed follow-ups / pending visits (da-prenotare, prenotata, completata, annullata)
    ├── diario/
    │   └── YYYY.md                # Strictly append-only reverse-chronological yearly diary
    ├── referti/
    │   ├── YYYYMMDD-<slug>.<ext>  # Raw uploaded PDF/image (collision-safe, supports -AMENDED)
    │   └── YYYYMMDD-<slug>.summary.md # Companion structured summary following tipi_referto/<type-slug>.md
    └── ingest.jsonl               # Immutable JSONL audit log of every ingested note/document (with SHA-256 for files)
```

Starter report-type templates bundled in `<path-to-skill>/references/report-types/` (`analisi-sangue.md`, `visita-specialistica.md`, `diagnostica-immagini.md`) are automatically seeded into `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/` on initialization (without overwriting existing customizations). From then on, `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/` is the single canonical source of truth for lazy-loaded report schemas across the entire `healthdossier` domain.

---

## Step-by-Step Ingestion Procedures

### 1. Resolve or Register the Person (Always First)
1. Run `person resolve` for the mentioned person or alias (e.g., *"io"*, *"mamma"*, *"papà"*, *"Mario"*):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py person resolve --query "<name-or-alias>"
   ```
2. Handle the JSON `status`:
   - **`exact`**: Proceed using the returned `person.slug`.
   - **`ambiguous`**: Show the returned `candidates` to the user and ask which person they mean before writing anything.
   - **`not_found`**: Run `person list` to check existing profiles. If this is a new family member, confirm their full name, canonical slug (`<first-last-name>`), and useful aliases/relation with the user, then register them:
     ```bash
     python3 <path-to-skill>/scripts/healthdossier.py person add \
       --name "Mario Rossi" \
       --alias "io" \
       --relation "io" \
       --birth-date "1980-05-12" \
       --doctor "Dr. Bianchi" \
       --lang it
     ```

### 2. Ingest a Note, Symptom, Visit, or Historical Episode (Diary)
Use this for any event — including past resolved episodes with no current impact (e.g., *"2 anni fa ha avuto 2 settimane di febbre, poi gli è passata"*):
1. Determine the **event date** (`YYYY-MM-DD`). If the user gives an approximate historical date (e.g., *"due anni fa"*), note explicitly in `--summary` that the date is approximate and pass the best agreed `YYYY-MM-DD` to `--date` so it files under the right `diario/YYYY.md`.
2. Log the entry (automatically writes both `diario/YYYY.md` and `ingest.jsonl`):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py log add \
     --person "<slug>" \
     --date "YYYY-MM-DD" \
     --title "<Concise title in user's language>" \
     --type "sintomo" \
     --summary "<Clear clinical summary>" \
     --raw-note "<Exact user message or transcription>" \
     --source-type "user-note" \
     --action "<Follow-up if any>"
   ```
   - Allowed `--type` values: `nota`, `sintomo`, `visita`, `esame`, `referto`, `terapia`, `vaccino`, `intervento`, `rettifica` (or English equivalents `note`, `symptom`, `visit`, `exam`, `report`, `therapy`, `vaccine`, `surgery`, `amendment`).
3. Capture the returned `source_link` (`diario/YYYY.md#<entry-id>`) for linking any resulting pending follow-ups or state proposals.

### 3. Ingest a Medical Report or Image (`referti/`) — Lazy-Loaded Report Types
Do **not** preload all report-type templates into context. Always follow this lazy-loading flow so extraction stays homogeneous across years and evolves cleanly inside `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/`:

1. **Verify Exam Date & Readability:** Extract the actual exam/visit date (`YYYY-MM-DD`) from the report text (NOT the upload date). If the exam date or key quantitative numbers are unreadable/stripped (common with messaging photos), **never guess or invent values** — ask the user to confirm before saving.
2. **Identify Known vs. New Report Type:**
   - Run `report-type resolve` with the most specific inferred type (e.g., `"visita-oculistica"`, `"emocromo"`, `"rmn"`) and inspect `report-type list` if needed:
     ```bash
     python3 <path-to-skill>/scripts/healthdossier.py report-type resolve --query "<inferred-type>"
     python3 <path-to-skill>/scripts/healthdossier.py report-type list
     ```
   - **Case A — Known Report Type (`is_known: true`):**
     - Inform the user briefly which known rule is being used (e.g., `analisi-sangue`), then **lazy-load ONLY that rule file**:
       ```bash
       python3 <path-to-skill>/scripts/healthdossier.py report-type show --type "<slug>"
       ```
     - Draft the `.summary.md` content strictly following the returned `rules_markdown` fields, quality checks, and template (in the report's language).
   - **Case B — New / Unknown Report Type (`is_known: false`):**
     - Explicitly tell the user that this appears to be a **new report type** not yet registered (mentioning any broader fallback type if one exists, e.g., `visita-specialistica`).
     - Inspect the document and **propose**:
       1. A `kebab-case` slug, title, and recognition aliases (e.g., `visita-oculistica`, aliases: `oculista`, `esame-vista`).
       2. The structured information/fields to capture consistently for this report type now and in future years.
     - **Ask the user** to confirm the proposed fields, add any extra information they want tracked, or choose an existing type instead.
     - Once approved, persist the reusable rule under `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/<slug>.md`:
       ```bash
       python3 <path-to-skill>/scripts/healthdossier.py report-type create \
         --slug "<slug>" \
         --title "<Report Type Title>" \
         --alias "<alias-1>" \
         --rules-text "<Markdown extraction checklist and .summary.md template>"
       ```
       *(To refine an existing rule over time after user confirmation, pass `--overwrite`.)*
3. **Save Atomically via CLI** (enforces that `--report-type` exists in `${BRAIN_HEALTHRECORDS_PATH}/tipi_referto/`, copies the raw file with `YYYYMMDD-` prefix and collision handling, computes SHA-256, writes `.summary.md`, appends linked entry in `diario/YYYY.md`, and logs to `ingest.jsonl`):
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py report save \
     --person "<slug>" \
     --report-type "<known-type-slug>" \
     --date "YYYY-MM-DD" \
     --title "<Report Title>" \
     --report-name "<short-slug>" \
     --source-file "<path-to-uploaded-file>" \
     --summary-text "<Markdown summary>" \
     --diary-summary "<Concise summary for diary>" \
     --raw-note "<User message if any>" \
     --action "<Recommended follow-up if any>"
   ```
   - For an amended report reissued by a clinic, pass `--amended --amends "<old-entry-id>"` so original files are preserved untouched and the new file gets `-AMENDED`.

### 4. Reconcile Pending Follow-ups (`pendenze.md`) During Ingestion
After logging a visit, note, or report:
1. Check existing open pendings for that person (`pending list --person "<slug>"`) to see if this event **completes** an existing pending item (e.g., an eye exam that was `da-prenotare` or `prenotata`). If it matches, close it with `pending complete`:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py pending complete \
     --person "<slug>" \
     --id "P-001" \
     --completed-date "YYYY-MM-DD" \
     --outcome "<Brief outcome>" \
     --source "<new-diary-or-report-link>"
   ```
2. If the note or report introduces a **new** future action (e.g., *"prossima visita oculistica da schedulare entro 6 mesi"*), register it with exact `--due-date` OR relative `--within-months` / `--within-days`:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py pending add \
     --person "<slug>" \
     --title "Visita oculistica di controllo" \
     --status "da-prenotare" \
     --within-months 6 \
     --reference-date "YYYY-MM-DD" \
     --source "<source_link>" \
     --notes "<Optional doctor/clinic/prep notes>"
   ```
3. When the user books or reschedules an existing pending item, update it with `pending update --person "<slug>" --id "P-001" --status "prenotata" --due-date "YYYY-MM-DD"`.

### 5. Propose Clinical State & Therapy Updates (`stato_attuale.md`)
> [!WARNING]
> **Mandatory Human Confirmation Gate:** Never run `therapy add`, `therapy stop`, `state add-fact`, or `state remove-fact` until you have explicitly listed ALL proposed updates in a single clear confirmation prompt and received the user's approval.

1. Inspect the person's current state (`state show --person "<slug>"`) to check existing facts and active therapy IDs (`T-001`, ...).
2. If a single message or report implies multiple state changes (e.g., stopping a drug, starting a replacement, updating weight, or moving a resolved diagnosis from `diagnoses` to `history`), bundle **all proposed changes together** in one confirmation message.
3. After explicit approval, execute the CLI commands with `--source "<source_link>"`:
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py therapy add \
     --person "<slug>" \
     --name "Eutirox" \
     --kind "farmaco" \
     --dosage "50 mcg al mattino a digiuno" \
     --started "YYYY-MM-DD" \
     --source "<source_link>"
   ```
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py therapy stop \
     --person "<slug>" \
     --id "T-001" \
     --stopped "YYYY-MM-DD" \
     --reason "<Reason or replacement>" \
     --source "<source_link>"
   ```
   ```bash
   python3 <path-to-skill>/scripts/healthdossier.py state add-fact \
     --person "<slug>" \
     --section "vitals" \
     --label "Peso" \
     --value "74 kg" \
     --date "YYYY-MM-DD" \
     --source "<source_link>" \
     --replace-label
   ```

### 6. Corrections & Amendments
1. **Never edit past diary entries or delete original reports.**
2. For an amended clinic document, run `report save ... --amended --amends "<old-entry-id>"`.
3. For a note/value correction, run `log add ... --type "rettifica" --amends "<old-entry-id>"` with today's date, then propose any resulting update to `stato_attuale.md` for user confirmation.

---

## Ingestion Confirmation Output Template

After completing an ingestion, reply concisely in the user's language without filler:

```markdown
### Registrazione Completata — [Nome Persona]
- **Diario:** `[entry_id]` in `diario/YYYY.md` (data evento: `YYYY-MM-DD`)
- **Referto:** `[tipo_referto]` → `referti/YYYYMMDD-...` *(omettere se nota semplice)*
- **Pendenze:** [Aggiunta `P-XXX` / Completata `P-YYY` / Nessuna modifica]
- **Proposta aggiornamento `stato_attuale.md`:** [Elenco puntato delle modifiche proposte con richiesta di conferma, oppure "Nessun impatto sullo stato attuale"]
```

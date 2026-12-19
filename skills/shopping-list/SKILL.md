---
name: shopping-list
description: >-
  Use this skill when the user asks to add items to the shopping list, says something ran out (e.g., 'mi manca il latte', 'sono finite le sottilette', 'add to shopping list'), registers or saves habitual products into the catalog without adding them to the shopping list (e.g., 'aggiungi al catalogo', 'salva nel catalogo senza comprarlo'), checks what needs to be bought, browses or updates recurring product preferences (brand, package size/format, store, estimated price, or multiple online URLs), filters the list by store, or closes a completed shopping trip.
version: 1.0.1
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [shopping, groceries, list, preferences, multi-store]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_SHOPPINGLIST_PATH
    prompt: Where should I store your shopping list and product catalog files?
    help: Full path to the dedicated shopping list data directory (e.g., /opt/data/BRAIN/shopping-list)
    required_for: full functionality
---

# Personal Multi-Store Shopping List

Manage a personal, multi-store shopping list stored under `${BRAIN_SHOPPINGLIST_PATH}/` that learns recurring product preferences over time (brand, package size/format, aisle, store, estimated price, and multiple online shopping URLs) through a zero-dependency Python CLI (`scripts/shopping.py`).

## When to Use

Invoke this skill when the user asks to:
- Add missing items or groceries to the active shopping list (e.g., *"Mi manca il latte"*, *"Sono finite le sottilette"*, *"Aggiungi alla lista della spesa..."*).
- Pre-register or save habitual products into the catalog **without** adding them to the active shopping list (e.g., *"Aggiungi al catalogo..."*, *"Salva nel catalogo senza metterlo in lista..."*, *"Memorizza questo prodotto per il futuro..."*, *"Mostrami il catalogo"*).
- View or filter the active shopping list (e.g., *"Mostrami la lista"*, *"Cosa devo prendere in farmacia?"*).
- Update habitual product preferences, prices, or online shopping links (e.g., *"Da ora prendo il latte senza lattosio"*, *"Le sottilette costano 2,60€"*, *"Salva questo link Esselunga"*).
- Check off items mid-trip or close a shopping trip (e.g., *"Ho preso il latte"*, *"Ho fatto la spesa"*, *"Ho fatto la spesa ma non ho trovato le sottilette"*).
- Review past shopping history or customize store/aisle ordering.

---

## Core Invariants

1. **CLI-Only Data Mutation:** Never hand-edit `catalogo.json`, `lista.json`, `lista.md`, `config.json`, `history.jsonl`, or `storico.md`. Dynamically resolve `<path-to-skill>/scripts/shopping.py` and run it directly via `python3 <path-to-skill>/scripts/shopping.py <command> ... --json`.
2. **Environment Variable Check:** Verify `${BRAIN_SHOPPINGLIST_PATH}` is set and non-empty before running commands. If missing, halt and ask the user to configure `${BRAIN_SHOPPINGLIST_PATH}`.
3. **Language Split:**
   - Skill instructions, CLI flags, and scripts are in **English**.
   - All user-facing replies, product names, aliases, aisles (*reparti*), store names, currency formatting (`€1,89`), and generated Markdown (`lista.md`, `storico.md`) are in **Italian** (unless the user explicitly speaks another language).
4. **Single-User Simplicity:** Do not ask for or track who added an item.
5. **Multi-Store Organization:** Every item has a `store` (default: `Supermercato`; e.g., `Supermercato`, `Mercato`, `Farmacia`, `Ferramenta`, `Online`, or custom stores) and an `aisle`.
6. **Package Size in Catalog, Purchase Quantity in List:** Store the exact **package format/size** (`--size`, e.g., `4 rotoli`, `8 rotoli`, `1L`, `400g`) in `catalogo.json` because unit prices depend on pack size. Do **not** store a default purchase count in the catalog; purchase quantity (`--qty`, defaulting to `1`) applies only to active shopping list entries (`list add` / `list update`).
7. **Price & Multi-URL Support:** Every catalog and active list item supports an optional `price` (EUR, with `price_unit`) and multiple online shopping `urls` (`Label=https://...`).
8. **Anti-Spam Link Previews:** Whenever outputting URLs to a chat platform (e.g., Discord or Slack), wrap them in angle brackets — both raw URLs (`<https://example.com>`) and Markdown link targets (`[Label](<https://example.com>)`), or pass `--chat` to `list show` / `catalog list`.
9. **Error Handling:** If `scripts/shopping.py` exits non-zero, read `stderr` and report the exact error clearly to the user.

---

## Data Directory Layout (`${BRAIN_SHOPPINGLIST_PATH}/`)

All CLI subcommands auto-initialize `${BRAIN_SHOPPINGLIST_PATH}/` idempotently (you can also run `init` explicitly):
- `config.json` — default store (`Supermercato`), store order, Italian aisle order (*Ortofrutta, Panetteria, Carne & Pesce, Latticini & Frigo, Surgelati, Dispensa, Bevande, Casa & Igiene, Altro*), and currency (`EUR` / `€`).
- `catalogo.json` — learned product preferences, aliases, variants, prices, and online URLs.
- `lista.json` — active shopping list (source of truth).
- `lista.md` — auto-generated Markdown checklist grouped by **Store → Aisle**, with estimated prices, subtotals, grand total, and clickable online links.
- `history.jsonl` & `storico.md` — archive of completed shopping trips.

> **Manual Checkbox Sync:** Every read/write command automatically pre-syncs manual `- [x]` / `- [ ]` toggles made by the user directly in `lista.md` (e.g., from Obsidian or a phone editor), so manual check-offs are preserved.

---

## Workflows

### 1. Adding Items & Progressive Learning

Follow these steps in order when the user names one or more needed items:

1. **Batch Lookup First:** Resolve all mentioned items in a single CLI call using repeatable `--query` flags:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py lookup \
     --query "latte" \
     --query "sottilette" \
     --query "yogurt greco" \
     --json
   ```
2. **Triage Without Blocking:** Handle every result immediately without blocking known items on unknown ones:
   - **`status: "exact"` + `ask_mode: "auto"` (known habitual product):**
     - Immediately run `list add --item "<id>" [--qty "<N>"] --json` — **do not ask clarifying questions** (pass `--qty` only if the user explicitly specified a quantity for this trip; otherwise it defaults to `1`).
     - If the CLI returns `status: "already_in_list"`:
       - If the user explicitly asked to add more (e.g., *"aggiungi un altro litro"*), re-run with `--increment` (or `--set-qty` for *"prendine 4"*).
       - Otherwise, report that it is already in the list with its current quantity and ask whether to keep or increase it.
   - **`status: "exact"` + `ask_mode: "variant"` (product family, e.g., *pasta*):**
     - Do not re-ask brand, store, or aisle. Ask only which variant from `variants` (e.g., *"Che formato di pasta De Cecco? Spaghetti n.12, Rigatoni n.24, Mezze Maniche o altro?"*).
     - Once answered, run `list add --item "<id>" --variant "<chosen>" [--qty "<N>"] --json` (and optionally `catalog update --item "<id>" --add-variant "<chosen>" --json` for new recurring variants).
   - **`status: "exact"` + `ask_mode: "always-ask"` (variable/seasonal product, e.g., *frutta di stagione*, *carne*):**
     - Do not add silently. Do not re-ask already-known `store` or `aisle`; ask one compact Italian question for the specific details needed this time (type/cut, quantity/weight, or notes), then run `list add --item "<id>" ... --json`.
   - **`status: "ambiguous"`:**
     - Show the returned `candidates` briefly and ask the user to disambiguate.
   - **`status: "not_found"` — Habitual product (groceries, household/pharmacy staples):**
     - Apply **Progressive Profiling (Anti-Interrogation)**: ask **one compact Italian question** tailored to the product type:
       - Packaged items: type/variant, **package size/format** (e.g., `4 rotoli`, `8 rotoli`, `1L`, `400g` — crucial for accurate pricing), and brand (only if relevant). Do **not** ask for a "usual purchase quantity" to save in the catalog.
       - Loose/fresh items (fruit, vegetables, bakery): variety & unit/weight for this trip (never ask for brand).
     - Infer obvious `aisle` and `store` (e.g., *tachipirina* → `Farmacia`, *banane* → `Ortofrutta` / `Supermercato`) instead of asking trivial questions.
     - Do not demand `price` or `urls` on every new item; record them whenever the user mentions them.
     - If the user says *"uno qualsiasi"* or *"indifferente"*, pass `--brand indifferente` so brand is never asked again.
     - Once answered, save to catalog (`catalog add ...`) and add to the active list (`list add ... [--qty "<N>"]`).
   - **`status: "not_found"` — One-off / occasional item (e.g., *"candele per torta"*, *"colla a caldo"*, *"regalo"*):**
     - **MANDATORY CONFIRMATION GATE:** Never add a one-off item silently. First propose adding it to the active list and ask for confirmation (e.g., *"Le candele per la torta sembrano un acquisto una tantum: vuoi che le aggiunga alla lista della spesa (e in quale negozio)?"*).
     - Only after explicit confirmation, run `list add --one-off --name "<name>" --store "<store>" --aisle "<aisle>" ... --json`.
     - Do not add one-off items to `catalogo.json` unless the user explicitly asks to save them as habitual products.
3. **Single Consolidated Reply (Italian):** Confirm everything added immediately (store, quantity, estimated price if known) and batch any remaining questions or one-off proposals into one concise message.

### 2. Registering Products in the Catalog Only (Without Buying)

Use this workflow when the user wants to save, pre-populate, or remember one or more products in `catalogo.json` **without** adding them to the active shopping list (e.g., *"Aggiungi al catalogo il caffè Lavazza Oro 250g"*, *"Salva questi prodotti per il futuro, non mi servono ora"*, *"Memorizza nel catalogo..."*).

> **Strict Isolation Rule:** **NEVER call `list add`** during this workflow unless the user explicitly asks to also add the product to the active shopping list.

Follow these steps in order:

1. **Batch Lookup First:** Check all mentioned products against existing entries in a single call to prevent duplicates:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py lookup \
     --query "caffè" \
     --query "tonno" \
     --json
   ```
2. **Triage Each Product (Catalog-Only):**
   - **`status: "not_found"`:**
     - If the user already supplied the essential details (product name plus **package size/format** like `4 rotoli` / `250g` / `1L` and brand where relevant, or explicitly asked to save with defaults), infer obvious `aisle` and `store` and immediately run `catalog add ... --json` — **do not run `list add`**.
       ```bash
       python3 <path-to-skill>/scripts/shopping.py catalog add \
         --name "Caffè Qualità Oro 250g" \
         --id "caffe" \
         --alias "caffè" --alias "caffe" \
         --brand "Lavazza" --size "250g" --unit "pz" \
         --aisle "Dispensa" --store "Supermercato" \
         --price "3,90" \
         --json
       ```
     - If key habitual details are missing (e.g., the user only said *"Aggiungi al catalogo la carta igienica"*), ask **one compact Italian question** (Progressive Profiling: type/variant, **package size/format** e.g. `4 rotoli` vs `8 rotoli`, brand only if relevant; never ask for purchase quantity and never demand optional `price`/`urls`), then save via `catalog add ... --json` only.
     - Use `--ask-mode variant --variant "..."` for product families (e.g., *pasta*) and `--ask-mode always-ask` for variable/seasonal items (e.g., *frutta di stagione*).
   - **`status: "exact"`:**
     - Do **not** create a duplicate.
     - If the user provided new or updated preferences, run `catalog update --item "<id>" ... --json` (omit `--sync-active` unless the user explicitly asks to update an active list entry too).
     - Otherwise, report the existing catalog profile and ask whether they want to update any field.
   - **`status: "ambiguous"`:**
     - Show the returned `candidates` briefly and ask whether to update an existing catalog item or register a separate product with a distinct `--id` / `--name`.
3. **Catalog Confirmation Template (Italian — omit conversational filler):**
   ```markdown
   ### Catalogo aggiornato
   - **Salvati nel catalogo (non aggiunti alla lista):**
     - **[Prodotto]** ([Marca, Formato]) — [Negozio] › [Reparto][ · ~€[prezzo]]
   - **Aggiornati:** [Elenco, oppure ometti questa riga se nessuno]
   ```
4. **Browsing the Catalog** (*"Mostrami il catalogo"*, *"Cosa c'è nel catalogo della farmacia?"*):
   ```bash
   python3 <path-to-skill>/scripts/shopping.py catalog list --json
   # Optional filters: --store "Farmacia" | --aisle "Dispensa" | --search "latte" | --chat
   ```
   Reply in Italian using the rendered `markdown` (pass `--chat` on Discord/Slack; omit conversational filler).

### 3. One-Time Overrides vs Habit Updates

1. **One-time exception** (*"Stavolta prendi il latte parzialmente scremato"*):
   - Modify only the active list with `--override` (leaves `catalogo.json` untouched):
     ```bash
     python3 <path-to-skill>/scripts/shopping.py list add \
       --item "latte" \
       --name "Latte parzialmente scremato UHT 1L" \
       --override --json
     ```
2. **Permanent preference change** (*"Da ora prendo il latte senza lattosio"*):
   - Update the catalog and sync non-overridden active entries:
     ```bash
     python3 <path-to-skill>/scripts/shopping.py catalog update \
       --item "latte" \
       --name "Latte senza lattosio UHT 1L" \
       --sync-active --json
     ```

### 4. Managing Prices & Multiple Online URLs

1. Capture `--price` (`1,89`, `1.89`, `€1,89`, or `clear`), optional `--price-unit`, and repeatable `--url` (`"https://..."` or `"Label=https://..."`) whenever provided.
2. Add a catalog product with price and multiple online store URLs:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py catalog add \
     --name "Latte intero UHT 1L" \
     --id "latte" \
     --alias "latte" --alias "cartone di latte" \
     --brand "Granarolo" --size "1L" --unit "pz" \
     --aisle "Latticini & Frigo" --store "Supermercato" \
     --price "1,89" \
     --url "Esselunga=https://www.esselungaacasa.it/example-latte" \
     --url "Amazon=https://www.amazon.it/example-latte" \
     --json
   ```
3. Append extra URLs later and sync them to the active list:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py catalog url-add \
     --item "latte" \
     --url "Carrefour=https://www.carrefour.it/example-latte" \
     --sync-active --json
   ```
4. Update price/URL on an active entry and persist back to the catalog:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py list update \
     --item "latte" \
     --price "1,95" \
     --sync-catalog --json
   ```

### 5. Showing & Filtering the List

1. Run:
   ```bash
   python3 <path-to-skill>/scripts/shopping.py list show --json
   # Optional filters: --store "Farmacia" | --aisle "Dispensa" | --unchecked-only | --chat
   ```
   *(Pass `--chat` when replying on Discord or Slack so links render as `[Label](<https://...>)` and suppress link previews.)*
2. Reply in Italian using the rendered `markdown` (or this exact structure, omitting conversational filler; ensure URLs are wrapped in `<...>` if posting to Discord/Slack):
   ```markdown
   # Lista della spesa
   _[N] articoli · Totale stimato: ~€[totale]_

   ## [Negozio]
   _[N] articoli · Subtotale stimato: ~€[subtotale]_

   ### [Reparto]
   - [ ] **[Prodotto]** ([Marca, Formato]) — [Quantità] · ~€[prezzo] · [Link]
   ```

### 6. Partial Check-Off & Closing a Shopping Trip

1. **Mid-trip partial check-off** (*"Ho già preso latte e uova"*):
   ```bash
   python3 <path-to-skill>/scripts/shopping.py list check --item "latte" --item "uova" --json
   ```
   *(Undo with `list uncheck --item ...`; drop without buying with `list remove --item ...`.)*
2. **Closing a shopping trip** (*"Ho fatto la spesa"*, *"Ho fatto la spesa in farmacia"*, *"Ho fatto la spesa ma non ho trovato le sottilette"*):
   ```bash
   # Check off & remove all bought items, keeping excluded/not-found items on the active list:
   python3 <path-to-skill>/scripts/shopping.py close --except "sottilette" --json

   # Close only one store (leaves other stores intact):
   python3 <path-to-skill>/scripts/shopping.py close --store "Farmacia" --json

   # Close only items manually or CLI-checked (- [x]):
   python3 <path-to-skill>/scripts/shopping.py close --checked-only --json
   ```
3. **Passive Learning at Checkout:** If the user reports buying a different brand/variant or paying a new price during checkout (e.g., *"Ho preso il latte fresco a 2,10€ invece dell'UHT"*), update the active entry first via `list update` (without `--sync-catalog`) so `history.jsonl` and `storico.md` record what was actually bought, then run `close`, and briefly ask in Italian whether to update the catalog preference/price permanently (`catalog update`).
4. **Checkout Confirmation Template (Italian — omit conversational filler):**
   ```markdown
   ### Spesa chiusa ([YYYY-MM-DD])
   - **Negozi:** [Elenco negozi]
   - **Comprati e rimossi:** [Conteggio] ([Totale stimato se presente])
   - **Rimasti in lista:** [Elenco articoli esclusi/non trovati, o "Nessuno"]
   ```

---

## CLI Quick Reference (Explicit Flags Only)

| Action | Command |
|---|---|
| Initialize `${BRAIN_SHOPPINGLIST_PATH}` | `shopping.py init --json` |
| Batch catalog lookup | `shopping.py lookup --query "<q1>" [--query "<q2>"] --json` |
| Add catalog product (catalog-only) | `shopping.py catalog add --name "<name>" [--id --alias --brand --size --unit --aisle --store --price --price-unit --url --variant --ask-mode --notes] --json` |
| Update catalog product | `shopping.py catalog update --item "<item>" [...fields...] [--sync-active] --json` |
| Add / remove URLs | `shopping.py catalog url-add --item "<item>" --url "<spec>" [--sync-active] --json` / `catalog url-remove --item "<item>" --target "<url_or_label>" [--sync-active] --json` |
| Inspect / browse / delete catalog | `shopping.py catalog get\|remove --item "<item>" --json` / `catalog list [--store S] [--aisle A] [--search Q] [--chat] --json` |
| Add catalog item to list | `shopping.py list add --item "<item>" [--qty --variant --store --price --url --override --increment --set-qty] --json` |
| Add confirmed one-off item | `shopping.py list add --one-off --name "<name>" [--qty --unit --aisle --store --price --url --notes] --json` |
| Update active entry | `shopping.py list update --item "<item>" [--filter-store S] [--qty --add-qty --price --url --store --aisle --override --sync-catalog] --json` |
| Check / uncheck / remove | `shopping.py list check\|uncheck\|remove --item "<item>" [--item ...] [--store S] [--all-matches] --json` |
| Show / re-render active list | `shopping.py list show [--store S] [--aisle A] [--unchecked-only] [--chat] --json` / `list render --json` |
| Close shopping trip | `shopping.py close [--except "<item>" ...] [--store S] [--checked-only] [--date YYYY-MM-DD] [--notes "..."] --json` |
| Inspect history | `shopping.py history [--limit N] [--item Q] [--store S] --json` |
| Customize stores / aisles | `shopping.py config show\|set-default-store --store S\|set-stores --store S ...\|set-aisles --aisle A ... --json` |

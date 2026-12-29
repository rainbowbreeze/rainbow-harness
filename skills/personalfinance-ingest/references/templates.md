# Personal Finance LLM Wiki — Templates & Taxonomy

All Wiki pages under `${BRAIN_PERSONALFINANCEKB_PATH}/` MUST include valid YAML frontmatter so `scripts/wiki_ops.py rebuild-index` and `lint` can index and validate them deterministically.

---

## 1. Pillar Topics Taxonomy (`concepts/<tema>.md`)
Prefer these canonical kebab-case topic slugs (add new ones in `SCHEMA.md` only when a distinct major theme emerges):
- `asset-allocation` — Costruzione portafoglio, diversificazione, ribilanciamento, orizzonte temporale
- `fondo-emergenza` — Liquidità, conti deposito, ETF monetari, dimensionamento cuscinetto
- `etf-azionari` — Indici globali (MSCI World, FTSE All-World, S&P 500), emergenti, fattoriali, PAC vs PIC
- `etf-obbligazionari` — Duration, rischio tassi, copertura valutaria, bond ETF vs bond singoli
- `btp` — BTP, BTP Valore, BTP Italia, titoli di Stato europei, scalette obbligazionarie
- `oro` — Ruolo in portafoglio, ETC oro, protezione inflazione / debasement trade
- `previdenza-complementare` — Fondi pensione negoziali/aperti, TFR, deducibilità fiscale
- `fisco` — Regime amministrato vs dichiarativo, minusvalenze, imposta di bollo, tassazione 12,5% / 26%
- `broker` — Scelta intermediari, commissioni, sicurezza, conti italiani vs esteri
- `inflazione-tassi` — Banche centrali (Fed, BCE), tassi reali, shock petrolio/macro, cambio EUR/USD

---

## 2. Episode Card Template (`episodes/<source>/<YYYY-MM-DD>-<slug>.md`)
Immutable 1:1 summary of a single episode. Keep concise (~150–300 words).

```markdown
---
type: episode
episode_id: 123
source: the-bull
episode_date: 2026-11-26
title: "374. È il petrolio che muove i tuoi ETF per questo oro e bond hanno deluso"
transcript_file: "transcripts/the-bull/ep374.txt"
topics: [inflazione-tassi, etf-azionari, etf-obbligazionari, oro, asset-allocation]
instruments: [S&P 500, MSCI World, Treasury USA, Oro, Dollaro USA]
summary: "Analisi del legame tra petrolio, inflazione, tassi reali Fed e performance 2026 di azioni, bond, oro e cambio EUR/USD."
---

# 374. È il petrolio che muove i tuoi ETF per questo oro e bond hanno deluso

**Fonte:** `the-bull` | **Data:** `2026-11-26` | **Provenance:** `[the-bull | 374. È il petrolio che muove i tuoi ETF per questo oro e bond hanno deluso | 2026-11-26]`

## Tesi principali
- <Punto chiave 1>
- <Punto chiave 2>
- <Punto chiave 3>

## Strumenti e concetti citati
- <Strumento / indice / regola fiscale>

## Implicazioni operative / posizioni dell'autore
- <Eventuale consiglio o presa di posizione esplicita dell'autore in questa puntata>
```

---

## 3. Source Profile Template (`sources/<source>.md`)

```markdown
---
type: source
source: the-bull
title: "The Bull (Riccardo Spada)"
updated: 2026-12-29
summary: "Profilo filosofico, principi ricorrenti ed evoluzione nel tempo del podcast The Bull."
---

# The Bull (Riccardo Spada)

## Filosofia di fondo e principi ricorrenti
- <Principio 1> `[the-bull | Titolo Episodio | YYYY-MM-DD]`
- <Principio 2> `[the-bull | Titolo Episodio | YYYY-MM-DD]`

## Temi pilastro coperti
- [Asset Allocation](../concepts/asset-allocation.md)
- [Inflazione e tassi](../concepts/inflazione-tassi.md)

## Timeline dei cambi di posizione o aggiornamenti rilevanti
*(Ordine cronologico crescente — non sovrascrivere mai il passato.)*
- **YYYY-MM-DD**: <Posizione iniziale o aggiornamento> `[the-bull | Titolo Episodio | YYYY-MM-DD]`
- **YYYY-MM-DD**: <Evoluzione successiva> `[the-bull | Titolo Episodio | YYYY-MM-DD]`
```

---

## 4. Concept Page Template (`concepts/<tema>.md`)
**Strict rule**: separate subsection per `source`, dated chronology, explicit agreements/disagreements, mandatory provenance.

```markdown
---
type: concept
slug: btp
title: "BTP e titoli di Stato"
updated: 2026-12-29
topics: [btp, etf-obbligazionari]
summary: "Posizioni dei diversi podcast su BTP, BTP Valore, scalette obbligazionarie e confronto con ETF obbligazionari."
---

# BTP e titoli di Stato

## Posizioni per fonte

### `the-bull`
- **YYYY-MM-DD**: <Posizione datata> `[the-bull | Titolo | YYYY-MM-DD]` ([scheda](../episodes/the-bull/YYYY-MM-DD-slug.md))
- **YYYY-MM-DD**: <Eventuale aggiornamento successivo> `[the-bull | Titolo | YYYY-MM-DD]`

### `<altro-podcast>`
- **YYYY-MM-DD**: <Posizione datata> `[<altro-podcast> | Titolo | YYYY-MM-DD]`

## Accordi e disaccordi tra podcast
- **Punti di accordo**: ...
- **Punti di disaccordo / sfumature**: ...
- **Fonti senza copertura nota**: *(indicare se un podcast indicizzato non ha mai trattato il tema)*
```

---

## 5. Comparison Page Template (`comparisons/<slug>.md`)

```markdown
---
type: comparison
slug: btp-singoli-vs-etf-obbligazionari
title: "BTP singoli vs ETF obbligazionari"
updated: 2026-12-29
topics: [btp, etf-obbligazionari]
summary: "Confronto ragionato tra obbligazioni singole e ETF obbligazionari secondo i podcast indicizzati."
---

# BTP singoli vs ETF obbligazionari

## Sintesi comparativa per fonte
| Fonte | Quando preferisce i bond singoli | Quando preferisce gli ETF obbligazionari | Provenance |
| :--- | :--- | :--- | :--- |
| `the-bull` | ... | ... | `[the-bull | Titolo | YYYY-MM-DD]` |

## Criteri decisionali emersi dal corpus
- ...
```

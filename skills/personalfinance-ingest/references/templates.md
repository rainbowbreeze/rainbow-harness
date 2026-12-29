# Personal Finance LLM Wiki — Templates & Taxonomy

All Wiki pages under `${BRAIN_PERSONALFINANCEKB_PATH}/` MUST include valid YAML frontmatter so `scripts/wiki_ops.py rebuild-index` and `lint` can index and validate them deterministically.

---

## 1. Pillar Topics Taxonomy (`concepts/<topic>.md`)
Prefer these canonical kebab-case topic slugs (add new ones in `SCHEMA.md` only when a distinct major theme emerges):
- `asset-allocation` — Portfolio construction, diversification, rebalancing, time horizon
- `fondo-emergenza` — Liquidity, deposit accounts, money-market ETFs, emergency buffer sizing
- `etf-azionari` — Global equity indices (MSCI World, FTSE All-World, S&P 500), emerging markets, factor investing, DCA vs lump sum
- `etf-obbligazionari` — Duration, interest-rate risk, currency hedging, bond ETFs vs individual bonds
- `btp` — Italian BTPs, BTP Valore, BTP Italia, European government bonds, bond ladders
- `oro` — Portfolio role, gold ETCs, inflation hedge / debasement trade
- `previdenza-complementare` — Negotiated/open pension funds, TFR allocation, tax deductibility
- `fisco` — Administered vs declarative tax regime, capital losses, stamp duty, 12.5% / 26% taxation
- `broker` — Broker selection, fees, safety, Italian vs foreign accounts
- `inflazione-tassi` — Central banks (Fed, ECB), real rates, oil/macro shocks, EUR/USD exchange rate

---

## 2. Episode Card Template (`episodes/<source>/<YYYY-MM-DD>-<slug>.md`)
Immutable 1:1 summary of a single episode. Keep concise (~150–300 words).

```markdown
---
type: episode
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

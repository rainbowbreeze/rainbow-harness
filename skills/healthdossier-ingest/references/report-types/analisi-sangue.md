---
report_type: analisi-sangue
title: Analisi di Laboratorio (Sangue / Urine)
aliases: [emocromo, esami-sangue, analisi-cliniche, laboratorio, esami-urine, biochimica, blood-test, lab-report]
language: it
---

# Regole di Estrazione: Analisi di Laboratorio (`analisi-sangue`)

Usa questo template quando il referto contiene valori quantitativi di laboratorio (esami del sangue, urine, profili ormonali, lipidici, tiroidei, metabolici).

## Informazioni obbligatorie da catturare
1. **Data prelievo / esame** (`YYYY-MM-DD`, NON la data di stampa o invio).
2. **Struttura / Laboratorio** e medico prescrittore (se indicato).
3. **Tutti i biomarcatori quantitativi** con valore osservato, unità di misura, intervallo di riferimento e stato (`NORMALE`, `ALTO`, `BASSO`, `FUORI RANGE`).
4. **Evidenziazione anomalie**: elencare esplicitamente tutti i parametri fuori range nella sintesi clinica.
5. **Note del laboratorio / avvertenze** (es. campione emolizzato, digiuno, metodica).

## Regole di controllo qualità
- Non arrotondare né convertire unità di misura: riporta esattamente ciò che compare sul referto.
- Se un valore o un intervallo di riferimento è illeggibile, non indovinare: chiedi conferma all'utente prima di salvare.

## Template `.summary.md`
```markdown
---
report_type: analisi-sangue
exam_date: YYYY-MM-DD
---

# Sintesi: [Titolo Analisi] (YYYY-MM-DD)
- **Tipo referto:** `analisi-sangue`
- **Struttura / Laboratorio:** [Nome laboratorio]
- **Medico prescrittore:** [Nome o n/d]
- **Valori fuori range:** [Elenco breve oppure "Nessuno"]
- **Conclusione sintetica:** [1-2 frasi sul quadro complessivo]

## Valori di Laboratorio Estratti
| Parametro | Valore | Unità | Intervallo di Riferimento | Stato |
| :--- | :--- | :--- | :--- | :--- |
| Emoglobina | 13.8 | g/dL | 12.0 - 16.0 | NORMALE |
| Colesterolo LDL | 165 | mg/dL | < 115 | **ALTO** |

## Note del Laboratorio
- [Eventuali note o "Nessuna"]
```

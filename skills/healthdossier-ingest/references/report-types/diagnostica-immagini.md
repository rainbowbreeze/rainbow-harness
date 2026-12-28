---
report_type: diagnostica-immagini
title: Diagnostica per Immagini (RMN / TAC / RX / Ecografia)
aliases: [ecografia, rmn, risonanza, tac, radiografia, rx, imaging, radiologia]
language: it
---

# Regole di Estrazione: Diagnostica per Immagini (`diagnostica-immagini`)

Usa questo template per ecografie, radiografie (RX), TAC, risonanze magnetiche (RMN) e altri esami di radiologia o diagnostica strumentale per immagini.

## Informazioni obbligatorie da catturare
1. **Data dell'esame** (`YYYY-MM-DD`).
2. **Modalità e distretto anatomico** (es. *RMN ginocchio destro*, *Ecografia addome completo*) + uso eventuale di mezzo di contrasto.
3. **Struttura e radiologo/specialista**.
4. **Quesito diagnostico** (se riportato).
5. **Riscontri principali** (reperti normali rilevanti, lesioni, dimensioni/misure esatte riportate nel testo).
6. **Confronto con esami precedenti** (se il referto cita esami passati: invariato, migliorato, peggiorato).
7. **Conclusioni e indicazioni** (eventuali approfondimenti o controlli consigliati).

## Template `.summary.md`
```markdown
---
report_type: diagnostica-immagini
exam_date: YYYY-MM-DD
---

# Sintesi: [Modalità e Distretto] (YYYY-MM-DD)
- **Tipo referto:** `diagnostica-immagini`
- **Modalità / Distretto:** [Es. Ecografia addome superiore, senza mdc]
- **Struttura / Medico:** [Struttura — Radiologo]
- **Quesito diagnostico:** [Quesito o n/d]

## Riscontri Principali
- [Reperto 1 con eventuali misure]
- [Reperto 2]

## Confronto con Esami Precedenti
- [Confronto riportato o "Nessun confronto citato"]

## Conclusioni e Indicazioni
- [Conclusione del referto ed eventuali follow-up consigliati]
```

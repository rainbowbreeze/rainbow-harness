---
report_type: visita-specialistica
title: Visita Specialistica
aliases: [visita, consulenza-specialistica, referto-visita, cardiologo, dermatologo, ortopedico, endocrinologo, specialist-visit]
language: it
---

# Regole di Estrazione: Visita Specialistica (`visita-specialistica`)

Usa questo template per referti narrativi di visite ambulatoriali o consulenze specialistiche (salvo che esista un tipo più specifico già censito, es. `visita-oculistica`).

## Informazioni obbligatorie da catturare
1. **Data della visita** (`YYYY-MM-DD`).
2. **Specialità, medico e struttura**.
3. **Motivo della visita / quesito clinico** (sintomi o controllo programmato).
4. **Esame obiettivo / riscontri principali** (parametri misurati durante la visita e osservazioni chiave).
5. **Diagnosi o ipotesi diagnostica**.
6. **Terapie prescritte o modificate** (nome farmaco/trattamento, posologia, durata) — da proporre poi per `stato_attuale.md`.
7. **Esami o controlli raccomandati e tempistiche** (es. *"controllo tra 6 mesi"*) — da registrare in `pendenze.md`.

## Template `.summary.md`
```markdown
---
report_type: visita-specialistica
exam_date: YYYY-MM-DD
---

# Sintesi: [Titolo Visita Specialistica] (YYYY-MM-DD)
- **Tipo referto:** `visita-specialistica`
- **Specialità:** [Specialità]
- **Medico / Struttura:** [Nome medico — Struttura]
- **Quesito / Motivo:** [Motivo della visita]

## Riscontri Principali ed Esame Obiettivo
- [Riscontro 1]
- [Riscontro 2]

## Diagnosi / Conclusioni
- [Diagnosi o conclusione del medico]

## Terapia Prescritta o Modificata
- [Farmaco / trattamento, dosaggio, durata — oppure "Nessuna modifica"]

## Follow-up e Controlli Consigliati
- [Prossima visita o esame con tempistica — oppure "Nessuno"]
```

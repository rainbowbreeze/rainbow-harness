# Sources (`sources/`) — Directory Resolver

> **Primary Home for:** Bulk raw data imports, reference snapshots, archives, and external datasets.

---

## 1. What Goes Here
- Chat history exports (Claude, ChatGPT), bulk CSV/JSON imports, PDF text extractions, book summaries.
- Slug convention: `source-name-YYYYMMDD.md`

## 2. What Does NOT Go Here
- Single-entity API responses or LinkedIn dumps — store in `people/.raw/` or `companies/.raw/`.
- Meeting notes & raw transcripts [`meetings/`](../meetings/README.md) (raw transcripts go in `meetings/.raw/YYYY/`).

---

## 3. Source Page Template

```markdown
---
type: source
id: source-name-20260813
title: Source Title
aliases: []
status: active # active | draft | in-progress | on-hold | closed | archived
tags: [source, reference]
relations: []
source_type: document-snapshot
acquired_at: "20260813"
origin_url: "https://example.com/source"
updated_at: "YYYYMMDD"
---

# Source Title

> Executive summary: What this source contains, its provenance, and which entities it informs.

## Key Extracts & Findings
- High-signal facts or quotes extracted from the source.

## See Also
- [Related Concept](../concepts/concept-slug.md)

---

## Timeline
- **YYYYMMDD** | [Source Capture] — Archived source snapshot into knowledge base.
```

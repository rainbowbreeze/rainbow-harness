# Sources (`sources/`) — Directory Resolver

> **Primary Home for:** Bulk raw data imports, reference snapshots, archives, and external datasets.

---

## 1. What Goes Here
- Chat history exports (Claude, ChatGPT), bulk CSV/JSON imports, PDF text extractions, book summaries.
- Slug convention: `source-name-YYYY-MM-DD.md`

## 2. What Does NOT Go Here
- Single-entity API responses or LinkedIn dumps — store in `people/.raw/` or `companies/.raw/`.
- Active meeting notes [`meetings/`](../meetings/README.md).

---

## 3. Source Page Template

```markdown
---
type: source
id: source-name-2026-08-13
title: Source Title
aliases: []
status: active # active | draft | in-progress | on-hold | closed | archived
tags: [source, reference]
relations: []
source_type: document-snapshot
acquired_at: "2026-08-13"
origin_url: "https://example.com/source"
updated_at: "YYYY-MM-DD"
---

# Source Title

> Executive summary: What this source contains, its provenance, and which entities it informs.

## Key Extracts & Findings
- High-signal facts or quotes extracted from the source.

## See Also
- [Related Concept](../concepts/concept-slug.md)

---

## Timeline
- **YYYY-MM-DD** | [Source Capture] — Archived source snapshot into knowledge base.
```

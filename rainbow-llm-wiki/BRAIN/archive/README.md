# Archive (`archive/`) — Directory Resolver

> **Primary Home for:** Obsolete, merged, superseded, or retired files preserved for historical reference.

---

## 1. What Goes Here
- Merged duplicate pages (entities are never deleted; absorbed duplicates are preserved here).
- Completed projects from prior years no longer active.
- Defunct companies or retired initiatives.

## 2. What Does NOT Go Here
- Active or in-progress entities — keep them in their primary MECE directory.
- Unsorted quick captures — use [`inbox/`](../inbox/README.md).

---

## 3. Archived Entity Template

```markdown
---
type: person # preserve original entity type
id: retired-entity-slug
title: Retired Entity Title
aliases: []
status: archived # active | draft | in-progress | on-hold | closed | archived
tags: [archived]
relations: []
updated_at: "YYYY-MM-DD"
---

# Retired Entity Title

> Executive summary: Historical record preserved for provenance (merged into survivor or retired).

## Archive Notes
- **Reason:** Merged duplicate / Retired initiative
- **Superseded By:** [Survivor Page](../people/survivor-slug.md)

---

## Timeline
- **YYYY-MM-DD** | [Archive] — Moved to `archive/` with `status: archived`.
```

# Inbox (`inbox/`) — Temporary Staging

> **Purpose:** Staging area for quick captures, fleeting notes, or uncategorized observations before walking the resolver.

---

## 1. What Goes Here
- Raw dumps, voice-to-text captures, links needing reading.
- Slug convention: `capture-slug.md`

## 2. Invariant Rule
- The inbox is **temporary**.
- During routine maintenance (`python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py`), items in `inbox/` must be categorized into their permanent MECE directory and removed from here.

---

## 3. Inbox Note Template

```markdown
---
type: inbox
id: capture-slug
title: Quick Capture Title
aliases: []
status: draft # active | draft | in-progress | on-hold | closed | archived
tags: [inbox, triage]
relations: []
updated_at: "YYYY-MM-DD"
---

# Quick Capture Title

> Executive summary: Raw fleeting note awaiting classification via RESOLVER.md.

## Raw Capture
- Unsorted thoughts, links, or snippets to triage.

## Open Threads
- Classify via `RESOLVER.md` and move to permanent MECE directory.

---

## Timeline
- **YYYY-MM-DD** | [Quick Capture] — Captured into inbox for triage.
```

# Meetings (`meetings/`) — Directory Resolver

> **Primary Home for:** Records, analyses, decisions, action items, and transcripts of specific meetings or calls.

---

## 1. What Goes Here
- Meeting notes, customer interview transcripts, 1:1 call notes, board syncs.
- Path convention (year-partitioned): `meetings/YYYY/YYYY-MM-DD-topic-or-participants.md` (use `../../` for relative links to other domains).

## 2. What Does NOT Go Here
- General bios of participants [`people/`](../people/README.md) (enrich people pages using insights from the meeting).
- Broad company profiles [`companies/`](../companies/README.md)

---

## 3. Meeting Page Template

````markdown
---
type: meeting
id: 2026-08-13-meeting-title
title: Meeting Title
aliases: []
status: closed # active | draft | in-progress | on-hold | closed | archived
tags: [tag1, tag2]
relations:
  - target: "projects/project-slug"
    type: "review-target"
date: "2026-08-13"
participants:
  - "people/participant-1"
  - "people/participant-2"
updated_at: "2026-08-13"
---

# Meeting Title

> Executive summary: High-level distillation of the meeting outcome and strategic significance.

## Attendees
- [Participant 1](../../people/participant-1.md)
- [Participant 2](../../people/participant-2.md)

## Key Decisions Made
1. Decision 1
2. Decision 2

## Action Items & Owners
- [ ] Task 1 — Owner: [Participant 1](../../people/participant-1.md)
- [ ] Task 2 — Owner: [Participant 2](../../people/participant-2.md)

## Strategic Takeaways
- Synthesis of what was communicated and what was unsaid.

## Open Threads
- Follow-ups still pending after this meeting.

## See Also
- [Participant 1](../../people/participant-1.md)

---

## Timeline
- **2026-08-13** | [Meeting Record] — Captured notes, decisions, and full transcript.

## Full Transcript / Raw Notes
```text
[Paste transcript or raw timestamped notes here]
```
````

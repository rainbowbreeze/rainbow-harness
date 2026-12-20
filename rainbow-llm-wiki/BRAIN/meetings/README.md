# Meetings (`meetings/`) — Directory Resolver

> **Primary Home for:** Records, analyses, decisions, action items, and transcripts of specific meetings or calls.

---

## 1. What Goes Here
- Meeting notes, customer interview analyses, 1:1 call summaries, board syncs.
- Path convention (year-partitioned): `meetings/YYYY/YYYYMMDD-topic-or-participants.md` (use `../../` for relative links to other domains).
- Raw transcript sidecars (year-partitioned): move the original transcript file into `meetings/.raw/YYYY/<meeting-id>.<ext>` (e.g. `meetings/.raw/2026/20260813-meeting-title.txt`) and link it below `## Timeline` using `../.raw/YYYY/<meeting-id>.<ext>`.

## 2. What Does NOT Go Here
- General bios of participants [`people/`](../people/README.md) (enrich people pages using insights from the meeting).
- Broad company profiles [`companies/`](../companies/README.md)

---

## 3. Meeting Page Template

````markdown
---
type: meeting
id: 20260813-meeting-title
title: Meeting Title
aliases: []
status: closed # active | draft | in-progress | on-hold | closed | archived
tags: [tag1, tag2]
relations:
  - target: "projects/project-slug"
    type: "review-target"
date: "20260813"
participants:
  - "people/participant-1"
  - "people/participant-2"
updated_at: "20260813"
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
- **20260813** | [Meeting Record] — Captured notes, decisions, and archived raw transcript sidecar.

## Full Transcript / Raw Notes
- [Full Transcript](../.raw/2026/20260813-meeting-title.txt)
````

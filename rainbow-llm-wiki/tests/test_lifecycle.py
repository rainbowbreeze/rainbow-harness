#!/usr/bin/env python3
"""End-to-end lifecycle tests covering multi-domain entities, edits, merges, and 150-entity CLI scale."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "BRAIN", ".scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from graph import build_graph  # noqa: E402
from index import build_index  # noqa: E402
from lint import run_lint  # noqa: E402
from query import run_query  # noqa: E402
from stats import run_stats  # noqa: E402


def create_clean_wiki() -> str:
    directory = tempfile.mkdtemp(prefix="rainbow-wiki-e2e-")
    for sub in (
        "people",
        "people/.raw",
        "companies",
        "companies/.raw",
        "schools",
        "projects",
        "concepts",
        "ideas",
        "meetings/2025",
        "meetings/2026",
        "events/2025",
        "events/2026",
        "deals",
        "writing",
        "sources",
        "inbox",
        "archive",
        ".custom",
    ):
        os.makedirs(os.path.join(directory, sub), exist_ok=True)
    with open(os.path.join(directory, ".version"), "w", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "version": "3.0.0",
                    "installed_at": "2026-08-15T00:00:00.000Z",
                    "upstream": "rainbowbreeze/rainbow-harness",
                    "ref": "main",
                    "update_channel": "main",
                    "schema_version": "3.0.0",
                    "applied_migrations": [
                        "2.0.0-schema-hardening",
                        "2.0.0-year-partition-meetings-events",
                    ],
                },
                indent=2,
            )
            + "\n"
        )
    with open(os.path.join(directory, "log.md"), "w", encoding="utf-8") as fh:
        fh.write("# Knowledge Base Event Log\n\n")
    return directory


def write_entity(wiki_dir: str, rel_path: str, content: str) -> str:
    full = os.path.join(wiki_dir, rel_path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(content)
    return full


def run_cli(
    script_name: str, args: list[str], wiki_dir: str
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["RAINBOW_WIKI_PATH"] = wiki_dir
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS_DIR, script_name), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestEndToEndLifecycle(unittest.TestCase):
    def test_multi_domain_creation_custom_domain_indexing_graphing_and_queries(
        self,
    ) -> None:
        directory = create_clean_wiki()
        try:
            os.makedirs(os.path.join(directory, "partnerships"), exist_ok=True)
            with open(
                os.path.join(directory, ".custom", "domains.json"),
                "w",
                encoding="utf-8",
            ) as fh:
                json.dump(
                    {
                        "domains": [
                            {
                                "dir": "partnerships",
                                "title": "Local Partnerships (`partnerships/`)",
                            }
                        ]
                    },
                    fh,
                )

            write_entity(
                directory,
                "people/mario-rossi.md",
                """---
type: person
id: mario-rossi
title: Mario Rossi
aliases: ["Preside Rossi", "@mrossi"]
status: active
tags: [education, pavia, leadership]
relations: []
role: Dirigente Scolastico
company: Istituto Comprensivo Corso Cavour
emails: ["mario.rossi@scuola.it", "m.rossi@personal.it"]
phones: ["+39 333 123 4567"]
location: "Pavia, Italy"
updated_at: "2026-08-15"
---

# Mario Rossi

> Principal leading digital citizenship initiatives across Pavia schools.

## State
- **Role:** Dirigente Scolastico
- **School:** [IC Corso Cavour](../schools/ic-corso-cavour-pavia.md)

## Open Threads
- Confirm workshop calendar for autumn term.

---

## Timeline
- **2026-08-15** | [Meeting] — Discussed Patti Digitali roadmap.
""",
            )

            write_entity(
                directory,
                "people/anna-bianchi.md",
                """---
type: person
id: anna-bianchi
title: Anna Bianchi
aliases: ["@abianchi"]
status: active
tags: [education, digital-literacy]
relations: []
role: Animatore Digitale
emails: ["anna.bianchi@scuola.it"]
phones: ["+39 340-987-6543"]
updated_at: "2026-08-15"
---

# Anna Bianchi

> Digital animator coordinating parent-teacher smartphone agreements.

---

## Timeline
- **2026-08-15** | [Email] — Shared school onboarding checklist.
""",
            )

            write_entity(
                directory,
                "companies/edutech-lab.md",
                """---
type: company
id: edutech-lab
title: EduTech Lab
aliases: ["EduTech"]
status: active
tags: [edtech, tooling]
relations:
  - target: "people/anna-bianchi"
    type: "advisor"
stage: Seed
industry: Education Technology
website: "https://edutech.example.com"
updated_at: "2026-08-15"
---

# EduTech Lab

> Builds open-source digital wellbeing curricula for schools.

---

## Timeline
- **2026-08-15** | [Research] — Logged company profile.
""",
            )

            write_entity(
                directory,
                "concepts/patti-digitali-pavesi.md",
                """---
type: concept
id: patti-digitali-pavesi
title: Patti Digitali Pavesi
aliases: ["Patti Digitali"]
status: active
tags: [digital-wellbeing, pavia, manifesto]
relations: []
domain: Digital Citizenship
updated_at: "2026-08-15"
---

# Patti Digitali Pavesi

> Community-wide parent and school pact promoting mindful smartphone adoption for minors.

---

## Timeline
- **2026-08-15** | [Origin] — Documented framework.
""",
            )

            write_entity(
                directory,
                "schools/ic-corso-cavour-pavia.md",
                """---
type: school
id: ic-corso-cavour-pavia
title: Istituto Comprensivo Corso Cavour
aliases: ["IC Cavour", "PVIC82600E"]
status: active
tags: [school, pavia, elementary, middle-school]
city: "Pavia"
addresses:
  - "Via Corso Cavour 25, Pavia"
class_levels:
  - elementary
  - middle
principal: "people/mario-rossi"
digital_animator: "people/anna-bianchi"
contacts: []
patti_digitali_pavesi: true
patti_digitali_subscribed_at: "2025-10-15"
relations:
  - target: "concepts/patti-digitali-pavesi"
    type: "manifesto-subscriber"
updated_at: "2026-08-15"
---

# Istituto Comprensivo Corso Cavour

> Comprehensive public school in Pavia subscribed to Patti Digitali Pavesi.

## Leadership
- **Principal:** [Mario Rossi](../people/mario-rossi.md)
- **Digital Animator:** [Anna Bianchi](../people/anna-bianchi.md)

---

## Timeline
- **2026-08-15** | [Sync] — Verified leadership roster.
""",
            )

            write_entity(
                directory,
                "projects/digital-handbook.md",
                """---
type: project
id: digital-handbook
title: Digital Handbook
aliases: ["handbook"]
status: in-progress
tags: [education, publishing]
relations:
  - target: "schools/ic-corso-cavour-pavia"
    type: "pilot-school"
owner: "people/anna-bianchi"
repo: "https://github.com/example/digital-handbook"
updated_at: "2026-08-15"
---

# Digital Handbook

> Practical open handbook for teachers and families on age-appropriate tech use.

## Open Threads
- Finalize chapter 3 privacy checklist.

---

## Timeline
- **2026-08-15** | [Milestone] — Drafted table of contents.
""",
            )

            write_entity(
                directory,
                "deals/edutech-seed-2026.md",
                """---
type: deal
id: edutech-seed-2026
title: EduTech Lab Seed 2026
aliases: []
status: closed
tags: [seed, edtech]
relations: []
company: "companies/edutech-lab"
stage: Seed
amount: "$2M"
lead_investor: "people/mario-rossi"
updated_at: "2026-08-15"
---

# EduTech Lab Seed 2026

> Seed round funding open curriculum tools.

---

## Timeline
- **2026-08-15** | [Close] — Closed seed financing.
""",
            )

            write_entity(
                directory,
                "meetings/2026/2026-08-15-pavia-kickoff.md",
                """---
type: meeting
id: 2026-08-15-pavia-kickoff
title: Pavia Autumn Kickoff
aliases: []
status: closed
tags: [pavia, kickoff]
relations:
  - target: "projects/digital-handbook"
    type: "review-target"
date: "2026-08-15"
participants:
  - "people/mario-rossi"
  - "people/anna-bianchi"
updated_at: "2026-08-15"
---

# Pavia Autumn Kickoff

> Aligned school calendar and handbook rollout.

## Attendees
- [Mario Rossi](../../people/mario-rossi.md)
- [Anna Bianchi](../../people/anna-bianchi.md)

---

## Timeline
- **2026-08-15** | [Meeting] — Kickoff call completed.

## Full Transcript / Raw Notes
Transcript-only phrase: espresso-machine-calibration-99.
""",
            )

            write_entity(
                directory,
                "events/2026/2026-10-20-pavia-digital-day.md",
                """---
type: event
id: 2026-10-20-pavia-digital-day
title: Pavia Digital Day 2026
aliases: ["#PaviaDigital2026"]
status: active
tags: [pavia, event]
relations:
  - target: "schools/ic-corso-cavour-pavia"
    type: "host"
  - target: "people/mario-rossi"
    type: "speaker"
start_date: "2026-10-20"
end_date: "2026-10-20"
location: "Pavia, Italy"
updated_at: "2026-08-15"
---

# Pavia Digital Day 2026

> Public assembly celebrating digital pacts across Pavia schools.

## Host
- [IC Corso Cavour](../../schools/ic-corso-cavour-pavia.md)

---

## Timeline
- **2026-08-15** | [Planning] — Announced event date.
""",
            )

            write_entity(
                directory,
                "writing/why-digital-pacts-work.md",
                """---
type: writing
id: why-digital-pacts-work
title: Why Digital Pacts Work
aliases: []
status: draft
tags: [essays, digital-wellbeing]
relations:
  - target: "concepts/patti-digitali-pavesi"
    type: "explores"
updated_at: "2026-08-15"
---

# Why Digital Pacts Work

> Collective action solves the coordination trap for parents delaying smartphones.

## Draft Content
When families coordinate together, peer pressure drops sharply.

---

## Timeline
- **2026-08-15** | [Draft] — First draft started.
""",
            )

            write_entity(
                directory,
                "sources/miur-school-registry-2026-08-15.md",
                """---
type: source
id: miur-school-registry-2026-08-15
title: MIUR School Registry 2026
aliases: []
status: active
tags: [source, pavia]
relations:
  - target: "schools/ic-corso-cavour-pavia"
    type: "reference-for"
source_type: csv-import
acquired_at: "2026-08-15"
updated_at: "2026-08-15"
---

# MIUR School Registry 2026

> Official Italian school directory snapshot for Pavia province.

---

## Timeline
- **2026-08-15** | [Import] — Saved registry extract.
""",
            )

            write_entity(
                directory,
                "partnerships/comune-di-pavia.md",
                """---
type: partnership
id: comune-di-pavia
title: Comune di Pavia
aliases: ["Municipality of Pavia"]
status: active
tags: [pavia, public-sector]
relations:
  - target: "events/2026/2026-10-20-pavia-digital-day"
    type: "patron"
updated_at: "2026-08-15"
---

# Comune di Pavia

> Municipal patronage supporting Pavia Digital Day and school workshops.

---

## Timeline
- **2026-08-15** | [Agreement] — Confirmed civic patronage.
""",
            )

            lint_res = run_lint(directory, silent=True)
            self.assertEqual(lint_res["errors"], [])
            self.assertEqual(lint_res["warnings"], [])
            self.assertEqual(lint_res["entityCount"], 12)

            idx_res = build_index(directory, silent=True)
            self.assertEqual(idx_res["totalCount"], 12)
            self.assertEqual(idx_res["aliasCollisions"], [])

            with open(os.path.join(directory, "index.md"), "r", encoding="utf-8") as fh:
                index_md = fh.read()
            self.assertIn("## Local Partnerships (`partnerships/`)", index_md)

            graph_res = build_graph(directory, silent=True)
            stats_res = run_stats(directory, silent=True)
            self.assertEqual(stats_res["activeEntities"], 12)
            self.assertEqual(stats_res["uniqueEdges"], len(graph_res["edges"]))
            self.assertEqual(stats_res["typedEdges"], len(graph_res["edges"]))
            self.assertEqual(stats_res["orphanCount"], 0)

            mario_backlinks = run_query(directory, {"backlinks": "+393331234567"})
            self.assertTrue(mario_backlinks["found"])
            self.assertTrue(mario_backlinks["fromCache"])
            mario_rel_types = sorted(
                rt for b in mario_backlinks["backlinks"] for rt in b["relTypes"]
            )
            self.assertEqual(
                mario_rel_types,
                ["lead-investor", "participant", "principal", "speaker"],
            )

            meeting_truth = run_query(directory, {"truth": "2026-08-15-pavia-kickoff"})
            self.assertTrue(meeting_truth["found"])
            self.assertIn("Aligned school calendar", meeting_truth["compiledTruth"])
            self.assertNotIn(
                "espresso-machine-calibration-99", meeting_truth["compiledTruth"]
            )
            self.assertEqual(meeting_truth["timelineEventCount"], 1)

            self.assertEqual(
                len(
                    run_query(directory, {"search": "espresso-machine-calibration-99"})[
                        "results"
                    ]
                ),
                0,
            )
            self.assertEqual(
                len(
                    run_query(
                        directory,
                        {
                            "search": "espresso-machine-calibration-99",
                            "scope": "all",
                            "domain": "meetings",
                        },
                    )["results"]
                ),
                1,
            )
            self.assertEqual(
                len(
                    run_query(
                        directory, {"search": "smartphone", "tag": "digital-wellbeing"}
                    )["results"]
                ),
                2,
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_enrichment_corrections_cache_invalidation_and_open_threads(self) -> None:
        directory = create_clean_wiki()
        try:
            person_path = write_entity(
                directory,
                "people/luca-verdi.md",
                """---
type: person
id: luca-verdi
title: Luca Verdi
aliases: ["@lverdi"]
status: active
tags: [founders]
relations:
  - target: "companies/alpha-labs"
    type: "employee"
role: Engineer
emails: ["luca@alpha.example.com"]
phones: ["+39 331 000 1111"]
updated_at: "2026-08-10"
---

# Luca Verdi

> Software engineer at Alpha Labs.

## State
- **Role:** Engineer — inferred: [LinkedIn snippet], confidence: low

## Open Threads
- Verify actual title at Alpha Labs.

---

## Timeline
- **2026-08-10** | [Initial Capture] — Created basic profile.
""",
            )
            write_entity(
                directory,
                "companies/alpha-labs.md",
                """---
type: company
id: alpha-labs
title: Alpha Labs
aliases: ["Alpha"]
status: active
tags: [ai]
relations: []
stage: Seed
industry: AI Tooling
updated_at: "2026-08-10"
---

# Alpha Labs

> AI tooling startup.

---

## Timeline
- **2026-08-10** | [Init] — Created.
""",
            )

            build_index(directory, silent=True)
            build_graph(directory, silent=True)
            self.assertEqual(
                len(run_query(directory, {"openThreads": True})["results"]), 1
            )
            self.assertTrue(
                run_query(directory, {"neighbors": "luca-verdi"})["fromCache"]
            )

            prev_mtime = os.stat(person_path).st_mtime
            write_entity(
                directory,
                "people/luca-verdi.md",
                """---
type: person
id: luca-verdi
title: Luca Verdi
aliases: ["@lverdi", "LV"]
status: active
tags: [founders]
relations:
  - target: "companies/alpha-labs"
    type: "co-founder"
role: Co-Founder & CTO
emails: ["luca@alpha.example.com", "luca.verdi@personal.example.com"]
phones: ["+39 331 000 1111", "+39 331 222 3333"]
updated_at: "2026-08-18"
---

# Luca Verdi

> Co-Founder & CTO of Alpha Labs.

## State
- **Role:** Co-Founder & CTO — observed: [User Correction, 2026-08-18], confidence: high

## Open Threads

---

## Timeline
- **2026-08-18** | [User Correction] — Corrected role from "Engineer" to "Co-Founder & CTO" and added secondary contact details.
- **2026-08-10** | [Initial Capture] — Created basic profile.
""",
            )
            os.utime(person_path, (prev_mtime + 5, prev_mtime + 5))

            live_neighbors = run_query(directory, {"neighbors": "luca-verdi"})
            self.assertFalse(live_neighbors["fromCache"])
            self.assertEqual(live_neighbors["outbound"][0]["relTypes"], ["co-founder"])

            build_index(directory, silent=True)
            build_graph(directory, silent=True)

            self.assertTrue(
                run_query(directory, {"neighbors": "luca-verdi"})["fromCache"]
            )
            self.assertEqual(
                len(run_query(directory, {"openThreads": True})["results"]), 0
            )
            self.assertEqual(
                run_query(directory, {"lookup": "+393312223333"})["results"][0]["path"],
                "people/luca-verdi.md",
            )
            self.assertEqual(
                run_query(directory, {"lookup": "luca.verdi@personal.example.com"})[
                    "results"
                ][0]["path"],
                "people/luca-verdi.md",
            )

            truth = run_query(directory, {"truth": "luca-verdi"})
            self.assertIn("Co-Founder & CTO", truth["compiledTruth"])
            self.assertEqual(truth["timelineEventCount"], 2)

            lint_res = run_lint(directory, silent=True)
            self.assertEqual(lint_res["errors"], [])
            self.assertEqual(lint_res["warnings"], [])
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_inbox_triage_and_idea_to_project_graduation(self) -> None:
        directory = create_clean_wiki()
        try:
            write_entity(
                directory,
                "people/elena-neri.md",
                """---
type: person
id: elena-neri
title: Elena Neri
aliases: []
status: active
tags: [builders]
relations: []
updated_at: "2026-08-15"
---

# Elena Neri

> Product builder.

---

## Timeline
- **2026-08-15** | [Init] — Created.
""",
            )

            inbox_file = write_entity(
                directory,
                "inbox/ai-tutor-capture.md",
                """---
type: inbox
id: ai-tutor-capture
title: AI Tutor Capture
aliases: []
status: draft
tags: [inbox]
relations: []
updated_at: "2026-08-15"
---

# AI Tutor Capture

> Fleeting idea for a local math tutor.

---

## Timeline
- **2026-08-15** | [Quick Capture] — Captured note.
""",
            )
            lint_with_inbox = run_lint(directory, silent=True)
            self.assertEqual(lint_with_inbox["errors"], [])
            self.assertTrue(
                any("waiting in inbox/" in w for w in lint_with_inbox["warnings"])
            )
            self.assertEqual(run_stats(directory, silent=True)["inboxBacklog"], 1)

            os.unlink(inbox_file)
            idea_file = write_entity(
                directory,
                "ideas/ai-tutor.md",
                """---
type: idea
id: ai-tutor
title: AI Tutor
aliases: ["Math Tutor"]
status: draft
tags: [education, ai]
relations: []
target_domain: EdTech
updated_at: "2026-08-16"
---

# AI Tutor

> Local-first math tutor for middle school students.

---

## Timeline
- **2026-08-16** | [Triage] — Moved from inbox/ to ideas/.
""",
            )
            meeting_path = write_entity(
                directory,
                "meetings/2026/2026-08-16-idea-review.md",
                """---
type: meeting
id: 2026-08-16-idea-review
title: Idea Review
aliases: []
status: closed
tags: [review]
relations:
  - target: "ideas/ai-tutor"
    type: "discussed"
date: "2026-08-16"
participants:
  - "people/elena-neri"
updated_at: "2026-08-16"
---

# Idea Review

> Reviewed [AI Tutor](../../ideas/ai-tutor.md).

---

## Timeline
- **2026-08-16** | [Meeting] — Discussed AI Tutor.
""",
            )
            self.assertEqual(run_lint(directory, silent=True)["errors"], [])
            self.assertEqual(run_stats(directory, silent=True)["inboxBacklog"], 0)

            os.unlink(idea_file)
            write_entity(
                directory,
                "projects/ai-tutor.md",
                """---
type: project
id: ai-tutor
title: AI Tutor
aliases: ["Math Tutor"]
status: in-progress
tags: [education, ai]
relations: []
owner: "people/elena-neri"
updated_at: "2026-08-17"
---

# AI Tutor

> Local-first math tutor actively under development.

---

## Timeline
- **2026-08-17** | [Graduation] — Graduated from ideas/ai-tutor.md to projects/ai-tutor.md.
- **2026-08-16** | [Triage] — Moved from inbox/ to ideas/.
""",
            )
            with open(meeting_path, "r", encoding="utf-8") as fh:
                updated_meeting = (
                    fh.read()
                    .replace("ideas/ai-tutor", "projects/ai-tutor")
                    .replace("../../ideas/ai-tutor.md", "../../projects/ai-tutor.md")
                )
            with open(meeting_path, "w", encoding="utf-8") as fh:
                fh.write(updated_meeting)

            build_index(directory, silent=True)
            build_graph(directory, silent=True)
            post_lint = run_lint(directory, silent=True)
            self.assertEqual(post_lint["errors"], [])
            self.assertEqual(post_lint["warnings"], [])

            self.assertEqual(
                run_query(directory, {"lookup": "Math Tutor"})["results"][0]["path"],
                "projects/ai-tutor.md",
            )
            backlinks = run_query(directory, {"backlinks": "projects/ai-tutor"})
            self.assertEqual(len(backlinks["backlinks"]), 1)
            self.assertEqual(
                backlinks["backlinks"][0]["source"],
                "meetings/2026/2026-08-16-idea-review.md",
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_split_brain_duplicate_entity_merge(self) -> None:
        directory = create_clean_wiki()
        try:
            write_entity(
                directory,
                "people/giulia-conti.md",
                """---
type: person
id: giulia-conti
title: Giulia Conti
aliases: ["@gconti"]
status: active
tags: [education]
relations: []
emails: ["giulia.conti@scuola.it"]
phones: ["+39 320 111 2222"]
updated_at: "2026-08-10"
---

# Giulia Conti

> Canonical profile.

---

## Timeline
- **2026-08-10** | [Init] — Initial profile.
""",
            )
            dup_path = write_entity(
                directory,
                "people/g-conti.md",
                """---
type: person
id: g-conti
title: G. Conti
aliases: ["Prof. Conti"]
status: active
tags: [pavia]
relations: []
emails: ["g.conti@personal.it"]
phones: ["+39 320 999 8888"]
updated_at: "2026-08-12"
---

# G. Conti

> Duplicate entry created from business card.

---

## Timeline
- **2026-08-12** | [Card] — Scanned business card.
""",
            )
            old_raw = os.path.join(directory, "people", ".raw", "g-conti-vcard.json")
            with open(old_raw, "w", encoding="utf-8") as fh:
                fh.write('{"fn":"G. Conti"}')

            school_path = write_entity(
                directory,
                "schools/liceo-tosi-pavia.md",
                """---
type: school
id: liceo-tosi-pavia
title: Liceo Tosi Pavia
aliases: []
status: active
tags: [school]
city: "Pavia"
principal: "people/g-conti"
relations: []
updated_at: "2026-08-12"
---

# Liceo Tosi Pavia

> Principal: [G. Conti](../people/g-conti.md).

---

## Timeline
- **2026-08-12** | [Init] — Added school.
""",
            )
            meeting_path = write_entity(
                directory,
                "meetings/2026/2026-08-12-school-visit.md",
                """---
type: meeting
id: 2026-08-12-school-visit
title: School Visit
aliases: []
status: closed
tags: [visit]
relations: []
date: "2026-08-12"
participants:
  - "people/g-conti"
updated_at: "2026-08-12"
---

# School Visit

> Met [G. Conti](../../people/g-conti.md).

---

## Timeline
- **2026-08-12** | [Meeting] — Visited school.
""",
            )

            write_entity(
                directory,
                "people/giulia-conti.md",
                """---
type: person
id: giulia-conti
title: Giulia Conti
aliases: ["@gconti", "g-conti", "G. Conti", "Prof. Conti"]
status: active
tags: [education, pavia]
relations: []
emails: ["giulia.conti@scuola.it", "g.conti@personal.it"]
phones: ["+39 320 111 2222", "+39 320 999 8888"]
updated_at: "2026-08-15"
---

# Giulia Conti

> Canonical profile merged with business card record.

---

## Timeline
- **2026-08-15** | [Dedup Merge] — Merged duplicate `people/g-conti.md` into this canonical page.
- **2026-08-12** | [Card] — Scanned business card.
- **2026-08-10** | [Init] — Initial profile.
""",
            )
            os.rename(
                old_raw,
                os.path.join(directory, "people", ".raw", "giulia-conti-vcard.json"),
            )

            for ref_file in (school_path, meeting_path):
                with open(ref_file, "r", encoding="utf-8") as fh:
                    nxt = (
                        fh.read()
                        .replace("people/g-conti.md", "people/giulia-conti.md")
                        .replace("people/g-conti", "people/giulia-conti")
                    )
                with open(ref_file, "w", encoding="utf-8") as fh:
                    fh.write(nxt)

            os.unlink(dup_path)
            write_entity(
                directory,
                "archive/g-conti.md",
                """---
type: person
id: g-conti
title: G. Conti
aliases: []
status: archived
tags: [archived]
relations: []
updated_at: "2026-08-15"
---

# G. Conti

> Merged into [Giulia Conti](../people/giulia-conti.md).

---

## Timeline
- **2026-08-15** | [Archive] — Absorbed into `people/giulia-conti.md`.
- **2026-08-12** | [Card] — Scanned business card.
""",
            )

            build_index(directory, silent=True)
            build_graph(directory, silent=True)
            lint_res = run_lint(directory, silent=True)
            self.assertEqual(lint_res["errors"], [])
            self.assertEqual(lint_res["warnings"], [])

            self.assertTrue(
                os.path.exists(os.path.join(directory, "archive", "g-conti.md"))
            )
            self.assertEqual(
                run_query(directory, {"lookup": "Prof. Conti"})["results"][0]["path"],
                "people/giulia-conti.md",
            )
            self.assertEqual(
                run_query(directory, {"lookup": "g.conti@personal.it"})["results"][0][
                    "path"
                ],
                "people/giulia-conti.md",
            )
            self.assertEqual(
                len(run_query(directory, {"backlinks": "people/giulia-conti"})["backlinks"]),
                2,
            )
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_scales_to_150_entities_and_exercises_real_cli_subprocesses(self) -> None:
        directory = create_clean_wiki()
        try:
            for c in range(1, 11):
                write_entity(
                    directory,
                    f"companies/org-{c}.md",
                    f'---\ntype: company\nid: org-{c}\ntitle: Organization {c}\n'
                    f'aliases: ["Org {c}"]\nstatus: active\ntags: [org, cohort-{c % 3}]\n'
                    f'relations: []\nstage: Series A\nindustry: Software\n'
                    f'updated_at: "2026-08-15"\n---\n# Organization {c}\n\n'
                    f'> Software company number {c}.\n\n---\n\n## Timeline\n'
                    '- **2026-08-15** | [Init] — Created.\n',
                )
            for p in range(1, 51):
                org_id = ((p - 1) % 10) + 1
                threads_block = (
                    "## Open Threads\n- Follow up on Q4 deliverables.\n\n"
                    if p <= 3
                    else ""
                )
                write_entity(
                    directory,
                    f"people/person-{p}.md",
                    f'---\ntype: person\nid: person-{p}\ntitle: Person {p}\n'
                    f'aliases: ["@person{p}"]\nstatus: active\n'
                    f'tags: [team, cohort-{org_id % 3}]\nrelations:\n'
                    f'  - target: "companies/org-{org_id}"\n    type: "member"\n'
                    f'emails: ["person{p}@org{org_id}.example.com"]\n'
                    f'phones: ["+1 555 {1000 + p}"]\nupdated_at: "2026-08-15"\n---\n'
                    f'# Person {p}\n\n> Member of Organization {org_id}.\n\n'
                    f'{threads_block}---\n\n## Timeline\n'
                    '- **2026-08-15** | [Init] — Onboarded.\n',
                )
            for pr in range(1, 21):
                owner_id = ((pr - 1) % 50) + 1
                write_entity(
                    directory,
                    f"projects/proj-{pr}.md",
                    f'---\ntype: project\nid: proj-{pr}\ntitle: Project {pr}\n'
                    'aliases: []\nstatus: in-progress\ntags: [build]\nrelations: []\n'
                    f'owner: "people/person-{owner_id}"\nupdated_at: "2026-08-15"\n---\n'
                    f'# Project {pr}\n\n> Active build {pr}.\n\n---\n\n## Timeline\n'
                    '- **2026-08-15** | [Init] — Started.\n',
                )
            for m in range(1, 41):
                year = "2025" if m <= 15 else "2026"
                day = f"{((m - 1) % 28) + 1:02d}"
                p1 = ((m - 1) % 50) + 1
                p2 = (m % 50) + 1
                write_entity(
                    directory,
                    f"meetings/{year}/{year}-06-{day}-sync-{m}.md",
                    f'---\ntype: meeting\nid: {year}-06-{day}-sync-{m}\n'
                    f'title: Sync {m}\naliases: []\nstatus: closed\ntags: [sync]\n'
                    f'relations: []\ndate: "{year}-06-{day}"\nparticipants:\n'
                    f'  - "people/person-{p1}"\n  - "people/person-{p2}"\n'
                    f'updated_at: "{year}-06-{day}"\n---\n# Sync {m}\n\n'
                    f'> Sync notes {m} covering scalability milestone.\n\n'
                    f'## Attendees\n- [Person {p1}](../../people/person-{p1}.md)\n\n---\n\n'
                    f'## Timeline\n- **{year}-06-{day}** | [Meeting] — Completed sync {m}.\n\n'
                    f'## Full Transcript / Raw Notes\nRaw transcript noise token-{m}.\n',
                )
            for e in range(1, 21):
                year = "2025" if e <= 8 else "2026"
                day = f"{((e - 1) % 28) + 1:02d}"
                org_id = ((e - 1) % 10) + 1
                write_entity(
                    directory,
                    f"events/{year}/{year}-09-{day}-conf-{e}.md",
                    f'---\ntype: event\nid: {year}-09-{day}-conf-{e}\n'
                    f'title: Conference {e}\naliases: []\nstatus: active\n'
                    'tags: [conference]\nrelations:\n'
                    f'  - target: "companies/org-{org_id}"\n    type: "sponsor"\n'
                    f'start_date: "{year}-09-{day}"\nend_date: "{year}-09-{day}"\n'
                    f'updated_at: "{year}-09-{day}"\n---\n# Conference {e}\n\n'
                    f'> Industry gathering {e}.\n\n---\n\n## Timeline\n'
                    f'- **{year}-09-{day}** | [Event] — Logged.\n',
                )
            for k in range(1, 11):
                write_entity(
                    directory,
                    f"concepts/concept-{k}.md",
                    f'---\ntype: concept\nid: concept-{k}\ntitle: Concept {k}\n'
                    'aliases: []\nstatus: active\ntags: [framework]\nrelations:\n'
                    f'  - target: "projects/proj-{k}"\n    type: "applied-in"\n'
                    f'domain: Architecture\nupdated_at: "2026-08-15"\n---\n'
                    f'# Concept {k}\n\n> Mental model {k}.\n\n---\n\n## Timeline\n'
                    '- **2026-08-15** | [Init] — Documented.\n',
                )

            lint_cli = run_cli("lint.py", [], directory)
            self.assertEqual(lint_cli.returncode, 0, lint_cli.stderr)
            self.assertRegex(lint_cli.stdout, r"Scanned 150 entity file\(s\)")

            index_cli = run_cli("index.py", [], directory)
            self.assertEqual(index_cli.returncode, 0, index_cli.stderr)
            self.assertRegex(
                index_cli.stdout, r"Generated index\.md with 150 indexed entities"
            )

            graph_cli = run_cli("graph.py", [], directory)
            self.assertEqual(graph_cli.returncode, 0, graph_cli.stderr)
            self.assertRegex(graph_cli.stdout, r"capped at --max-nodes 60")

            with open(os.path.join(directory, "graph.json"), "r", encoding="utf-8") as fh:
                graph_json = json.load(fh)
            self.assertEqual(graph_json["stats"]["nodes"], 150)
            self.assertEqual(graph_json["stats"]["orphans"], 0)

            with open(os.path.join(directory, "graph.md"), "r", encoding="utf-8") as fh:
                graph_md = fh.read()
            self.assertRegex(
                graph_md,
                r"showing top 60 most connected hubs out of 150 linked entities",
            )

            stats_cli = run_cli("stats.py", [], directory)
            self.assertEqual(stats_cli.returncode, 0, stats_cli.stderr)
            self.assertRegex(stats_cli.stdout, r"Total Entities\s+: 150 \(150 active\)")
            self.assertRegex(stats_cli.stdout, r"Orphan Entities\s+: 0")

            search_cli = run_cli(
                "query.py",
                [
                    "--search",
                    "scalability milestone",
                    "--domain",
                    "meetings",
                    "--limit",
                    "5",
                    "--json",
                ],
                directory,
            )
            self.assertEqual(search_cli.returncode, 0, search_cli.stderr)
            search_payload = json.loads(search_cli.stdout)
            self.assertEqual(search_payload["totalMatches"], 40)
            self.assertEqual(len(search_payload["results"]), 5)

            backlinks_cli = run_cli(
                "query.py", ["--backlinks", "companies/org-1", "--json"], directory
            )
            self.assertEqual(backlinks_cli.returncode, 0, backlinks_cli.stderr)
            backlinks_payload = json.loads(backlinks_cli.stdout)
            self.assertTrue(backlinks_payload["fromCache"])
            self.assertEqual(len(backlinks_payload["backlinks"]), 7)

            threads_cli = run_cli("query.py", ["--open-threads", "--json"], directory)
            self.assertEqual(threads_cli.returncode, 0, threads_cli.stderr)
            self.assertEqual(len(json.loads(threads_cli.stdout)["results"]), 3)

            write_entity(
                directory,
                "meetings/2026/2026-08-20-broken.md",
                '---\ntype: meeting\nid: 2026-08-20-broken\ntitle: Broken Depth\n'
                'aliases: []\nstatus: closed\ntags: []\nrelations: []\n'
                'date: "2026-08-20"\nupdated_at: "2026-08-20"\n---\n'
                'Wrong depth [Person 1](../people/person-1.md)\n---\n'
                '## Timeline\n- **2026-08-20** | [Init] — Created.\n',
            )
            broken_lint = run_cli("lint.py", [], directory)
            self.assertEqual(broken_lint.returncode, 1)
            self.assertRegex(broken_lint.stderr, r"Broken relative link")

            missing_truth = run_cli(
                "query.py", ["--truth", "does-not-exist", "--json"], directory
            )
            self.assertEqual(missing_truth.returncode, 0)
            self.assertFalse(json.loads(missing_truth.stdout)["found"])
        finally:
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

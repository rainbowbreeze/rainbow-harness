import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { runLint } from '../BRAIN/.scripts/lint.mjs';
import { buildIndex } from '../BRAIN/.scripts/index.mjs';
import { buildGraph } from '../BRAIN/.scripts/graph.mjs';
import { runStats } from '../BRAIN/.scripts/stats.mjs';
import { runQuery } from '../BRAIN/.scripts/query.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCRIPTS_DIR = path.resolve(__dirname, '..', 'BRAIN', '.scripts');

function createCleanWiki() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-wiki-e2e-'));
  for (const sub of [
    'people',
    'people/.raw',
    'companies',
    'companies/.raw',
    'schools',
    'projects',
    'concepts',
    'ideas',
    'meetings/2025',
    'meetings/2026',
    'events/2025',
    'events/2026',
    'deals',
    'writing',
    'sources',
    'inbox',
    'archive',
    '.custom'
  ]) {
    fs.mkdirSync(path.join(dir, sub), { recursive: true });
  }
  fs.writeFileSync(
    path.join(dir, '.version'),
    JSON.stringify(
      {
        version: '2.0.0',
        installed_at: '2026-08-15T00:00:00.000Z',
        upstream: 'rainbowbreeze/rainbow-harness',
        ref: 'main',
        update_channel: 'main',
        schema_version: '2.0.0',
        applied_migrations: [
          '2.0.0-schema-hardening',
          '2.0.0-year-partition-meetings-events'
        ]
      },
      null,
      2
    ) + '\n'
  );
  fs.writeFileSync(path.join(dir, 'log.md'), '# Knowledge Base Event Log\n\n', 'utf-8');
  return dir;
}

function writeEntity(wikiDir, relPath, content) {
  const full = path.join(wikiDir, relPath);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, content, 'utf-8');
  return full;
}

function runCli(scriptName, args, wikiDir) {
  return spawnSync(process.execPath, [path.join(SCRIPTS_DIR, scriptName), ...args], {
    env: { ...process.env, RAINBOW_WIKI_PATH: wikiDir },
    encoding: 'utf-8'
  });
}

describe('End-to-end lifecycle — multi-domain entities, edits, corrections, merges & scale', () => {
  it('handles full multi-domain wiki creation (all domains + custom domain), indexing, graphing, and CLI queries', () => {
    const dir = createCleanWiki();
    try {
      // Custom domain configured in .custom/domains.json
      fs.mkdirSync(path.join(dir, 'partnerships'), { recursive: true });
      fs.writeFileSync(
        path.join(dir, '.custom', 'domains.json'),
        JSON.stringify({
          domains: [{ dir: 'partnerships', title: 'Local Partnerships (`partnerships/`)' }]
        })
      );

      writeEntity(
        dir,
        'people/mario-rossi.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'people/anna-bianchi.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'companies/edutech-lab.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'concepts/patti-digitali-pavesi.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'schools/ic-corso-cavour-pavia.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'projects/digital-handbook.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'deals/edutech-seed-2026.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'meetings/2026/2026-08-15-pavia-kickoff.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'events/2026/2026-10-20-pavia-digital-day.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'writing/why-digital-pacts-work.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'sources/miur-school-registry-2026-08-15.md',
        `---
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
`
      );

      writeEntity(
        dir,
        'partnerships/comune-di-pavia.md',
        `---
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
`
      );

      // Run full pipeline
      const lintRes = runLint(dir, { silent: true });
      assert.deepEqual(lintRes.errors, []);
      assert.deepEqual(lintRes.warnings, []);
      assert.equal(lintRes.entityCount, 12);

      const idxRes = buildIndex(dir, { silent: true });
      assert.equal(idxRes.totalCount, 12);
      assert.deepEqual(idxRes.aliasCollisions, []);

      const indexMd = fs.readFileSync(path.join(dir, 'index.md'), 'utf-8');
      assert.ok(indexMd.includes('## Local Partnerships (`partnerships/`)'));

      const graphRes = buildGraph(dir, { silent: true });
      const statsRes = runStats(dir, { silent: true });
      assert.equal(statsRes.activeEntities, 12);
      assert.equal(statsRes.uniqueEdges, graphRes.edges.length);
      assert.equal(statsRes.typedEdges, graphRes.edges.length);
      assert.equal(statsRes.orphanCount, 0);

      // Verify auto-extracted domain relations appear in backlinks (with cache hit!)
      const marioBacklinks = runQuery(dir, { backlinks: '+393331234567' });
      assert.equal(marioBacklinks.found, true);
      assert.equal(marioBacklinks.fromCache, true);
      const marioRelTypes = marioBacklinks.backlinks.flatMap(b => b.relTypes).sort();
      assert.deepEqual(marioRelTypes, ['lead-investor', 'participant', 'principal', 'speaker']);

      // Verify --truth excludes raw transcript & counts timeline events
      const meetingTruth = runQuery(dir, { truth: '2026-08-15-pavia-kickoff' });
      assert.equal(meetingTruth.found, true);
      assert.ok(meetingTruth.compiledTruth.includes('Aligned school calendar'));
      assert.ok(!meetingTruth.compiledTruth.includes('espresso-machine-calibration-99'));
      assert.equal(meetingTruth.timelineEventCount, 1);

      // Verify --search scope truth vs all
      assert.equal(runQuery(dir, { search: 'espresso-machine-calibration-99' }).results.length, 0);
      assert.equal(
        runQuery(dir, { search: 'espresso-machine-calibration-99', scope: 'all', domain: 'meetings' }).results.length,
        1
      );
      assert.equal(runQuery(dir, { search: 'smartphone', tag: 'digital-wellbeing' }).results.length, 2);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('handles enrichment edits, user fact corrections, cache invalidation, and open-thread resolution', () => {
    const dir = createCleanWiki();
    try {
      const personPath = writeEntity(
        dir,
        'people/luca-verdi.md',
        `---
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
`
      );
      writeEntity(
        dir,
        'companies/alpha-labs.md',
        `---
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
`
      );

      buildIndex(dir, { silent: true });
      buildGraph(dir, { silent: true });
      assert.equal(runQuery(dir, { openThreads: true }).results.length, 1);
      assert.equal(runQuery(dir, { neighbors: 'luca-verdi' }).fromCache, true);

      // Apply user correction + enrichment (updated role, new email, resolved thread, prepended Timeline)
      const prevMtime = fs.statSync(personPath).mtimeMs;
      writeEntity(
        dir,
        'people/luca-verdi.md',
        `---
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
`
      );
      fs.utimesSync(personPath, new Date(prevMtime + 5000), new Date(prevMtime + 5000));

      // Before graph.mjs rebuild: query.mjs detects stale graph.json and returns fresh relation live!
      const liveNeighbors = runQuery(dir, { neighbors: 'luca-verdi' });
      assert.equal(liveNeighbors.fromCache, false);
      assert.deepEqual(liveNeighbors.outbound[0].relTypes, ['co-founder']);

      // Rebuild index + graph -> cache becomes fresh again
      buildIndex(dir, { silent: true });
      buildGraph(dir, { silent: true });

      assert.equal(runQuery(dir, { neighbors: 'luca-verdi' }).fromCache, true);
      assert.equal(runQuery(dir, { openThreads: true }).results.length, 0);
      assert.equal(runQuery(dir, { lookup: '+393312223333' }).results[0].path, 'people/luca-verdi.md');
      assert.equal(runQuery(dir, { lookup: 'luca.verdi@personal.example.com' }).results[0].path, 'people/luca-verdi.md');

      const truth = runQuery(dir, { truth: 'luca-verdi' });
      assert.ok(truth.compiledTruth.includes('Co-Founder & CTO'));
      assert.equal(truth.timelineEventCount, 2);

      const lintRes = runLint(dir, { silent: true });
      assert.deepEqual(lintRes.errors, []);
      assert.deepEqual(lintRes.warnings, []);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('handles inbox triage and idea -> project graduation with inbound reference rewrites', () => {
    const dir = createCleanWiki();
    try {
      writeEntity(
        dir,
        'people/elena-neri.md',
        `---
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
`
      );

      // Step 1: Quick capture into inbox/
      const inboxFile = writeEntity(
        dir,
        'inbox/ai-tutor-capture.md',
        `---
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
`
      );
      const lintWithInbox = runLint(dir, { silent: true });
      assert.deepEqual(lintWithInbox.errors, []);
      assert.ok(lintWithInbox.warnings.some(w => w.includes('waiting in inbox/')));
      assert.equal(runStats(dir, { silent: true }).inboxBacklog, 1);

      // Step 2: Triage inbox -> ideas/ai-tutor.md and reference it from a meeting
      fs.unlinkSync(inboxFile);
      const ideaFile = writeEntity(
        dir,
        'ideas/ai-tutor.md',
        `---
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
`
      );
      writeEntity(
        dir,
        'meetings/2026/2026-08-16-idea-review.md',
        `---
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
`
      );
      assert.deepEqual(runLint(dir, { silent: true }).errors, []);
      assert.equal(runStats(dir, { silent: true }).inboxBacklog, 0);

      // Step 3: Graduate ideas/ai-tutor.md -> projects/ai-tutor.md & rewrite inbound links/relations
      fs.unlinkSync(ideaFile);
      writeEntity(
        dir,
        'projects/ai-tutor.md',
        `---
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
`
      );
      const meetingPath = path.join(dir, 'meetings', '2026', '2026-08-16-idea-review.md');
      const updatedMeeting = fs
        .readFileSync(meetingPath, 'utf-8')
        .replace('ideas/ai-tutor', 'projects/ai-tutor')
        .replace('../../ideas/ai-tutor.md', '../../projects/ai-tutor.md');
      fs.writeFileSync(meetingPath, updatedMeeting, 'utf-8');

      buildIndex(dir, { silent: true });
      buildGraph(dir, { silent: true });
      const postLint = runLint(dir, { silent: true });
      assert.deepEqual(postLint.errors, []);
      assert.deepEqual(postLint.warnings, []);

      assert.equal(runQuery(dir, { lookup: 'Math Tutor' }).results[0].path, 'projects/ai-tutor.md');
      const backlinks = runQuery(dir, { backlinks: 'projects/ai-tutor' });
      assert.equal(backlinks.backlinks.length, 1);
      assert.equal(backlinks.backlinks[0].source, 'meetings/2026/2026-08-16-idea-review.md');
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('handles split-brain duplicate entity merge (preserving archived duplicate, .raw sidecar & all inbound refs)', () => {
    const dir = createCleanWiki();
    try {
      // Survivor + duplicate + sidecar + 3 referencing entities (school principal, meeting participant, project relation)
      writeEntity(
        dir,
        'people/giulia-conti.md',
        `---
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
`
      );
      const dupPath = writeEntity(
        dir,
        'people/g-conti.md',
        `---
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
`
      );
      const oldRaw = path.join(dir, 'people', '.raw', 'g-conti-vcard.json');
      fs.writeFileSync(oldRaw, '{"fn":"G. Conti"}');

      const schoolPath = writeEntity(
        dir,
        'schools/liceo-tosi-pavia.md',
        `---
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
`
      );
      const meetingPath = writeEntity(
        dir,
        'meetings/2026/2026-08-12-school-visit.md',
        `---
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
`
      );

      // Execute merge protocol (never delete -> move duplicate to archive/)
      writeEntity(
        dir,
        'people/giulia-conti.md',
        `---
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
- **2026-08-15** | [Dedup Merge] — Merged duplicate \`people/g-conti.md\` into this canonical page.
- **2026-08-12** | [Card] — Scanned business card.
- **2026-08-10** | [Init] — Initial profile.
`
      );
      fs.renameSync(oldRaw, path.join(dir, 'people', '.raw', 'giulia-conti-vcard.json'));

      for (const refFile of [schoolPath, meetingPath]) {
        const next = fs
          .readFileSync(refFile, 'utf-8')
          .replaceAll('people/g-conti.md', 'people/giulia-conti.md')
          .replaceAll('people/g-conti', 'people/giulia-conti');
        fs.writeFileSync(refFile, next, 'utf-8');
      }

      fs.unlinkSync(dupPath);
      writeEntity(
        dir,
        'archive/g-conti.md',
        `---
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
- **2026-08-15** | [Archive] — Absorbed into \`people/giulia-conti.md\`.
- **2026-08-12** | [Card] — Scanned business card.
`
      );

      buildIndex(dir, { silent: true });
      buildGraph(dir, { silent: true });
      const lintRes = runLint(dir, { silent: true });
      assert.deepEqual(lintRes.errors, []);
      assert.deepEqual(lintRes.warnings, []);

      // Archived duplicate preserved on disk, lookup resolves to survivor, backlinks consolidated
      assert.equal(fs.existsSync(path.join(dir, 'archive', 'g-conti.md')), true);
      assert.equal(runQuery(dir, { lookup: 'Prof. Conti' }).results[0].path, 'people/giulia-conti.md');
      assert.equal(runQuery(dir, { lookup: 'g.conti@personal.it' }).results[0].path, 'people/giulia-conti.md');
      assert.equal(runQuery(dir, { backlinks: 'people/giulia-conti' }).backlinks.length, 2);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('scales cleanly to 150 interconnected entities and exercises real CLI subprocess I/O', () => {
    const dir = createCleanWiki();
    try {
      // 10 companies, 50 people, 20 projects, 40 meetings (2025 & 2026), 20 events (2025 & 2026), 10 concepts = 150 entities
      for (let c = 1; c <= 10; c++) {
        writeEntity(
          dir,
          `companies/org-${c}.md`,
          `---\ntype: company\nid: org-${c}\ntitle: Organization ${c}\naliases: ["Org ${c}"]\nstatus: active\ntags: [org, cohort-${c % 3}]\nrelations: []\nstage: Series A\nindustry: Software\nupdated_at: "2026-08-15"\n---\n# Organization ${c}\n\n> Software company number ${c}.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
        );
      }
      for (let p = 1; p <= 50; p++) {
        const orgId = ((p - 1) % 10) + 1;
        writeEntity(
          dir,
          `people/person-${p}.md`,
          `---\ntype: person\nid: person-${p}\ntitle: Person ${p}\naliases: ["@person${p}"]\nstatus: active\ntags: [team, cohort-${orgId % 3}]\nrelations:\n  - target: "companies/org-${orgId}"\n    type: "member"\nemails: ["person${p}@org${orgId}.example.com"]\nphones: ["+1 555 ${String(1000 + p)}"]\nupdated_at: "2026-08-15"\n---\n# Person ${p}\n\n> Member of Organization ${orgId}.\n\n${p <= 3 ? '## Open Threads\n- Follow up on Q4 deliverables.\n\n' : ''}---\n\n## Timeline\n- **2026-08-15** | [Init] — Onboarded.\n`
        );
      }
      for (let pr = 1; pr <= 20; pr++) {
        const ownerId = ((pr - 1) % 50) + 1;
        writeEntity(
          dir,
          `projects/proj-${pr}.md`,
          `---\ntype: project\nid: proj-${pr}\ntitle: Project ${pr}\naliases: []\nstatus: in-progress\ntags: [build]\nrelations: []\nowner: "people/person-${ownerId}"\nupdated_at: "2026-08-15"\n---\n# Project ${pr}\n\n> Active build ${pr}.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Started.\n`
        );
      }
      for (let m = 1; m <= 40; m++) {
        const year = m <= 15 ? '2025' : '2026';
        const day = String(((m - 1) % 28) + 1).padStart(2, '0');
        const p1 = ((m - 1) % 50) + 1;
        const p2 = (m % 50) + 1;
        writeEntity(
          dir,
          `meetings/${year}/${year}-06-${day}-sync-${m}.md`,
          `---\ntype: meeting\nid: ${year}-06-${day}-sync-${m}\ntitle: Sync ${m}\naliases: []\nstatus: closed\ntags: [sync]\nrelations: []\ndate: "${year}-06-${day}"\nparticipants:\n  - "people/person-${p1}"\n  - "people/person-${p2}"\nupdated_at: "${year}-06-${day}"\n---\n# Sync ${m}\n\n> Sync notes ${m} covering scalability milestone.\n\n## Attendees\n- [Person ${p1}](../../people/person-${p1}.md)\n\n---\n\n## Timeline\n- **${year}-06-${day}** | [Meeting] — Completed sync ${m}.\n\n## Full Transcript / Raw Notes\nRaw transcript noise token-${m}.\n`
        );
      }
      for (let e = 1; e <= 20; e++) {
        const year = e <= 8 ? '2025' : '2026';
        const day = String(((e - 1) % 28) + 1).padStart(2, '0');
        const orgId = ((e - 1) % 10) + 1;
        writeEntity(
          dir,
          `events/${year}/${year}-09-${day}-conf-${e}.md`,
          `---\ntype: event\nid: ${year}-09-${day}-conf-${e}\ntitle: Conference ${e}\naliases: []\nstatus: active\ntags: [conference]\nrelations:\n  - target: "companies/org-${orgId}"\n    type: "sponsor"\nstart_date: "${year}-09-${day}"\nend_date: "${year}-09-${day}"\nupdated_at: "${year}-09-${day}"\n---\n# Conference ${e}\n\n> Industry gathering ${e}.\n\n---\n\n## Timeline\n- **${year}-09-${day}** | [Event] — Logged.\n`
        );
      }
      for (let k = 1; k <= 10; k++) {
        writeEntity(
          dir,
          `concepts/concept-${k}.md`,
          `---\ntype: concept\nid: concept-${k}\ntitle: Concept ${k}\naliases: []\nstatus: active\ntags: [framework]\nrelations:\n  - target: "projects/proj-${k}"\n    type: "applied-in"\ndomain: Architecture\nupdated_at: "2026-08-15"\n---\n# Concept ${k}\n\n> Mental model ${k}.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Documented.\n`
        );
      }

      // Execute real CLI subprocesses end-to-end and verify outputs & exit codes
      const lintCli = runCli('lint.mjs', [], dir);
      assert.equal(lintCli.status, 0, lintCli.stderr);
      assert.match(lintCli.stdout, /Scanned 150 entity file\(s\)/);

      const indexCli = runCli('index.mjs', [], dir);
      assert.equal(indexCli.status, 0, indexCli.stderr);
      assert.match(indexCli.stdout, /Generated index\.md with 150 indexed entities/);

      const graphCli = runCli('graph.mjs', [], dir);
      assert.equal(graphCli.status, 0, graphCli.stderr);
      assert.match(graphCli.stdout, /capped at --max-nodes 60/);

      const graphJson = JSON.parse(fs.readFileSync(path.join(dir, 'graph.json'), 'utf-8'));
      assert.equal(graphJson.stats.nodes, 150);
      assert.equal(graphJson.stats.orphans, 0);

      const graphMd = fs.readFileSync(path.join(dir, 'graph.md'), 'utf-8');
      assert.match(graphMd, /showing top 60 most connected hubs out of 150 linked entities/);

      const statsCli = runCli('stats.mjs', [], dir);
      assert.equal(statsCli.status, 0, statsCli.stderr);
      assert.match(statsCli.stdout, /Total Entities\s+: 150 \(150 active\)/);
      assert.match(statsCli.stdout, /Orphan Entities\s+: 0/);

      // CLI JSON query outputs
      const searchCli = runCli(
        'query.mjs',
        ['--search', 'scalability milestone', '--domain', 'meetings', '--limit', '5', '--json'],
        dir
      );
      assert.equal(searchCli.status, 0, searchCli.stderr);
      const searchPayload = JSON.parse(searchCli.stdout);
      assert.equal(searchPayload.totalMatches, 40);
      assert.equal(searchPayload.results.length, 5);

      const backlinksCli = runCli('query.mjs', ['--backlinks', 'companies/org-1', '--json'], dir);
      assert.equal(backlinksCli.status, 0, backlinksCli.stderr);
      const backlinksPayload = JSON.parse(backlinksCli.stdout);
      assert.equal(backlinksPayload.fromCache, true);
      assert.equal(backlinksPayload.backlinks.length, 7); // 5 people + 2 events

      const threadsCli = runCli('query.mjs', ['--open-threads', '--json'], dir);
      assert.equal(threadsCli.status, 0, threadsCli.stderr);
      assert.equal(JSON.parse(threadsCli.stdout).results.length, 3);

      // Negative CLI check: introduce broken link -> lint.mjs exits with code 1
      writeEntity(
        dir,
        'meetings/2026/2026-08-20-broken.md',
        `---\ntype: meeting\nid: 2026-08-20-broken\ntitle: Broken Depth\naliases: []\nstatus: closed\ntags: []\nrelations: []\ndate: "2026-08-20"\nupdated_at: "2026-08-20"\n---\nWrong depth [Person 1](../people/person-1.md)\n---\n## Timeline\n- **2026-08-20** | [Init] — Created.\n`
      );
      const brokenLint = runCli('lint.mjs', [], dir);
      assert.equal(brokenLint.status, 1);
      assert.match(brokenLint.stderr, /Broken relative link/);

      // Graceful not-found handling in query CLI
      const missingTruth = runCli('query.mjs', ['--truth', 'does-not-exist', '--json'], dir);
      assert.equal(missingTruth.status, 0);
      assert.equal(JSON.parse(missingTruth.stdout).found, false);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

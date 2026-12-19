import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

import {
  MIGRATIONS,
  LEGACY_STATUS_MAP,
  selectMigrations,
  runMigrations
} from '../BRAIN/.scripts/migrate.mjs';
import { runLint } from '../BRAIN/.scripts/lint.mjs';

function createLegacyV13Wiki() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-wiki-migrate-'));
  for (const sub of [
    'people',
    'companies',
    'schools',
    'projects',
    'concepts',
    'ideas',
    'meetings',
    'events',
    'deals',
    'writing',
    'sources',
    'inbox',
    'archive',
    '.custom'
  ]) {
    fs.mkdirSync(path.join(dir, sub), { recursive: true });
  }

  // Legacy v1.3.0 .version (no update_channel, no schema_version, no applied_migrations)
  fs.writeFileSync(
    path.join(dir, '.version'),
    JSON.stringify(
      {
        version: '1.3.0',
        installed_at: '2026-08-15T00:00:00.000Z',
        upstream: 'rainbowbreeze/rainbow-harness',
        ref: 'v1.3.0'
      },
      null,
      2
    ) + '\n'
  );

  // Legacy person with duplicated email & formatted phone inside aliases + legacy status "dormant"
  // Also links to flat event & flat meeting in both frontmatter relations and Markdown body!
  fs.writeFileSync(
    path.join(dir, 'people', 'jane-doe.md'),
    `---
type: person
id: jane-doe
title: Jane Doe
aliases: ["J. Doe", "jane@example.com", "+1-555-0199", "@janedoe"]
role: CTO
company: Acme
emails: ["jane@example.com"]
phones: ["+1 555-0199"]
status: dormant
tags: [engineering]
relations:
  - target: "events/2026-10-12-summit"
    type: "speaker"
updated_at: "2026-08-15"
---

# Jane Doe

> Technical leader.

## See Also
- [Tech Summit 2026](../events/2026-10-12-summit.md)
- [Architecture Sync](../meetings/2026-08-13-sync.md)

---

## Timeline
- **2026-08-15** | [Init] — Created.
`
  );

  // Legacy flat event with status: upcoming and depth-1 relative link to Jane
  fs.writeFileSync(
    path.join(dir, 'events', '2026-10-12-summit.md'),
    `---
type: event
id: 2026-10-12-summit
title: Tech Summit 2026
aliases: ["Tech Summit"]
status: upcoming
tags: [conference]
relations:
  - target: "people/jane-doe"
    type: "speaker"
start_date: "2026-10-12"
end_date: "2026-10-14"
updated_at: "2026-08-14"
---

# Tech Summit 2026

> Annual summit.

## Speakers
- [Jane Doe](../people/jane-doe.md)

---

## Timeline
- **2026-08-14** | [Registration] — Registered.
`
  );

  // Legacy idea missing aliases & relations + status: raw
  fs.writeFileSync(
    path.join(dir, 'ideas', 'smart-cache.md'),
    `---
type: idea
id: smart-cache
title: Smart Cache
status: raw
target_domain: DevTools
tags: [perf]
updated_at: "2026-08-13"
---

# Smart Cache

> Fast local caching layer.

---

## Timeline
- **2026-08-13** | [Inception] — Captured idea.
`
  );

  // Legacy meeting missing aliases, status, relations + no ## Timeline below --- (only transcript!)
  fs.writeFileSync(
    path.join(dir, 'meetings', '2026-08-13-sync.md'),
    `---
type: meeting
id: 2026-08-13-sync
title: Architecture Sync
date: "2026-08-13"
participants:
  - "people/jane-doe"
tags: [sync]
updated_at: "2026-08-13"
---

# Architecture Sync

> Reviewed roadmap.

---

## Full Transcript / Raw Notes
\`\`\`text
Jane: Let's ship v2.
\`\`\`
`
  );

  // Legacy writing missing aliases, relations + status: published + no ## Timeline below ---
  fs.writeFileSync(
    path.join(dir, 'writing', 'local-first-notes.md'),
    `---
type: writing
id: local-first-notes
title: Local First Notes
status: published
tags: [essays]
updated_at: "2026-08-13"
---

# Local First Notes

> Why Markdown wins.

---

## Draft Content
Full essay prose preserved verbatim.
`
  );

  // Legacy concept missing status & relations + missing --- divider altogether
  fs.writeFileSync(
    path.join(dir, 'concepts', 'second-brain.md'),
    `---
type: concept
id: second-brain
title: Second Brain
aliases: ["PKM"]
domain: Knowledge Management
tags: [pkm]
updated_at: "2026-08-13"
---

# Second Brain

> Personal knowledge management methodology.
`
  );

  // Legacy school with custom fields, redundant principal relation & legacy status: evaluating
  fs.writeFileSync(
    path.join(dir, 'schools', 'ic-cavour-pavia.md'),
    `---
type: school
id: ic-cavour-pavia
title: IC Cavour Pavia
aliases: ["PVIC82600E"]
status: evaluating
tags: [school, pavia]
city: "Pavia"
addresses:
  - "Via Corso Cavour 25, Pavia"
principal: "people/jane-doe"
patti_digitali_pavesi: true
patti_digitali_subscribed_at: "2024-10-15"
relations:
  - target: "people/jane-doe"
    type: "principal"
updated_at: "2026-08-15"
---

# IC Cavour Pavia

> Comprehensive school in Pavia.

---

## Timeline
- **2026-08-15** | [Init] — Added school.
`
  );

  // Legacy archived page with non-archived status
  fs.writeFileSync(
    path.join(dir, 'archive', 'old-dup.md'),
    `---
type: person
id: old-dup
title: Old Duplicate
aliases: []
status: former
tags: []
relations: []
updated_at: "2026-08-10"
---

# Old Duplicate

---

## Timeline
- **2026-08-10** | [Archive] — Archived.
`
  );

  return dir;
}

describe('migrate.mjs — extensible SemVer migration runner', () => {
  it('selects migrations strictly between fromVersion and toVersion and respects applied_migrations', () => {
    assert.ok(MIGRATIONS.length >= 1);
    assert.equal(LEGACY_STATUS_MAP.upcoming, 'active');
    assert.equal(LEGACY_STATUS_MAP.completed, 'closed');
    assert.equal(LEGACY_STATUS_MAP.raw, 'draft');

    const pendingFrom13 = selectMigrations({ fromVersion: '1.3.0', toVersion: '2.0.0' });
    assert.equal(pendingFrom13.length, 2);
    assert.deepEqual(
      pendingFrom13.map(m => m.id),
      ['2.0.0-schema-hardening', '2.0.0-year-partition-meetings-events']
    );

    const pendingFrom20 = selectMigrations({ fromVersion: '2.0.0', toVersion: '2.0.1' });
    assert.equal(pendingFrom20.length, 0);

    const skippedApplied = selectMigrations({
      fromVersion: '1.3.0',
      toVersion: '2.0.0',
      appliedMigrations: ['2.0.0-schema-hardening', '2.0.0-year-partition-meetings-events']
    });
    assert.equal(skippedApplied.length, 0);

    const forcedAll = selectMigrations({
      fromVersion: '2.0.0',
      toVersion: '2.0.0',
      appliedMigrations: ['2.0.0-schema-hardening', '2.0.0-year-partition-meetings-events'],
      runAll: true
    });
    assert.equal(forcedAll.length, MIGRATIONS.length);
  });

  it('migrates a full legacy v1.3.0 wiki cleanly (dry-run, schema + year-partition, link rewrites, idempotent, 0 lint errors/warnings)', () => {
    const dir = createLegacyV13Wiki();
    try {
      // Before migration, lint.mjs MUST fail with multiple schema + year-partition errors
      const preLint = runLint(dir, { silent: true });
      assert.ok(preLint.errors.length >= 10, `Expected legacy lint errors, got ${preLint.errors.length}`);

      // 1. Dry run previews changes without moving or editing any file
      const beforeMeeting = fs.readFileSync(path.join(dir, 'meetings', '2026-08-13-sync.md'), 'utf-8');
      const dryReport = runMigrations(dir, {
        fromVersion: '1.3.0',
        toVersion: '2.0.0',
        dryRun: true,
        silent: true
      });
      assert.equal(dryReport.executed.length, 2);
      assert.ok(dryReport.totalFilesModified >= 10);
      assert.equal(fs.existsSync(path.join(dir, 'meetings', '2026-08-13-sync.md')), true);
      assert.equal(fs.existsSync(path.join(dir, 'meetings', '2026', '2026-08-13-sync.md')), false);
      assert.equal(
        fs.readFileSync(path.join(dir, 'meetings', '2026-08-13-sync.md'), 'utf-8'),
        beforeMeeting,
        'Dry run must not modify files on disk'
      );

      // 2. Apply migrations (schema hardening + year partitioning + link/relation rewriting)
      const applyReport = runMigrations(dir, {
        fromVersion: '1.3.0',
        toVersion: '2.0.0',
        dryRun: false,
        silent: true
      });
      assert.equal(applyReport.executed.length, 2);
      assert.deepEqual(applyReport.manualReview, []);

      // Verify flat files moved into YYYY/ subfolders
      assert.equal(fs.existsSync(path.join(dir, 'meetings', '2026-08-13-sync.md')), false);
      assert.equal(fs.existsSync(path.join(dir, 'meetings', '2026', '2026-08-13-sync.md')), true);
      assert.equal(fs.existsSync(path.join(dir, 'events', '2026-10-12-summit.md')), false);
      assert.equal(fs.existsSync(path.join(dir, 'events', '2026', '2026-10-12-summit.md')), true);

      // Verify outbound links inside moved event adjusted to ../../
      const migratedEvent = fs.readFileSync(path.join(dir, 'events', '2026', '2026-10-12-summit.md'), 'utf-8');
      assert.ok(migratedEvent.includes('[Jane Doe](../../people/jane-doe.md)'));

      // Verify inbound links & frontmatter relations inside people/jane-doe.md rewritten to YYYY/
      const migratedJane = fs.readFileSync(path.join(dir, 'people', 'jane-doe.md'), 'utf-8');
      assert.ok(migratedJane.includes('target: "events/2026/2026-10-12-summit"'));
      assert.ok(migratedJane.includes('[Tech Summit 2026](../events/2026/2026-10-12-summit.md)'));
      assert.ok(migratedJane.includes('[Architecture Sync](../meetings/2026/2026-08-13-sync.md)'));

      // Verify preserved domain content (transcript, draft prose, school fields + deduplicated relations)
      const migratedMeeting = fs.readFileSync(path.join(dir, 'meetings', '2026', '2026-08-13-sync.md'), 'utf-8');
      assert.ok(migratedMeeting.includes('## Timeline'));
      assert.ok(migratedMeeting.includes("Jane: Let's ship v2."));

      const migratedWriting = fs.readFileSync(path.join(dir, 'writing', 'local-first-notes.md'), 'utf-8');
      assert.ok(migratedWriting.includes('## Timeline'));
      assert.ok(migratedWriting.includes('Full essay prose preserved verbatim.'));

      const migratedSchool = fs.readFileSync(path.join(dir, 'schools', 'ic-cavour-pavia.md'), 'utf-8');
      assert.ok(migratedSchool.includes('patti_digitali_pavesi: true'));
      assert.ok(migratedSchool.includes('Via Corso Cavour 25, Pavia'));
      assert.ok(migratedSchool.includes('status: in-progress'));
      assert.ok(migratedSchool.includes('relations: []'));

      // Verify .version updated with schema_version & both applied_migrations
      const updatedMeta = JSON.parse(fs.readFileSync(path.join(dir, '.version'), 'utf-8'));
      assert.equal(updatedMeta.schema_version, '2.0.0');
      assert.deepEqual(updatedMeta.applied_migrations, [
        '2.0.0-schema-hardening',
        '2.0.0-year-partition-meetings-events'
      ]);

      // Verify log.md recorded canonical MIGRATE entry
      const logContent = fs.readFileSync(path.join(dir, 'log.md'), 'utf-8');
      assert.match(logContent, /\*\*20\d\d-\d\d-\d\d\*\* \| `MIGRATE` \| `\.` — Applied migration\(s\) \[2\.0\.0-schema-hardening, 2\.0\.0-year-partition-meetings-events\]/);

      // 3. Post-migration lint MUST pass with 0 errors and 0 warnings!
      const postLint = runLint(dir, { silent: true });
      assert.deepEqual(postLint.errors, []);
      assert.deepEqual(postLint.warnings, []);

      // 4. Re-running migration is 100% idempotent (0 pending normally, 0 modified even with --all)
      const secondRun = runMigrations(dir, { toVersion: '2.0.0', silent: true });
      assert.equal(secondRun.executed.length, 0);
      assert.equal(secondRun.totalFilesModified, 0);

      const forcedIdempotent = runMigrations(dir, { runAll: true, silent: true });
      assert.equal(forcedIdempotent.totalFilesModified, 0);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('INSTALL_FOR_AGENTS.md Phase 1.2 comparator gracefully falls back if old version.mjs fails to import', () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-wiki-oldver-'));
    try {
      const brokenVersionMjs = path.join(tmp, 'version.mjs');
      fs.writeFileSync(brokenVersionMjs, 'throw new Error("legacy script crash");\n');

      const doc = fs.readFileSync(path.resolve('INSTALL_FOR_AGENTS.md'), 'utf-8');
      const blockMatch = doc.match(/### 1\.2[\s\S]*?VERSION_CMP="\$\("\$JS_RUNTIME" -e '([\s\S]*?)' "\$\{UPSTREAM_VERSION\}"/);
      assert.ok(blockMatch, 'Could not locate resilient Phase 1.2 comparator in INSTALL_FOR_AGENTS.md');

      const proc = spawnSync(
        process.execPath,
        ['-e', blockMatch[1], '2.0.0', '1.3.0', brokenVersionMjs],
        { encoding: 'utf-8' }
      );
      assert.equal(proc.status, 0, proc.stderr);
      assert.equal(proc.stdout.trim(), '1');
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});

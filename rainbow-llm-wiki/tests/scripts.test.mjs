import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { runLint } from '../BRAIN/.scripts/lint.mjs';
import { buildIndex, deriveFallbackSummary } from '../BRAIN/.scripts/index.mjs';
import { buildGraph } from '../BRAIN/.scripts/graph.mjs';
import { runStats } from '../BRAIN/.scripts/stats.mjs';
import { runQuery } from '../BRAIN/.scripts/query.mjs';
import {
  compareSemver,
  resolveCheckRef,
  inspectVersion
} from '../BRAIN/.scripts/version.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..');
const BRAIN_DIR = path.join(REPO_ROOT, 'BRAIN');

function createWikiFixture() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-wiki-test-'));
  for (const sub of [
    'people',
    'people/.raw',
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
  fs.writeFileSync(
    path.join(dir, '.version'),
    JSON.stringify({
      version: '1.3.0',
      installed_at: '2026-08-15T00:00:00.000Z',
      upstream: 'rainbowbreeze/rainbow-harness',
      ref: 'v1.3.0',
      update_channel: 'main'
    })
  );
  return dir;
}

describe('lint.mjs — strict schema, uniqueness, containment & structural checks', () => {
  it('passes with 0 errors on the repository BRAIN/ fixtures', () => {
    const res = runLint(BRAIN_DIR, { silent: true });
    assert.deepEqual(res.errors, []);
  });

  it('enforces all 8 mandatory fields, binding status enum, type-dir match, real dates, and Timeline', () => {
    const dir = createWikiFixture();
    try {
      // Missing aliases/status/tags/relations, invalid date, wrong type, missing Timeline
      fs.writeFileSync(
        path.join(dir, 'people', 'bad-person.md'),
        `---\ntype: company\nid: Bad_Person\ntitle: Bad Person\nstatus: upcoming\nupdated_at: "2026-02-30"\n---\n# Bad\n---\n## Notes\n`
      );
      const res = runLint(dir, { silent: true });
      const joined = res.errors.join('\n');
      assert.match(joined, /"aliases" must be a YAML array/);
      assert.match(joined, /"tags" must be a YAML array/);
      assert.match(joined, /"relations" must be a YAML array/);
      assert.match(joined, /Invalid status "upcoming"/);
      assert.match(joined, /Type "company" does not match directory "people\/"/);
      assert.match(joined, /must be lowercase kebab-case/);
      assert.match(joined, /does not match filename slug/);
      assert.match(joined, /not a valid YYYY-MM-DD calendar date/);
      assert.match(joined, /Missing "## Timeline" heading below/);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('enforces strict uniqueness across id, title, aliases, emails, and normalized phones', () => {
    const dir = createWikiFixture();
    try {
      fs.writeFileSync(
        path.join(dir, 'people', 'alice-smith.md'),
        `---\ntype: person\nid: alice-smith\ntitle: Alice Smith\naliases: ["Ally"]\nstatus: active\ntags: []\nrelations: []\nemails: ["shared@example.com"]\nphones: ["+1-555-0199"]\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      fs.writeFileSync(
        path.join(dir, 'people', 'bob-jones.md'),
        `---\ntype: person\nid: bob-jones\ntitle: Bob Jones\naliases: ["Alice Smith", "shared@example.com"]\nstatus: active\ntags: []\nrelations: []\nemails: ["shared@example.com"]\nphones: ["+1 (555) 0199"]\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      const res = runLint(dir, { silent: true });
      const errText = res.errors.join('\n');
      assert.match(errText, /Duplicate lookup identifier "Alice Smith"/);
      assert.match(errText, /Duplicate lookup identifier "shared@example\.com"/);
      assert.match(errText, /Duplicate lookup identifier "\+1 \(555\) 0199"/);
      assert.ok(res.warnings.some(w => w.includes('duplicates a value already listed in emails/phones')));
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('detects path traversal, self-relations, misplaced root .md files, and orphaned .raw/ sidecars', () => {
    const dir = createWikiFixture();
    try {
      fs.writeFileSync(path.join(dir, 'stray-note.md'), '# Stray\n');
      fs.writeFileSync(path.join(dir, 'people', '.raw', 'ghost-dump.json'), '{}');
      fs.writeFileSync(
        path.join(dir, 'people', 'alice.md'),
        `---\ntype: person\nid: alice\ntitle: Alice\naliases: []\nstatus: active\ntags: []\nrelations:\n  - target: "people/alice"\n    type: "self"\n  - target: "../../etc/passwd"\n    type: "escape"\nupdated_at: "2026-08-15"\n---\n[Escape](../../../etc/passwd)\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      const res = runLint(dir, { silent: true });
      const errText = res.errors.join('\n');
      assert.match(errText, /Misplaced Markdown file in wiki root/);
      assert.match(errText, /Self-referencing relation target/);
      assert.match(errText, /Relation target "\.\.\/\.\.\/etc\/passwd" escapes wiki directory/);
      assert.match(errText, /Relative link "\.\.\/\.\.\/\.\.\/etc\/passwd" escapes wiki directory/);
      assert.ok(res.warnings.some(w => w.includes('Orphaned raw sidecar')));
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('enforces YYYY/ year-partitioning on meetings/ and events/ and validates domain relation fields', () => {
    const dir = createWikiFixture();
    try {
      fs.mkdirSync(path.join(dir, 'events', '2025'), { recursive: true });
      fs.writeFileSync(
        path.join(dir, 'people', 'ada.md'),
        `---\ntype: person\nid: ada\ntitle: Ada\naliases: []\nstatus: active\ntags: []\nrelations: []\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      // Flat meeting -> error
      fs.writeFileSync(
        path.join(dir, 'meetings', '2026-08-13-flat.md'),
        `---\ntype: meeting\nid: 2026-08-13-flat\ntitle: Flat Meeting\naliases: []\nstatus: closed\ntags: []\nrelations: []\ndate: "2026-08-13"\nparticipants: ["people/ghost-person"]\nupdated_at: "2026-08-13"\n---\n---\n## Timeline\n- **2026-08-13** | [Init] — Created.\n`
      );
      // Mismatched folder year (2025 folder for 2026 event) -> warning
      fs.writeFileSync(
        path.join(dir, 'events', '2025', '2026-10-12-mismatch.md'),
        `---\ntype: event\nid: 2026-10-12-mismatch\ntitle: Year Mismatch\naliases: []\nstatus: active\ntags: []\nrelations: []\nstart_date: "2026-10-12"\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      // Redundant relation duplicating owner domain field -> warning
      fs.writeFileSync(
        path.join(dir, 'projects', 'dup-rel.md'),
        `---\ntype: project\nid: dup-rel\ntitle: Dup Rel\naliases: []\nstatus: active\ntags: []\nowner: "people/ada"\nrelations:\n  - target: "people/ada"\n    type: "lead"\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );

      const res = runLint(dir, { silent: true });
      const errText = res.errors.join('\n');
      const warnText = res.warnings.join('\n');
      assert.match(errText, /requires year-partitioned path "meetings\/YYYY\/<slug>\.md"/);
      assert.match(errText, /Unresolved target in field "participants": "people\/ghost-person"/);
      assert.match(warnText, /Folder year "2025" does not match entity date year "2026"/);
      assert.match(warnText, /duplicates a target already declared in a domain field/);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe('index.mjs, graph.mjs, stats.mjs & query.mjs — unified model & CLI queries', () => {
  it('generates sorted aliases.json (__proto__-safe), domain fallbacks, unified edges, and CLI query outputs', () => {
    const dir = createWikiFixture();
    try {
      fs.mkdirSync(path.join(dir, 'long-custom-domain-name'), { recursive: true });
      fs.writeFileSync(
        path.join(dir, 'people', 'ada-lovelace.md'),
        `---\ntype: person\nid: ada-lovelace\ntitle: "Ada [Lead] Lovelace"\naliases: ["__proto__", "Countess"]\nstatus: active\ntags: [ai, computing]\nrelations:\n  - target: "companies/acme"\n    type: "founder"\nemails: ["ada@example.com"]\nphones: ["+44 20 7946 0991"]\nupdated_at: "2026-08-15"\n---\n# Ada\n\n> Visionary architect.\n\n## Notes\n- **2020-01-01** | Not a timeline item\n\n## Open Threads\n- Finish algorithm notes\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      fs.writeFileSync(
        path.join(dir, 'companies', 'acme.md'),
        `---\ntype: company\nid: acme\ntitle: Acme Corp\naliases: []\nstatus: active\ntags: [ai]\nrelations: []\nstage: Series A\nindustry: DevTools\nupdated_at: "2026-08-15"\n---\n# Acme\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      fs.writeFileSync(
        path.join(dir, 'long-custom-domain-name', 'solo-item.md'),
        `---\ntype: custom\nid: solo-item\ntitle: Solo Item\naliases: []\nstatus: draft\ntags: []\nrelations: []\nupdated_at: "2026-08-15"\n---\n# Solo\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );

      const idx = buildIndex(dir, { silent: true });
      assert.equal(idx.totalCount, 3);
      assert.equal(idx.aliasesMap['__proto__'], 'people/ada-lovelace.md');
      const indexMd = fs.readFileSync(path.join(dir, 'index.md'), 'utf-8');
      assert.ok(indexMd.includes('Ada \\[Lead\\] Lovelace'));
      assert.ok(indexMd.includes('Series A — DevTools'));
      assert.ok(indexMd.includes('*No archived entries.*'));

      const aliasesRaw = fs.readFileSync(path.join(dir, 'aliases.json'), 'utf-8');
      assert.ok(aliasesRaw.endsWith('\n'));
      const keys = Object.keys(JSON.parse(aliasesRaw));
      assert.deepEqual(keys, [...keys].sort((a, b) => a.localeCompare(b)));

      const graph = buildGraph(dir, { silent: true });
      const stats = runStats(dir, { silent: true });
      assert.equal(stats.activeEntities, graph.nodes.size);
      assert.equal(stats.uniqueEdges, graph.edges.length);
      assert.equal(stats.typedEdges, graph.typedEdgeCount);
      assert.equal(stats.orphanCount, graph.orphans.length);
      assert.equal(stats.orphanCount, 1);
      // Must count only the 3 real timeline entries, NOT the 2020-01-01 bullet above ---
      assert.equal(stats.totalTimelineEntries, 3);

      // Query CLI checks
      const phoneLookup = runQuery(dir, { lookup: '+442079460991' });
      assert.equal(phoneLookup.results.length, 1);
      assert.equal(phoneLookup.results[0].path, 'people/ada-lovelace.md');

      const backlinks = runQuery(dir, { backlinks: 'acme' });
      assert.equal(backlinks.found, true);
      assert.equal(backlinks.backlinks.length, 1);
      assert.equal(backlinks.backlinks[0].source, 'people/ada-lovelace.md');
      assert.deepEqual(backlinks.backlinks[0].relTypes, ['founder']);

      const neighbors = runQuery(dir, { neighbors: 'people/ada-lovelace' });
      assert.equal(neighbors.outbound.length, 1);
      assert.equal(neighbors.outbound[0].path, 'companies/acme.md');

      const threads = runQuery(dir, { openThreads: true });
      assert.equal(threads.results.length, 1);
      assert.deepEqual(threads.results[0].items, ['Finish algorithm notes']);

      const tagged = runQuery(dir, { tag: 'AI' });
      assert.equal(tagged.results.length, 2);

      const orphans = runQuery(dir, { orphans: true });
      assert.equal(orphans.results.length, 1);
      assert.equal(orphans.results[0].path, 'long-custom-domain-name/solo-item.md');

      assert.equal(
        deriveFallbackSummary({ type: 'school', city: 'Pavia', class_levels: ['elementary'] }),
        'School in Pavia (elementary)'
      );
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it('generates graph.json + bounded graph.md (--max-nodes), reuses fresh cache in query.mjs, and supports --truth and --search', () => {
    const dir = createWikiFixture();
    try {
      // Hub company + 4 linked entities (5 connected nodes total -> test maxNodes: 3 truncation)
      fs.writeFileSync(
        path.join(dir, 'companies', 'hub-corp.md'),
        `---\ntype: company\nid: hub-corp\ntitle: Hub Corp\naliases: []\nstatus: active\ntags: [core]\nrelations: []\nupdated_at: "2026-08-15"\n---\n# Hub Corp\n\n> Central organization.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      for (const n of [1, 2, 3]) {
        fs.writeFileSync(
          path.join(dir, 'people', `member-${n}.md`),
          `---\ntype: person\nid: member-${n}\ntitle: Member ${n}\naliases: []\nstatus: active\ntags: [team]\nrelations:\n  - target: "companies/hub-corp"\n    type: "employee"\nupdated_at: "2026-08-15"\n---\n# Member ${n}\n\n> Team member ${n}.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Joined.\n`
        );
      }
      fs.mkdirSync(path.join(dir, 'meetings', '2026'), { recursive: true });
      fs.writeFileSync(
        path.join(dir, 'meetings', '2026', '2026-08-15-roadmap.md'),
        `---\ntype: meeting\nid: 2026-08-15-roadmap\ntitle: Q3 Roadmap Sync\naliases: []\nstatus: closed\ntags: [roadmap, core]\nrelations:\n  - target: "companies/hub-corp"\n    type: "review"\ndate: "2026-08-15"\nparticipants:\n  - "people/member-1"\nupdated_at: "2026-08-15"\n---\n# Q3 Roadmap Sync\n\n> Agreed to ship local-first cache.\n\n## Decisions\n- Ship graph cache in v2.\n\n---\n\n## Timeline\n- **2026-08-15** | [Meeting] — Recorded sync.\n- **2026-08-16** | [Follow-up] — Sent notes.\n\n## Full Transcript / Raw Notes\nSecret transcript keyword: quantum-banana-42.\n`
      );
      // Archived file with same keyword should be excluded from --search
      fs.writeFileSync(
        path.join(dir, 'archive', 'old-roadmap.md'),
        `---\ntype: meeting\nid: old-roadmap\ntitle: Old Roadmap\naliases: []\nstatus: archived\ntags: [roadmap]\nrelations: []\nupdated_at: "2025-01-01"\n---\n# Old Roadmap\n\n> Ship graph cache old archived note.\n\n---\n\n## Timeline\n- **2025-01-01** | [Archive] — Archived.\n`
      );

      // 1. Bounded graph.md (maxNodes: 3) + complete graph.json (5 active nodes)
      const g = buildGraph(dir, { silent: true, maxNodes: 3 });
      assert.equal(g.isTruncated, true);
      assert.equal(g.renderedNodes, 3);
      assert.equal(g.graphJson.stats.nodes, 5);
      assert.equal(g.graphJson.stats.edges, 5);
      const graphMd = fs.readFileSync(path.join(dir, 'graph.md'), 'utf-8');
      assert.match(graphMd, /showing top 3 most connected hubs out of 5 linked entities/);
      assert.match(graphMd, /subgraph sg_companies\["Companies"\]/);

      // 2. query.mjs --backlinks reuses fresh graph.json cache
      const cachedBacklinks = runQuery(dir, { backlinks: 'companies/hub-corp' });
      assert.equal(cachedBacklinks.fromCache, true);
      assert.equal(cachedBacklinks.backlinks.length, 4);

      // Modifying a file invalidates graph.json cache automatically (zero staleness!)
      const member1Path = path.join(dir, 'people', 'member-1.md');
      const prevMtime = fs.statSync(member1Path).mtimeMs;
      fs.utimesSync(member1Path, new Date(prevMtime + 5000), new Date(prevMtime + 5000));
      const liveBacklinks = runQuery(dir, { backlinks: 'companies/hub-corp' });
      assert.equal(liveBacklinks.fromCache, false);
      assert.equal(liveBacklinks.backlinks.length, 4);

      // 3. query.mjs --truth returns Compiled Truth only, omitting Timeline & raw transcript
      const truth = runQuery(dir, { truth: '2026-08-15-roadmap' });
      assert.equal(truth.found, true);
      assert.equal(truth.truncatedBelowDivider, true);
      assert.equal(truth.timelineEventCount, 2);
      assert.ok(truth.compiledTruth.includes('Ship graph cache in v2.'));
      assert.ok(!truth.compiledTruth.includes('quantum-banana-42'));
      assert.ok(!truth.compiledTruth.includes('## Timeline'));

      // 4. query.mjs --search defaults to --scope truth (excludes transcript AND archive/)
      const truthSearch = runQuery(dir, { search: 'graph cache' });
      assert.equal(truthSearch.results.length, 1);
      assert.equal(truthSearch.results[0].path, 'meetings/2026/2026-08-15-roadmap.md');

      const transcriptHiddenInTruth = runQuery(dir, { search: 'quantum-banana-42' });
      assert.equal(transcriptHiddenInTruth.results.length, 0);

      const transcriptFoundInAll = runQuery(dir, {
        search: 'quantum-banana-42',
        scope: 'all',
        domain: 'meetings',
        tag: 'roadmap',
        limit: 5
      });
      assert.equal(transcriptFoundInAll.results.length, 1);
      assert.ok(transcriptFoundInAll.results[0].matchedIn.includes('below-divider'));

      // 5. lint.mjs catches malformed graph.json
      fs.writeFileSync(path.join(dir, 'graph.json'), '{ malformed json');
      const lintRes = runLint(dir, { silent: true });
      assert.ok(lintRes.errors.some(e => e.includes('[graph.json] Malformed JSON')));
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe('version.mjs — pinned ref vs update_channel & consistent JSON/text behavior', () => {
  it('compares SemVer 2.0.0 accurately including pre-releases', () => {
    assert.equal(compareSemver('1.4.0', '1.3.0'), 1);
    assert.equal(compareSemver('1.3.0', '1.3.0'), 0);
    assert.equal(compareSemver('1.2.9', '1.3.0'), -1);
    assert.equal(compareSemver('1.3.0', '1.3.0-beta.2'), 1);
    assert.equal(compareSemver('1.3.0-beta.10', '1.3.0-beta.2'), 1);
  });

  it('checks update_channel ("main") instead of pinned installed ref ("v1.3.0")', async () => {
    const dir = createWikiFixture();
    const savedEnv = process.env.WIKI_UPSTREAM_REF;
    delete process.env.WIKI_UPSTREAM_REF;
    try {
      let queriedRef = null;
      const fakeFetcher = async (_repo, ref) => {
        queriedRef = ref;
        return { success: true, version: '1.4.0', error: null };
      };

      const report = await inspectVersion({ wikiDir: dir, offline: false, fetcher: fakeFetcher });
      assert.equal(queriedRef, 'main');
      assert.equal(report.installed.installedRef, 'v1.3.0');
      assert.equal(report.installed.updateChannel, 'main');
      assert.equal(report.comparison, 'UPDATE_AVAILABLE');
      assert.equal(report.upstream.ref, 'main');

      assert.equal(resolveCheckRef({ ref: 'v1.3.0', updateChannel: 'main' }), 'main');
      assert.equal(resolveCheckRef({ ref: 'v1.3.0', updateChannel: 'main' }, 'v2.0.0'), 'v2.0.0');
    } finally {
      if (savedEnv !== undefined) process.env.WIKI_UPSTREAM_REF = savedEnv;
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

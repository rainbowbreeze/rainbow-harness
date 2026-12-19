import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import {
  parseFrontmatter,
  stripMarkdownCode,
  extractMarkdownLinks,
  hasTwoLayerSeparator,
  hasTimelineAfterSeparator,
  splitCompiledTruthAndBelow,
  extractTimelineSection,
  extractOpenThreads,
  isValidIsoDate,
  isKebabCase,
  normalizePhone,
  collectEntityLookupKeys,
  resolveRelationTarget,
  toMermaidNodeId,
  escapeMermaidLabel,
  getEntityDirs,
  buildGraphModel
} from '../BRAIN/.scripts/lib.mjs';

function makeTempDir(prefix = 'rainbow-wiki-lib-') {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

describe('lib.mjs — YAML frontmatter parser', () => {
  it('parses UTF-8 BOM, trailing spaces after ---, and standard fields', () => {
    const md = `\uFEFF---   \ntype: person\nid: ada-lovelace\ntitle: "Ada Lovelace"\naliases: ["Augusta Ada King", "@adalovelace"]\nstatus: active\ntags: [computing, ai]\nrelations:\n  - target: "companies/acme"\n    type: "founder"\nupdated_at: "2026-08-15"\n---  \n\n# Ada Lovelace\n\n> Executive summary line 1\n> and line 2.\n\n## State\n- Active\n`;
    const parsed = parseFrontmatter(md);
    assert.ok(parsed);
    assert.equal(parsed.frontmatter.type, 'person');
    assert.equal(parsed.frontmatter.id, 'ada-lovelace');
    assert.deepEqual(parsed.frontmatter.aliases, ['Augusta Ada King', '@adalovelace']);
    assert.deepEqual(parsed.frontmatter.relations, [
      { target: 'companies/acme', type: 'founder' }
    ]);
    assert.equal(parsed.summary, 'Executive summary line 1 and line 2.');
  });

  it('parses 0-indented block lists under mapping keys', () => {
    const md = `---\ntype: concept\nid: test-concept\ntitle: Test\naliases:\n- Alt One\n- Alt Two\nstatus: active\ntags:\n- alpha\n- beta\nrelations: []\nupdated_at: "2026-08-15"\n---\n`;
    const parsed = parseFrontmatter(md);
    assert.deepEqual(parsed.frontmatter.aliases, ['Alt One', 'Alt Two']);
    assert.deepEqual(parsed.frontmatter.tags, ['alpha', 'beta']);
  });

  it('parses inline flow arrays of objects and multiline flow arrays', () => {
    const md = `---\ntype: person\nid: jane-doe\ntitle: Jane Doe\naliases: [\n  "J. Doe",\n  "@janedoe"\n]\nstatus: active\ntags: [founder, ai]\nrelations: [{ target: "companies/acme", type: "founder" }, { target: "projects/alpha", type: "lead" }]\nupdated_at: "2026-08-15"\n---\n`;
    const parsed = parseFrontmatter(md);
    assert.deepEqual(parsed.frontmatter.aliases, ['J. Doe', '@janedoe']);
    assert.deepEqual(parsed.frontmatter.relations, [
      { target: 'companies/acme', type: 'founder' },
      { target: 'projects/alpha', type: 'lead' }
    ]);
  });

  it('returns null (not empty string) for empty mapping keys', () => {
    const md = `---\ntype: idea\nid: empty-key\ntitle: Empty Key\naliases:\nstatus: draft\ntags: []\nrelations:\nupdated_at: "2026-08-15"\n---\n`;
    const parsed = parseFrontmatter(md);
    assert.equal(parsed.frontmatter.aliases, null);
    assert.equal(parsed.frontmatter.relations, null);
  });

  it('parses block scalars (| and >-) and arbitrary nested mappings', () => {
    const md = `---\ntype: concept\nid: block-scalar\ntitle: Block Scalar\naliases: []\nstatus: active\ntags: []\nrelations: []\nnotes: |-\n  line one\n  line two\nfolded: >-\n  hello\n  world\nmeta:\n  nested:\n    level: deep\nupdated_at: "2026-08-15"\n---\n`;
    const parsed = parseFrontmatter(md);
    assert.equal(parsed.frontmatter.notes, 'line one\nline two');
    assert.equal(parsed.frontmatter.folded, 'hello world');
    assert.deepEqual(parsed.frontmatter.meta, { nested: { level: 'deep' } });
  });

  it('ignores GitHub alert blockquotes and quotes below first H2 when extracting summary', () => {
    const md = `---\ntype: concept\nid: s\ntitle: S\naliases: []\nstatus: active\ntags: []\nrelations: []\nupdated_at: "2026-08-15"\n---\n\n# S\n\n> [!NOTE]\n> Alert text\n\n## Section\n\n> Deep quote should not be executive summary.\n`;
    const parsed = parseFrontmatter(md);
    assert.equal(parsed.summary, '');
  });
});

describe('lib.mjs — Markdown code stripping & link extraction', () => {
  it('strips fenced code, 4-space indented code, and multiline inline code spans', () => {
    const md = [
      'Real [link](../people/ada.md).',
      '',
      '    const fake1 = "[indented](../people/fake1.md)";',
      '',
      'Inline `multiline\n[fake2](../people/fake2.md)` end.',
      '',
      '```markdown',
      '[fake3](../people/fake3.md)',
      '---',
      '```',
      '',
      '---',
      '## Timeline'
    ].join('\n');

    const stripped = stripMarkdownCode(md);
    assert.ok(!stripped.includes('fake1'));
    assert.ok(!stripped.includes('fake2'));
    assert.ok(!stripped.includes('fake3'));
    assert.ok(hasTwoLayerSeparator(md));
    assert.ok(hasTimelineAfterSeparator(md));

    const links = extractMarkdownLinks(md);
    assert.equal(links.length, 1);
    assert.equal(links[0].cleanPath, '../people/ada.md');
  });

  it('handles balanced parentheses, nested brackets, URL-encoded paths, images, and reference links', () => {
    const md = [
      '[Ada [Draft]](../people/ada_(2026).md)',
      '[Space File](../sources/my%20notes.md#sec)',
      '![Diagram](../assets/arch.png)',
      '[Wikipedia](https://en.wikipedia.org/wiki/Ada_(programming_language))',
      '[Ref Link][ada-ref]',
      '',
      '[ada-ref]: ../people/ada-lovelace.md'
    ].join('\n');

    const links = extractMarkdownLinks(md);
    assert.equal(links.length, 5);
    assert.equal(links[0].text, 'Ada [Draft]');
    assert.equal(links[0].cleanPath, '../people/ada_(2026).md');
    assert.equal(links[1].cleanPath, '../sources/my notes.md');
    assert.equal(links[2].isImage, true);
    assert.equal(links[3].isExternal, true);
    assert.equal(links[3].target, 'https://en.wikipedia.org/wiki/Ada_(programming_language)');
    assert.equal(links[4].cleanPath, '../people/ada-lovelace.md');
  });

  it('extracts timeline strictly below --- and open threads strictly above ---', () => {
    const body = `
# Page

## Notes
- **2026-01-01** | Not a timeline item

## Open Threads
- Follow up with Ada
- Verify docs

---

## Timeline
- **2026-08-15** | [Note] — Real timeline item.

## Full Transcript / Raw Notes
- **2026-08-10** | Transcript bullet should not count.
`;
    const timeline = extractTimelineSection(body);
    assert.ok(timeline.includes('2026-08-15'));
    assert.ok(!timeline.includes('2026-01-01'));
    assert.ok(!timeline.includes('2026-08-10'));
    assert.deepEqual(extractOpenThreads(body), ['Follow up with Ada', 'Verify docs']);

    const fencedDividerBody = '# Title\n\n```yaml\n---\nfoo: bar\n---\n```\n\nCompiled text.\n\n---\n\n## Timeline\n- **2026-08-15** | [Init] — Created.\n';
    const split = splitCompiledTruthAndBelow(fencedDividerBody);
    assert.equal(split.hasDivider, true);
    assert.ok(split.compiledTruth.includes('Compiled text.'));
    assert.ok(!split.compiledTruth.includes('## Timeline'));
    assert.ok(split.belowDivider.includes('## Timeline'));
  });
});

describe('lib.mjs — Validators, phone normalization, Mermaid IDs & custom domains', () => {
  it('validates real ISO calendar dates and kebab-case IDs', () => {
    assert.equal(isValidIsoDate('2026-08-15'), true);
    assert.equal(isValidIsoDate('2024-02-29'), true);
    assert.equal(isValidIsoDate('2026-02-29'), false);
    assert.equal(isValidIsoDate('2026-02-30'), false);
    assert.equal(isValidIsoDate('2026-99-99'), false);
    assert.equal(isValidIsoDate('2026/08/15'), false);

    assert.equal(isKebabCase('ada-lovelace'), true);
    assert.equal(isKebabCase('2026-10-12-event'), true);
    assert.equal(isKebabCase('Ada-Lovelace'), false);
    assert.equal(isKebabCase('ada_lovelace'), false);
    assert.equal(isKebabCase('ada lovelace'), false);
  });

  it('normalizes phone formats identically for strict lookup & dedup', () => {
    assert.equal(normalizePhone('+1-555-0199'), '+15550199');
    assert.equal(normalizePhone('+1 (555) 0199'), '+15550199');
    assert.equal(normalizePhone('+44 20 7946 0991'), '+442079460991');

    const keys = collectEntityLookupKeys({
      id: 'ada-lovelace',
      title: 'Ada Lovelace',
      aliases: ['Countess'],
      emails: ['ADA@example.com'],
      phones: ['+44 20 7946 0991']
    });
    const keyStrings = keys.map(k => k.key);
    assert.ok(keyStrings.includes('ada-lovelace'));
    assert.ok(keyStrings.includes('ada lovelace'));
    assert.ok(keyStrings.includes('countess'));
    assert.ok(keyStrings.includes('ada@example.com'));
    assert.ok(keyStrings.includes('+44 20 7946 0991'));
    assert.ok(keyStrings.includes('+442079460991'));
  });

  it('generates collision-free Mermaid node IDs and safely escapes labels', () => {
    const ids = new Set([
      toMermaidNodeId('people/a-b.md'),
      toMermaidNodeId('people/a_b.md'),
      toMermaidNodeId('people/a/b.md'),
      toMermaidNodeId('people_a/b.md')
    ]);
    assert.equal(ids.size, 4);
    for (const id of ids) {
      assert.match(id, /^n_[a-zA-Z0-9_]+_[0-9a-f]{8}$/);
    }
    assert.equal(escapeMermaidLabel('Foo "Bar" <script>|\\'), "Foo 'Bar' script//");
  });

  it('blocks path traversal in resolveRelationTarget', () => {
    const tmp = makeTempDir();
    try {
      const escaped = resolveRelationTarget(tmp, '../../etc/passwd');
      assert.equal(escaped.isInsideWiki, false);
      assert.equal(escaped.exists, false);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it('reads custom domain titles and order from .custom/domains.json without listing .custom as a domain', () => {
    const tmp = makeTempDir();
    try {
      fs.mkdirSync(path.join(tmp, '.custom'), { recursive: true });
      fs.mkdirSync(path.join(tmp, 'zebra-domain'), { recursive: true });
      fs.mkdirSync(path.join(tmp, 'alpha-domain'), { recursive: true });
      fs.writeFileSync(
        path.join(tmp, '.custom', 'domains.json'),
        JSON.stringify({
          domains: [{ dir: 'zebra-domain', title: 'Custom Zebra (`zebra-domain/`)' }]
        }),
        'utf-8'
      );

      const dirs = getEntityDirs(tmp);
      const customDirs = dirs.slice(-2);
      assert.equal(dirs.some(d => d.dir === '.custom'), false);
      assert.deepEqual(customDirs, [
        { dir: 'zebra-domain', title: 'Custom Zebra (`zebra-domain/`)' },
        { dir: 'alpha-domain', title: 'Alpha-domain (`alpha-domain/`)' }
      ]);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it('builds Single-Source-of-Truth graph from domain fields + relations (leaving prose links for human reading)', () => {
    const tmp = makeTempDir();
    try {
      fs.mkdirSync(path.join(tmp, 'people'), { recursive: true });
      fs.mkdirSync(path.join(tmp, 'companies'), { recursive: true });
      fs.mkdirSync(path.join(tmp, 'projects'), { recursive: true });
      fs.writeFileSync(
        path.join(tmp, 'people', 'ada.md'),
        `---\ntype: person\nid: ada\ntitle: Ada\naliases: []\nstatus: active\ntags: []\ncompany: Acme Corp\nrelations:\n  - target: "companies/acme"\n    type: "founder"\nupdated_at: "2026-08-15"\n---\nProse link to [Proj](../projects/proj.md) is for human reading only.\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      fs.writeFileSync(
        path.join(tmp, 'companies', 'acme.md'),
        `---\ntype: company\nid: acme\ntitle: Acme\naliases: []\nstatus: active\ntags: []\nrelations: []\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      fs.writeFileSync(
        path.join(tmp, 'projects', 'proj.md'),
        `---\ntype: project\nid: proj\ntitle: Proj\naliases: []\nstatus: in-progress\ntags: []\nowner: "people/ada"\nrelations: []\nupdated_at: "2026-08-15"\n---\n---\n## Timeline\n- **2026-08-15** | [Init] — Created.\n`
      );
      const graph = buildGraphModel(tmp);
      assert.equal(graph.nodes.size, 3);
      // Exactly 2 structured edges: ada -> acme (founder) and proj -> ada (owner auto-extracted)
      // Prose link ada -> proj is NOT added to the structured graph!
      assert.equal(graph.edges.length, 2);
      assert.equal(graph.typedEdgeCount, 2);
      assert.equal(graph.orphans.length, 0);
      assert.equal(graph.edgeMap.has('people/ada.md -> projects/proj.md'), false);
      assert.ok(graph.edgeMap.get('projects/proj.md -> people/ada.md').relTypes.has('owner'));
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});

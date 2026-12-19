import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import {
  UNIVERSAL_BASE_FIELDS,
  VALID_STATUSES,
  MECE_DIRS,
  parseFrontmatter,
  hasTwoLayerSeparator,
  hasTimelineAfterSeparator,
  getEntityDirs,
  getAllMarkdownFiles,
  collectEntityLookupKeys
} from '../BRAIN/.scripts/lib.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..');
const BRAIN_DIR = path.join(REPO_ROOT, 'BRAIN');
const SKILLS_DIR = path.join(REPO_ROOT, 'skills');

describe('Repository consistency invariants', () => {
  it('keeps all skills/*/SKILL.md frontmatters uniform and version-synced with version.json', () => {
    const expectedVersion = JSON.parse(
      fs.readFileSync(path.join(REPO_ROOT, 'version.json'), 'utf-8')
    ).version;
    assert.ok(expectedVersion);

    const skillFolders = fs
      .readdirSync(SKILLS_DIR, { withFileTypes: true })
      .filter(e => e.isDirectory() && e.name.startsWith('rainbowllmwiki-'))
      .map(e => e.name);

    assert.ok(skillFolders.length >= 7, 'Expected all 7 rainbowllmwiki-* skills including correct');

    for (const folder of skillFolders) {
      const skillPath = path.join(SKILLS_DIR, folder, 'SKILL.md');
      const content = fs.readFileSync(skillPath, 'utf-8');
      const parsed = parseFrontmatter(content);
      assert.ok(parsed, `Missing frontmatter in ${folder}/SKILL.md`);

      const fm = parsed.frontmatter;
      assert.equal(fm.name, folder);
      assert.equal(fm.version, expectedVersion, `Version drift in ${folder}/SKILL.md`);
      assert.ok(!String(fm.description).includes('${RAINBOW_WIKI_PATH}'), `Literal env var in description of ${folder}`);

      // Verify consistent top-level field order: name, version, description, author
      const keys = Object.keys(fm);
      assert.deepEqual(
        keys.slice(0, 4),
        ['name', 'version', 'description', 'author'],
        `Frontmatter key order mismatch in ${folder}/SKILL.md`
      );

      assert.ok(Array.isArray(fm.required_environment_variables));
      assert.equal(
        fm.required_environment_variables[0].prompt,
        'Where are the wiki files stored?',
        `Inconsistent env var prompt in ${folder}/SKILL.md`
      );
    }
  });

  it('ensures every canonical BRAIN/*/README.md template satisfies all 8 mandatory fields, binding status, and Timeline', () => {
    for (const { dir } of MECE_DIRS) {
      const readmePath = path.join(BRAIN_DIR, dir, 'README.md');
      const content = fs.readFileSync(readmePath, 'utf-8');

      // Extract the fenced markdown template block (supports ```markdown or ````markdown)
      const fenceMatch = content.match(/^(`{3,})markdown\r?\n([\s\S]*?)\r?\n\1(?:\r?\n|$)/m);
      assert.ok(fenceMatch, `Missing markdown template fence in BRAIN/${dir}/README.md`);

      const template = fenceMatch[2];
      const parsed = parseFrontmatter(template);
      assert.ok(parsed, `Invalid YAML frontmatter inside BRAIN/${dir}/README.md template`);

      for (const field of UNIVERSAL_BASE_FIELDS) {
        assert.notEqual(
          parsed.frontmatter[field],
          undefined,
          `Missing mandatory field "${field}" in BRAIN/${dir}/README.md template`
        );
        assert.notEqual(
          parsed.frontmatter[field],
          null,
          `Null mandatory field "${field}" in BRAIN/${dir}/README.md template`
        );
      }

      assert.ok(
        VALID_STATUSES.has(String(parsed.frontmatter.status)),
        `Non-binding status "${parsed.frontmatter.status}" in BRAIN/${dir}/README.md template`
      );
      assert.ok(
        hasTwoLayerSeparator(parsed.body),
        `Missing --- divider in BRAIN/${dir}/README.md template`
      );
      assert.ok(
        hasTimelineAfterSeparator(parsed.body),
        `Missing ## Timeline below --- in BRAIN/${dir}/README.md template`
      );
    }
  });

  it('contains zero legacy BRAIN_PATH references across code, skills, and docs', () => {
    const filesToCheck = [
      path.join(REPO_ROOT, 'AGENTS.md'),
      path.join(REPO_ROOT, 'INSTALL_FOR_AGENTS.md'),
      path.join(SKILLS_DIR, 'RESOLVER.md'),
      ...fs
        .readdirSync(path.join(BRAIN_DIR, '.scripts'))
        .filter(f => f.endsWith('.mjs'))
        .map(f => path.join(BRAIN_DIR, '.scripts', f)),
      ...fs
        .readdirSync(SKILLS_DIR, { withFileTypes: true })
        .filter(e => e.isDirectory())
        .map(e => path.join(SKILLS_DIR, e.name, 'SKILL.md'))
    ];

    for (const file of filesToCheck) {
      const text = fs.readFileSync(file, 'utf-8');
      assert.ok(
        !text.includes('BRAIN_PATH'),
        `Found legacy BRAIN_PATH reference in ${path.relative(REPO_ROOT, file)}`
      );
    }
  });

  it('keeps BRAIN/aliases.json sorted, newline-terminated, and in sync with BRAIN/ entities', () => {
    const raw = fs.readFileSync(path.join(BRAIN_DIR, 'aliases.json'), 'utf-8');
    assert.ok(raw.endsWith('\n'), 'BRAIN/aliases.json must end with a trailing newline');
    const actual = JSON.parse(raw);
    const keys = Object.keys(actual);
    assert.deepEqual(keys, [...keys].sort((a, b) => a.localeCompare(b)));

    const expected = Object.create(null);
    for (const { dir } of getEntityDirs(BRAIN_DIR, { includeArchive: false })) {
      for (const file of getAllMarkdownFiles(path.join(BRAIN_DIR, dir))) {
        const relPath = path.relative(BRAIN_DIR, file);
        const parsed = parseFrontmatter(fs.readFileSync(file, 'utf-8'));
        const fm = parsed?.frontmatter || {};
        for (const { key } of collectEntityLookupKeys(fm, fm.title || path.basename(file, '.md'))) {
          if (!Object.prototype.hasOwnProperty.call(expected, key)) {
            expected[key] = relPath;
          }
        }
      }
    }
    const sortedExpected = {};
    for (const k of Object.keys(expected).sort((a, b) => a.localeCompare(b))) {
      sortedExpected[k] = expected[k];
    }
    assert.deepEqual(actual, sortedExpected);
  });

  it('INSTALL_FOR_AGENTS.md Phase 1.1 bash guard fails cleanly when RAINBOW_WIKI_PATH is unset', () => {
    const doc = fs.readFileSync(path.join(REPO_ROOT, 'INSTALL_FOR_AGENTS.md'), 'utf-8');
    const bashMatch = doc.match(/### 1\.1[\s\S]*?```bash\r?\n([\s\S]*?)\r?\n```/);
    assert.ok(bashMatch, 'Could not find Phase 1.1 bash block in INSTALL_FOR_AGENTS.md');

    const env = { ...process.env };
    delete env.RAINBOW_WIKI_PATH;

    const proc = spawnSync('bash', ['-c', bashMatch[1]], { env, encoding: 'utf-8' });
    assert.equal(proc.status, 1);
    assert.match(proc.stdout + proc.stderr, /RAINBOW_WIKI_PATH environment variable is not set/);
  });

  it('INSTALL_FOR_AGENTS.md Phase 1.2 dynamic import of version.mjs compareSemver works on current runtime', () => {
    const versionScript = path.join(BRAIN_DIR, '.scripts', 'version.mjs');
    const proc = spawnSync(
      process.execPath,
      [
        '-e',
        'const { pathToFileURL } = require("url"); import(pathToFileURL(process.argv[3]).href).then(m => console.log(m.compareSemver(process.argv[1], process.argv[2])));',
        '1.4.0',
        '1.3.0',
        versionScript
      ],
      { encoding: 'utf-8' }
    );
    assert.equal(proc.status, 0, proc.stderr);
    assert.equal(proc.stdout.trim(), '1');
  });
});

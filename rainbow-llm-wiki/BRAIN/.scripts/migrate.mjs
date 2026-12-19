#!/usr/bin/env node

/**
 * @file migrate.mjs
 * @description Extensible, versioned migration runner for Rainbow LLM Wiki.
 * Executes ordered SemVer-gated migration steps (`fromVersion < step.targetVersion <= toVersion`),
 * tracks applied migrations in `${RAINBOW_WIKI_PATH}/.version`, supports `--dry-run`, `--list`,
 * `--all`, `--from`, `--to`, and `--json`, and is designed to be idempotent.
 *
 * Adding future migrations:
 *   Append a new entry to `MIGRATIONS` with a unique `id`, SemVer `targetVersion`, `description`,
 *   and an idempotent `run(wikiDir, context)` function.
 */

import fs from 'fs';
import path from 'path';
import { getWikiDir, getWorkspaceRoot, isMainModule } from './resolve-brain.mjs';
import {
  CANONICAL_DIR_TYPES,
  YEAR_PARTITIONED_DIRS,
  DOMAIN_RELATION_FIELDS,
  VALID_STATUSES,
  getEntityDirs,
  getAllMarkdownFiles,
  parseFrontmatter,
  hasTwoLayerSeparator,
  hasTimelineAfterSeparator,
  resolveRelationTarget,
  isInsideDir,
  isValidIsoDate,
  normalizePhone
} from './lib.mjs';
import { compareSemver, getInstalledVersion } from './version.mjs';

/**
 * Deterministic mapping from legacy v1.x domain-specific status values
 * to the binding v2.0.0 6-value enum:
 *   active | draft | in-progress | on-hold | closed | archived
 */
export const LEGACY_STATUS_MAP = Object.freeze({
  // -> active
  active: 'active',
  upcoming: 'active',
  attending: 'active',
  speaking: 'active',
  published: 'active',
  validated: 'active',
  // -> draft
  draft: 'draft',
  raw: 'draft',
  idea: 'draft',
  outline: 'draft',
  planning: 'draft',
  // -> in-progress
  'in-progress': 'in-progress',
  evaluating: 'in-progress',
  'term-sheet': 'in-progress',
  // -> on-hold
  'on-hold': 'on-hold',
  dormant: 'on-hold',
  inactive: 'on-hold',
  // -> closed
  closed: 'closed',
  completed: 'closed',
  cancelled: 'closed',
  canceled: 'closed',
  passed: 'closed',
  discarded: 'closed',
  graduated: 'closed',
  former: 'closed',
  acquired: 'closed',
  dead: 'closed',
  // -> archived
  archived: 'archived',
  historical: 'archived'
});

function todayIso() {
  return new Date().toISOString().split('T')[0];
}

function slugToTitle(slug) {
  return slug
    .split('-')
    .filter(Boolean)
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

function formatYamlInlineArray(items) {
  if (!Array.isArray(items) || items.length === 0) return '[]';
  return `[${items.map(item => JSON.stringify(String(item))).join(', ')}]`;
}

function formatYamlRelationsLines(relations) {
  if (!Array.isArray(relations) || relations.length === 0) {
    return ['relations: []'];
  }
  const lines = ['relations:'];
  for (const rel of relations) {
    if (!rel || typeof rel !== 'object') continue;
    lines.push(`  - target: ${JSON.stringify(String(rel.target || ''))}`);
    lines.push(`    type: ${JSON.stringify(String(rel.type || ''))}`);
  }
  return lines;
}

/**
 * Splits a markdown file into its raw frontmatter lines and body while preserving BOM and EOL.
 */
function splitRawFrontmatter(content) {
  const hasBom = content.charCodeAt(0) === 0xfeff;
  const text = hasBom ? content.slice(1) : content;
  const match = text.match(/^(---[ \t]*\r?\n)([\s\S]*?)(\r?\n---[ \t]*(?:\r?\n|$))/);
  if (!match) return null;

  const eol = match[1].includes('\r\n') ? '\r\n' : '\n';
  return {
    bom: hasBom ? '\uFEFF' : '',
    eol,
    openFence: match[1],
    yamlLines: match[2].split(/\r?\n/),
    closeFence: match[3],
    body: text.slice(match[0].length)
  };
}

/**
 * Finds the [startIdx, endIdx) line range of a top-level YAML key (indent 0),
 * including its nested block lines (indented or 0-indented sequence items).
 */
function findTopLevelKeyRange(yamlLines, key) {
  const keyRe = new RegExp(`^${key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*:(?:\\s.*|\\s*)$`);
  let start = -1;
  for (let i = 0; i < yamlLines.length; i++) {
    if (keyRe.test(yamlLines[i])) {
      start = i;
      break;
    }
  }
  if (start === -1) return null;

  let end = start + 1;
  while (end < yamlLines.length) {
    const line = yamlLines[end];
    if (/^\s*$/.test(line) || /^\s*#/.test(line)) {
      let peek = end + 1;
      while (peek < yamlLines.length && (/^\s*$/.test(yamlLines[peek]) || /^\s*#/.test(yamlLines[peek]))) {
        peek++;
      }
      if (peek < yamlLines.length && (/^\s+/.test(yamlLines[peek]) || /^-(?:\s|$)/.test(yamlLines[peek]))) {
        end++;
        continue;
      }
      break;
    }
    if (/^\s+/.test(line) || /^-(?:\s|$)/.test(line)) {
      end++;
      continue;
    }
    break;
  }

  return { start, end };
}

function replaceOrInsertYamlField(yamlLines, key, replacementLines, insertBeforeKey = 'updated_at') {
  const linesToInsert = Array.isArray(replacementLines) ? replacementLines : [replacementLines];
  const range = findTopLevelKeyRange(yamlLines, key);
  if (range) {
    yamlLines.splice(range.start, range.end - range.start, ...linesToInsert);
    return;
  }
  if (insertBeforeKey) {
    const anchor = findTopLevelKeyRange(yamlLines, insertBeforeKey);
    if (anchor) {
      yamlLines.splice(anchor.start, 0, ...linesToInsert);
      return;
    }
  }
  yamlLines.push(...linesToInsert);
}

/**
 * Finds the line index of the first genuine `---` horizontal rule in body outside fenced code blocks.
 */
function findFirstBodyDividerLine(bodyLines) {
  let inFence = false;
  let fenceChar = '';
  let fenceLen = 0;

  for (let i = 0; i < bodyLines.length; i++) {
    const line = bodyLines[i];
    if (!inFence) {
      const fenceMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})/);
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
        continue;
      }
      if (/^\s*---\s*$/.test(line)) {
        return i;
      }
    } else {
      const closeRe = new RegExp(`^[ ]{0,3}${fenceChar}{${fenceLen},}[ \\t]*$`);
      if (closeRe.test(line)) {
        inFence = false;
        fenceChar = '';
        fenceLen = 0;
      }
    }
  }
  return -1;
}

/**
 * Rewrites inline Markdown link destinations outside fenced code blocks and inline code spans.
 * Callback `transformTarget(rawCleanPath)` returns a replacement cleanPath or null to leave unchanged.
 */
function rewriteMarkdownLinksInBody(body, transformTarget) {
  const lines = body.split(/\r?\n/);
  const eol = body.includes('\r\n') ? '\r\n' : '\n';
  let inFence = false;
  let fenceChar = '';
  let fenceLen = 0;
  let changed = false;

  const rewriteLine = line => {
    let out = '';
    let i = 0;
    while (i < line.length) {
      // Skip inline code spans
      if (line[i] === '`') {
        let tickLen = 0;
        while (i + tickLen < line.length && line[i + tickLen] === '`') tickLen++;
        let j = i + tickLen;
        let closedAt = -1;
        while (j < line.length) {
          if (line[j] === '`') {
            let closeLen = 0;
            while (j + closeLen < line.length && line[j + closeLen] === '`') closeLen++;
            if (closeLen === tickLen) {
              closedAt = j + closeLen;
              break;
            }
            j += closeLen;
          } else {
            j++;
          }
        }
        if (closedAt !== -1) {
          out += line.slice(i, closedAt);
          i = closedAt;
          continue;
        }
        out += line.slice(i, i + tickLen);
        i += tickLen;
        continue;
      }

      if (line[i] === '[' && (i === 0 || line[i - 1] !== '\\')) {
        let depth = 0;
        let j = i;
        while (j < line.length) {
          if (line[j] === '\\') {
            j += 2;
            continue;
          }
          if (line[j] === '[') depth++;
          else if (line[j] === ']') {
            depth--;
            if (depth === 0) break;
          }
          j++;
        }
        if (depth === 0 && line[j + 1] === '(') {
          let p = j + 2;
          let parenDepth = 1;
          let inAngle = false;
          let inQuote = '';
          while (p < line.length && parenDepth > 0) {
            const ch = line[p];
            if (ch === '\\') {
              p += 2;
              continue;
            }
            if (inQuote) {
              if (ch === inQuote) inQuote = '';
            } else if (inAngle) {
              if (ch === '>') inAngle = false;
            } else {
              if (ch === '<') inAngle = true;
              else if (ch === '"' || ch === "'") inQuote = ch;
              else if (ch === '(') parenDepth++;
              else if (ch === ')') parenDepth--;
            }
            p++;
          }
          if (parenDepth === 0) {
            const inner = line.slice(j + 2, p - 1);
            const trimmed = inner.trim();
            const isExternal = /^(https?:|mailto:|tel:|data:|javascript:|file:)/i.test(trimmed);
            if (trimmed && !isExternal && !trimmed.startsWith('#')) {
              const wsMatch = trimmed.match(/^(\S+)([\s\S]*)$/);
              const urlToken = wsMatch ? wsMatch[1] : trimmed;
              const suffixTitle = wsMatch ? wsMatch[2] : '';
              const hashIdx = urlToken.indexOf('#');
              const queryIdx = urlToken.indexOf('?');
              const splitIdx =
                hashIdx === -1
                  ? queryIdx
                  : queryIdx === -1
                    ? hashIdx
                    : Math.min(hashIdx, queryIdx);
              const cleanPath = splitIdx === -1 ? urlToken : urlToken.slice(0, splitIdx);
              const urlSuffix = splitIdx === -1 ? '' : urlToken.slice(splitIdx);
              const updated = transformTarget(cleanPath);
              if (updated && updated !== cleanPath) {
                changed = true;
                out += `${line.slice(i, j + 2)}${updated}${urlSuffix}${suffixTitle})`;
                i = p;
                continue;
              }
            }
            out += line.slice(i, p);
            i = p;
            continue;
          }
        }
      }

      out += line[i];
      i++;
    }
    return out;
  };

  const outLines = lines.map(line => {
    if (!inFence) {
      const fenceMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})/);
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
        return line;
      }
      return rewriteLine(line);
    }
    const closeRe = new RegExp(`^[ ]{0,3}${fenceChar}{${fenceLen},}[ \\t]*$`);
    if (closeRe.test(line)) {
      inFence = false;
      fenceChar = '';
      fenceLen = 0;
    }
    return line;
  });

  return { body: outLines.join(eol), changed };
}

/**
 * Migration 2.0.0 (Step 1): aligns v1.x entity files with v2.0.0 schema invariants:
 * - Ensures all 8 mandatory Universal Base fields exist with valid types
 * - Maps legacy domain-specific status values into the binding 6-value enum
 * - Removes duplicated emails/phones from aliases (auto-indexed)
 * - Removes redundant relations entries already declared in domain relation fields
 * - Ensures a `---` divider and `## Timeline` heading below it
 */
function migrateTo2_0_0SchemaHardening(wikiDir, { dryRun = false } = {}) {
  const modifiedFiles = [];
  const manualReview = [];
  const entityDirs = getEntityDirs(wikiDir);
  const dateNow = todayIso();

  for (const { dir: dirName } of entityDirs) {
    const dirPath = path.join(wikiDir, dirName);
    const files = getAllMarkdownFiles(dirPath);
    const isArchived = dirName === 'archive';

    for (const filePath of files) {
      const relPath = path.relative(wikiDir, filePath);
      const originalContent = fs.readFileSync(filePath, 'utf-8');
      const parsed = parseFrontmatter(originalContent);
      const split = splitRawFrontmatter(originalContent);

      if (!parsed || !split) {
        manualReview.push(`[${relPath}] Missing or unparseable YAML frontmatter — fix manually.`);
        continue;
      }

      const fm = parsed.frontmatter;
      const yamlLines = [...split.yamlLines];
      let body = split.body;
      const changes = [];
      const filenameSlug = path.basename(filePath, '.md');

      // 1. Ensure mandatory scalar fields: type, id, title
      if (!fm.type || String(fm.type).trim() === '') {
        const inferredType =
          CANONICAL_DIR_TYPES[dirName] || (dirName === 'inbox' ? 'inbox' : 'note');
        replaceOrInsertYamlField(yamlLines, 'type', `type: ${inferredType}`, 'id');
        changes.push(`added missing type: ${inferredType}`);
      } else if (
        CANONICAL_DIR_TYPES[dirName] &&
        String(fm.type).trim() !== CANONICAL_DIR_TYPES[dirName]
      ) {
        manualReview.push(
          `[${relPath}] Type "${fm.type}" does not match directory "${dirName}/" (expected "${CANONICAL_DIR_TYPES[dirName]}") — move file or update type manually.`
        );
      }

      if (!fm.id || String(fm.id).trim() === '') {
        const inferredId = filenameSlug.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
        replaceOrInsertYamlField(yamlLines, 'id', `id: ${inferredId}`, 'title');
        changes.push(`added missing id: ${inferredId}`);
      }

      if (!fm.title || String(fm.title).trim() === '') {
        const h1Match = body.match(/^#\s+(.+?)\s*$/m);
        const inferredTitle = h1Match ? h1Match[1].trim() : slugToTitle(filenameSlug);
        replaceOrInsertYamlField(yamlLines, 'title', `title: ${JSON.stringify(inferredTitle)}`, 'aliases');
        changes.push(`added missing title: ${inferredTitle}`);
      }

      // 2. Ensure mandatory aliases array & remove duplicated emails/phones
      if (!Array.isArray(fm.aliases)) {
        replaceOrInsertYamlField(yamlLines, 'aliases', 'aliases: []', 'status');
        changes.push('initialized mandatory aliases: []');
      } else {
        const contactSet = new Set();
        if (Array.isArray(fm.emails)) {
          for (const e of fm.emails) {
            const n = String(e || '').toLowerCase().trim();
            if (n) contactSet.add(n);
          }
        }
        if (Array.isArray(fm.phones)) {
          for (const p of fm.phones) {
            const n = String(p || '').toLowerCase().trim();
            const np = normalizePhone(String(p || ''));
            if (n) contactSet.add(n);
            if (np) contactSet.add(np);
          }
        }
        if (contactSet.size > 0) {
          const dedupedAliases = fm.aliases.filter(alias => {
            const norm = String(alias || '').toLowerCase().trim();
            const normPhone = normalizePhone(String(alias || ''));
            return !contactSet.has(norm) && !(normPhone && contactSet.has(normPhone));
          });
          if (dedupedAliases.length !== fm.aliases.length) {
            const removedCount = fm.aliases.length - dedupedAliases.length;
            replaceOrInsertYamlField(
              yamlLines,
              'aliases',
              `aliases: ${formatYamlInlineArray(dedupedAliases)}`
            );
            changes.push(`removed ${removedCount} duplicated email/phone entry(ies) from aliases`);
          }
        }
      }

      // 3. Enforce binding status enum
      const rawStatus = fm.status !== undefined && fm.status !== null ? String(fm.status).trim() : '';
      if (isArchived) {
        if (rawStatus !== 'archived') {
          replaceOrInsertYamlField(yamlLines, 'status', 'status: archived', 'tags');
          changes.push(`status ${rawStatus || '<missing>'} -> archived`);
        }
      } else if (!rawStatus) {
        const defaultStatus =
          dirName === 'inbox' || dirName === 'ideas' || dirName === 'writing'
            ? 'draft'
            : dirName === 'meetings'
              ? 'closed'
              : 'active';
        replaceOrInsertYamlField(yamlLines, 'status', `status: ${defaultStatus}`, 'tags');
        changes.push(`added missing status: ${defaultStatus}`);
      } else if (!VALID_STATUSES.has(rawStatus)) {
        const mapped = LEGACY_STATUS_MAP[rawStatus.toLowerCase()] || 'active';
        replaceOrInsertYamlField(yamlLines, 'status', `status: ${mapped}`, 'tags');
        changes.push(`mapped legacy status "${rawStatus}" -> "${mapped}"`);
      }

      if (!Array.isArray(fm.tags)) {
        replaceOrInsertYamlField(yamlLines, 'tags', 'tags: []', 'relations');
        changes.push('initialized mandatory tags: []');
      }

      // 4. Ensure mandatory relations array & deduplicate entries already declared in domain fields
      if (!Array.isArray(fm.relations)) {
        replaceOrInsertYamlField(yamlLines, 'relations', 'relations: []', 'updated_at');
        changes.push('initialized mandatory relations: []');
      } else if (fm.relations.length > 0) {
        const domainTargets = new Set();
        for (const { field, requireSlashPath } of DOMAIN_RELATION_FIELDS) {
          const val = fm[field];
          if (val === undefined || val === null) continue;
          const items = Array.isArray(val) ? val : [val];
          for (const raw of items) {
            if (typeof raw !== 'string') continue;
            const t = raw.trim();
            if (!t || (requireSlashPath && !t.includes('/'))) continue;
            const res = resolveRelationTarget(wikiDir, t);
            if (res && res.isInsideWiki) domainTargets.add(res.relPath);
          }
        }
        if (domainTargets.size > 0) {
          const filtered = fm.relations.filter(rel => {
            if (!rel || typeof rel !== 'object' || typeof rel.target !== 'string') return true;
            const res = resolveRelationTarget(wikiDir, rel.target);
            return !(res && res.isInsideWiki && domainTargets.has(res.relPath));
          });
          if (filtered.length !== fm.relations.length) {
            const removedCount = fm.relations.length - filtered.length;
            replaceOrInsertYamlField(yamlLines, 'relations', formatYamlRelationsLines(filtered));
            changes.push(`removed ${removedCount} redundant relation(s) already declared in domain fields`);
          }
        }
      }

      // 5. Ensure valid updated_at
      let effectiveDate = dateNow;
      if (fm.updated_at && isValidIsoDate(String(fm.updated_at).trim())) {
        effectiveDate = String(fm.updated_at).trim();
      } else if (!fm.updated_at || String(fm.updated_at).trim() === '') {
        const candidateDate = [fm.date, fm.start_date].find(
          d => d && isValidIsoDate(String(d).trim())
        );
        effectiveDate = candidateDate ? String(candidateDate).trim() : dateNow;
        replaceOrInsertYamlField(yamlLines, 'updated_at', `updated_at: "${effectiveDate}"`, null);
        changes.push(`added missing updated_at: "${effectiveDate}"`);
      } else {
        manualReview.push(
          `[${relPath}] Invalid calendar date in updated_at ("${fm.updated_at}") — fix manually.`
        );
      }

      // 6. Ensure --- two-layer divider AND ## Timeline below ---
      const eol = split.eol;
      if (!hasTwoLayerSeparator(body)) {
        const trimmedBody = body.replace(/\s+$/, '');
        body = `${trimmedBody}${eol}${eol}---${eol}${eol}## Timeline${eol}- **${effectiveDate}** | [Migration: 2.0.0] — Added two-layer divider and Timeline section.${eol}`;
        changes.push('added missing --- divider and ## Timeline section');
      } else if (!hasTimelineAfterSeparator(body)) {
        const bodyLines = body.split(/\r?\n/);
        const divIdx = findFirstBodyDividerLine(bodyLines);
        if (divIdx !== -1) {
          const insertion = [
            '',
            '## Timeline',
            `- **${effectiveDate}** | [Migration: 2.0.0] — Added Timeline section for v2.0.0 schema compliance.`
          ];
          bodyLines.splice(divIdx + 1, 0, ...insertion);
          body = bodyLines.join(eol);
          changes.push('inserted ## Timeline section below --- divider');
        }
      }

      if (changes.length > 0) {
        const updatedContent = `${split.bom}${split.openFence}${yamlLines.join(eol)}${split.closeFence}${body}`;
        if (!dryRun) {
          fs.writeFileSync(filePath, updatedContent, 'utf-8');
        }
        modifiedFiles.push({ path: relPath, changes });
      }
    }
  }

  return { modifiedFiles, manualReview };
}

/**
 * Infers the 4-digit partition year for a chronological entity in meetings/ or events/.
 */
function inferEntityYear(dirName, filePath, fm) {
  const candidates =
    dirName === 'meetings'
      ? [fm?.date, fm?.updated_at]
      : [fm?.start_date, fm?.date, fm?.updated_at];
  for (const val of candidates) {
    if (typeof val === 'string' && isValidIsoDate(val.trim())) {
      return val.trim().slice(0, 4);
    }
  }
  const slugMatch = path.basename(filePath, '.md').match(/^(\d{4})-/);
  if (slugMatch) return slugMatch[1];
  return String(new Date().getUTCFullYear());
}

/**
 * Migration 2.0.0 (Step 2): partitions flat files in meetings/ and events/ into YYYY/ subfolders
 * (e.g. meetings/2026/2026-08-13-sync.md) and automatically rewrites:
 * - Outbound relative Markdown links inside moved files (depth 1 -> depth 2)
 * - Inbound relative Markdown links across all other wiki pages
 * - Frontmatter `relations[].target` and domain relation fields referencing moved files
 */
function migrateTo2_0_0YearPartition(wikiDir, { dryRun = false } = {}) {
  const modifiedFiles = [];
  const manualReview = [];
  const moves = [];
  const movedAbsMap = new Map(); // oldAbs -> newAbs
  const movedSlugMap = new Map(); // oldSlugNoExt -> newSlugNoExt

  // 1. Discover flat .md files directly inside meetings/ and events/
  for (const dirName of YEAR_PARTITIONED_DIRS) {
    const dirPath = path.join(wikiDir, dirName);
    if (!fs.existsSync(dirPath)) continue;

    for (const entry of fs.readdirSync(dirPath, { withFileTypes: true })) {
      if (!entry.isFile() || !entry.name.endsWith('.md') || entry.name === 'README.md') continue;
      const oldAbs = path.join(dirPath, entry.name);
      const content = fs.readFileSync(oldAbs, 'utf-8');
      const parsed = parseFrontmatter(content);
      const year = inferEntityYear(dirName, oldAbs, parsed?.frontmatter || {});
      const newAbs = path.join(dirPath, year, entry.name);
      const oldRel = path.relative(wikiDir, oldAbs);
      const newRel = path.relative(wikiDir, newAbs);

      if (fs.existsSync(newAbs)) {
        manualReview.push(
          `[${oldRel}] Cannot move to [${newRel}] because target already exists — resolve manually.`
        );
        continue;
      }

      moves.push({ dirName, year, oldAbs, newAbs, oldRel, newRel });
      movedAbsMap.set(oldAbs, newAbs);
      movedSlugMap.set(oldRel.replace(/\.md$/, ''), newRel.replace(/\.md$/, ''));
    }
  }

  if (moves.length === 0) {
    return { modifiedFiles, manualReview };
  }

  const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const rewriteFrontmatterTargets = yamlText => {
    let updated = yamlText;
    for (const [oldSlug, newSlug] of movedSlugMap.entries()) {
      const re = new RegExp(`(["'\\s]|^)(${escapeRe(oldSlug)}(?:\\.md)?)(?=["'\\s,#]|$)`, 'g');
      updated = updated.replace(re, (full, prefix, matched) => {
        const hadExt = matched.endsWith('.md');
        return `${prefix}${hadExt ? `${newSlug}.md` : newSlug}`;
      });
    }
    return updated;
  };

  // 2. Process all wiki entity files (both moved and unmoved)
  const entityDirs = getEntityDirs(wikiDir);
  const allFiles = [];
  for (const { dir } of entityDirs) {
    allFiles.push(...getAllMarkdownFiles(path.join(wikiDir, dir)));
  }

  for (const filePath of allFiles) {
    const isMoved = movedAbsMap.has(filePath);
    const targetFilePath = isMoved ? movedAbsMap.get(filePath) : filePath;
    const oldDir = path.dirname(filePath);
    const newDir = path.dirname(targetFilePath);
    const oldRel = path.relative(wikiDir, filePath);
    const newRel = path.relative(wikiDir, targetFilePath);

    const originalContent = fs.readFileSync(filePath, 'utf-8');
    const split = splitRawFrontmatter(originalContent);
    const changes = [];

    let yamlText = split ? split.yamlLines.join(split.eol) : '';
    let bodyText = split ? split.body : originalContent;

    if (split) {
      const nextYaml = rewriteFrontmatterTargets(yamlText);
      if (nextYaml !== yamlText) {
        yamlText = nextYaml;
        changes.push('updated frontmatter references to year-partitioned paths');
      }
    }

    const linkResult = rewriteMarkdownLinksInBody(bodyText, cleanPath => {
      const resolvedOldTarget = path.resolve(oldDir, cleanPath);
      if (!isInsideDir(wikiDir, resolvedOldTarget)) return null;
      const finalTargetAbs = movedAbsMap.get(resolvedOldTarget) || resolvedOldTarget;
      // Only rewrite if this file moved OR its target moved
      if (!isMoved && !movedAbsMap.has(resolvedOldTarget)) return null;
      return path.relative(newDir, finalTargetAbs);
    });

    if (linkResult.changed) {
      bodyText = linkResult.body;
      changes.push(
        isMoved
          ? 'adjusted relative Markdown links for YYYY/ subfolder depth'
          : 'rewrote inbound Markdown links to year-partitioned path'
      );
    }

    if (isMoved) {
      changes.unshift(`moved ${oldRel} -> ${newRel}`);
    }

    if (changes.length > 0) {
      const finalContent = split
        ? `${split.bom}${split.openFence}${yamlText}${split.closeFence}${bodyText}`
        : bodyText;

      if (!dryRun) {
        if (isMoved) {
          fs.mkdirSync(newDir, { recursive: true });
          fs.writeFileSync(targetFilePath, finalContent, 'utf-8');
          fs.unlinkSync(filePath);
        } else {
          fs.writeFileSync(filePath, finalContent, 'utf-8');
        }
      }

      modifiedFiles.push({ path: isMoved ? newRel : oldRel, changes });
    }
  }

  return { modifiedFiles, manualReview };
}

/**
 * Ordered registry of all framework data migrations.
 * To support future releases (e.g. 2.1.0, 3.0.0), append a new entry here.
 * Each migration runs when `fromVersion < targetVersion <= toVersion` (or with `--all`).
 */
export const MIGRATIONS = [
  {
    id: '2.0.0-schema-hardening',
    targetVersion: '2.0.0',
    description:
      'Enforce 8 Universal Base fields, map legacy status values to binding 6-value enum, remove duplicated emails/phones from aliases, deduplicate domain relations, and ensure ## Timeline below ---.',
    run: migrateTo2_0_0SchemaHardening
  },
  {
    id: '2.0.0-year-partition-meetings-events',
    targetVersion: '2.0.0',
    description:
      'Partition flat meetings/ and events/ files into YYYY/ subfolders and rewrite outbound/inbound relative links and frontmatter references.',
    run: migrateTo2_0_0YearPartition
  }
];

function readVersionMetadata(wikiDir) {
  const versionPath = path.join(wikiDir, '.version');
  if (!fs.existsSync(versionPath)) return null;
  try {
    return JSON.parse(fs.readFileSync(versionPath, 'utf-8'));
  } catch {
    return null;
  }
}

function resolveDefaultTargetVersion(wikiDir) {
  try {
    const workspaceRoot = getWorkspaceRoot(wikiDir);
    const versionJsonPath = path.join(workspaceRoot, 'version.json');
    if (fs.existsSync(versionJsonPath)) {
      const parsed = JSON.parse(fs.readFileSync(versionJsonPath, 'utf-8'));
      if (parsed.version) return parsed.version;
    }
  } catch {
    // ignore
  }
  return MIGRATIONS.length > 0 ? MIGRATIONS[MIGRATIONS.length - 1].targetVersion : '0.0.0';
}

/**
 * Selects migrations applicable for transitioning from `fromVersion` to `toVersion`,
 * skipping already-applied migration IDs unless `runAll` is true.
 */
export function selectMigrations({
  fromVersion = '0.0.0',
  toVersion,
  appliedMigrations = [],
  runAll = false
} = {}) {
  const appliedSet = new Set(Array.isArray(appliedMigrations) ? appliedMigrations : []);
  return MIGRATIONS.filter(m => {
    if (runAll) return true;
    if (appliedSet.has(m.id)) return false;
    const aboveFrom = compareSemver(m.targetVersion, fromVersion) > 0;
    const withinTo = !toVersion || compareSemver(m.targetVersion, toVersion) <= 0;
    return aboveFrom && withinTo;
  });
}

/**
 * Executes pending versioned migrations against wikiDir.
 */
export function runMigrations(
  wikiDir,
  {
    fromVersion,
    toVersion,
    dryRun = false,
    runAll = false,
    silent = false
  } = {}
) {
  const log = (...args) => {
    if (!silent) console.log(...args);
  };

  const meta = readVersionMetadata(wikiDir);
  const installed = getInstalledVersion(wikiDir);
  const effectiveFrom =
    fromVersion ||
    meta?.schema_version ||
    (meta?.version ? meta.version : '0.0.0');
  const effectiveTo = toVersion || resolveDefaultTargetVersion(wikiDir);
  const previouslyApplied = Array.isArray(meta?.applied_migrations) ? meta.applied_migrations : [];

  const pending = selectMigrations({
    fromVersion: effectiveFrom,
    toVersion: effectiveTo,
    appliedMigrations: previouslyApplied,
    runAll
  });

  log(
    `🔄 Rainbow LLM Wiki Migration Runner (${dryRun ? 'DRY RUN' : 'APPLY'}) — ${wikiDir}`
  );
  log(`   From: v${effectiveFrom} -> To: v${effectiveTo} | Pending migrations: ${pending.length}\n`);

  const executed = [];
  const allManualReview = [];
  let totalFilesModified = 0;

  for (const migration of pending) {
    log(`▶ Running [${migration.id}] (target v${migration.targetVersion}): ${migration.description}`);
    const outcome = migration.run(wikiDir, { dryRun, fromVersion: effectiveFrom, toVersion: effectiveTo });
    totalFilesModified += outcome.modifiedFiles.length;
    allManualReview.push(...outcome.manualReview);

    for (const file of outcome.modifiedFiles) {
      log(`   - ${dryRun ? '[would update]' : '[updated]'} ${file.path}: ${file.changes.join('; ')}`);
    }
    if (outcome.modifiedFiles.length === 0) {
      log(`   - No entity files required modification.`);
    }

    executed.push({
      id: migration.id,
      targetVersion: migration.targetVersion,
      modifiedCount: outcome.modifiedFiles.length,
      modifiedFiles: outcome.modifiedFiles,
      manualReview: outcome.manualReview
    });
  }

  // Persist migration state into .version and append log.md when applying
  if (!dryRun && pending.length > 0) {
    if (meta) {
      const mergedApplied = Array.from(
        new Set([...previouslyApplied, ...pending.map(m => m.id)])
      );
      const updatedMeta = {
        ...meta,
        schema_version: effectiveTo,
        applied_migrations: mergedApplied
      };
      fs.writeFileSync(
        path.join(wikiDir, '.version'),
        JSON.stringify(updatedMeta, null, 2) + '\n',
        'utf-8'
      );
    }

    if (totalFilesModified > 0) {
      const logPath = path.join(wikiDir, 'log.md');
      if (!fs.existsSync(logPath)) {
        fs.writeFileSync(logPath, '# Knowledge Base Event Log\n\n', 'utf-8');
      }
      const ids = pending.map(m => m.id).join(', ');
      const logEntry = `- **${todayIso()}** | \`MIGRATE\` | \`.\` — Applied migration(s) [${ids}]: updated ${totalFilesModified} file(s).\n`;
      fs.appendFileSync(logPath, logEntry, 'utf-8');
    }
  }

  if (allManualReview.length > 0) {
    log(`\n⚠️  Items requiring manual review (${allManualReview.length}):`);
    for (const item of allManualReview) {
      log(`   - ${item}`);
    }
  }

  log(
    `\n✅ Migration ${dryRun ? 'dry-run' : 'run'} complete (${executed.length} migration(s), ${totalFilesModified} file(s) ${dryRun ? 'would be updated' : 'updated'}).`
  );

  return {
    wikiDir,
    dryRun,
    fromVersion: effectiveFrom,
    toVersion: effectiveTo,
    installedVersion: installed.version,
    executed,
    totalFilesModified,
    manualReview: allManualReview
  };
}

function parseCliArgs(argv) {
  const opts = { dryRun: false, runAll: false, list: false, json: false, help: false };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--dry-run') opts.dryRun = true;
    else if (arg === '--all') opts.runAll = true;
    else if (arg === '--list') opts.list = true;
    else if (arg === '--json') opts.json = true;
    else if (arg === '--help' || arg === '-h') opts.help = true;
    else if (arg === '--from' && i + 1 < argv.length) opts.fromVersion = argv[++i];
    else if (arg === '--to' && i + 1 < argv.length) opts.toVersion = argv[++i];
  }
  return opts;
}

function printUsage() {
  console.log(`🔄 Rainbow LLM Wiki Versioned Migration Runner

Usage:
  bun \${RAINBOW_WIKI_PATH}/.scripts/migrate.mjs [options]

Options:
  --from <ver>   Source schema version (default: .version schema_version/version or 0.0.0)
  --to <ver>     Target schema version (default: workspace version.json or latest migration)
  --dry-run      Preview all changes without modifying any files
  --all          Run all registered migrations idempotently regardless of .version
  --list         List all registered migrations and their applied status
  --json         Output machine-readable JSON
  -h, --help     Show this help message`);
}

if (isMainModule(import.meta)) {
  try {
    const opts = parseCliArgs(process.argv.slice(2));
    if (opts.help) {
      printUsage();
      process.exit(0);
    }

    const wikiDir = getWikiDir();

    if (opts.list) {
      const meta = readVersionMetadata(wikiDir);
      const appliedSet = new Set(Array.isArray(meta?.applied_migrations) ? meta.applied_migrations : []);
      const rows = MIGRATIONS.map(m => ({
        id: m.id,
        targetVersion: m.targetVersion,
        applied: appliedSet.has(m.id),
        description: m.description
      }));
      if (opts.json) {
        console.log(JSON.stringify({ wikiDir, migrations: rows }, null, 2));
      } else {
        console.log(`📋 Registered Migrations (${rows.length}):`);
        for (const r of rows) {
          console.log(`  - [${r.applied ? 'applied' : 'pending'}] ${r.id} (v${r.targetVersion}) — ${r.description}`);
        }
      }
      process.exit(0);
    }

    const report = runMigrations(wikiDir, {
      fromVersion: opts.fromVersion,
      toVersion: opts.toVersion,
      dryRun: opts.dryRun,
      runAll: opts.runAll,
      silent: opts.json
    });

    if (opts.json) {
      console.log(JSON.stringify(report, null, 2));
    }
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

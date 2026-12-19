#!/usr/bin/env node

import fs from 'fs';
import path from 'path';
import { getWikiDir, isMainModule } from './resolve-brain.mjs';
import {
  getEntityDirs,
  getAllMarkdownFiles,
  parseFrontmatter,
  collectEntityLookupKeys
} from './lib.mjs';

function escapeMarkdownLinkText(text) {
  return String(text).replace(/[\r\n]+/g, ' ').replace(/([\[\]])/g, '\\$1').trim();
}

function sanitizeInlineSummary(text) {
  return String(text).replace(/[\r\n]+/g, ' ').trim();
}

/**
 * Generates a domain-aware fallback summary when an entity has no executive summary blockquote.
 */
export function deriveFallbackSummary(fm = {}) {
  const type = String(fm.type || '').toLowerCase();
  if (type === 'person' || fm.role) {
    if (fm.role) return `${fm.role}${fm.company ? ` at ${fm.company}` : ''}`;
    if (fm.company) return `Affiliated with ${fm.company}`;
  }
  if (type === 'company') {
    const parts = [fm.stage, fm.industry].filter(Boolean);
    if (parts.length > 0) return parts.join(' — ');
  }
  if (type === 'school') {
    const levels = Array.isArray(fm.class_levels) && fm.class_levels.length > 0
      ? ` (${fm.class_levels.join(', ')})`
      : '';
    if (fm.city) return `School in ${fm.city}${levels}`;
  }
  if (type === 'project') {
    const parts = [fm.status ? `Status: ${fm.status}` : null, fm.owner ? `Owner: ${fm.owner}` : null].filter(Boolean);
    if (parts.length > 0) return parts.join(' | ');
  }
  if (type === 'event') {
    const parts = [fm.start_date, fm.location].filter(Boolean);
    if (parts.length > 0) return parts.join(' — ');
  }
  if (type === 'meeting' && fm.date) {
    return `Meeting on ${fm.date}`;
  }
  if (type === 'deal') {
    const parts = [fm.stage, fm.amount, fm.company].filter(Boolean);
    if (parts.length > 0) return parts.join(' — ');
  }
  if (type === 'concept' && fm.domain) {
    return `Concept in ${fm.domain}`;
  }
  if (type === 'idea' && fm.target_domain) {
    return `Idea for ${fm.target_domain}`;
  }
  return 'No summary provided';
}

/**
 * Rebuilds index.md and aliases.json inside wikiDir.
 */
export function buildIndex(wikiDir, { silent = false } = {}) {
  const log = (...args) => {
    if (!silent) console.log(...args);
  };

  log(`📚 Rebuilding Knowledge Base Index & Alias Map in: ${wikiDir}\n`);

  const aliasesMap = Object.create(null);
  const aliasCollisions = [];
  const entityDirs = getEntityDirs(wikiDir);

  const registerAlias = (key, relPath) => {
    if (!key) return;
    if (Object.prototype.hasOwnProperty.call(aliasesMap, key)) {
      if (aliasesMap[key] !== relPath) {
        aliasCollisions.push(
          `Alias collision "${key}" kept for [${aliasesMap[key]}], skipped for [${relPath}]`
        );
      }
      return;
    }
    aliasesMap[key] = relPath;
  };

  let indexContent = `# Knowledge Base Index\n\n> Automatically generated via \`bun \${RAINBOW_WIKI_PATH}/.scripts/index.mjs\`.\n> Last updated: ${new Date().toISOString().split('T')[0]}\n\n---\n\n`;

  let totalCount = 0;

  for (const section of entityDirs) {
    const dirPath = path.join(wikiDir, section.dir);
    const files = getAllMarkdownFiles(dirPath);
    const isArchived = section.dir === 'archive';
    indexContent += `## ${section.title}\n`;

    if (files.length === 0) {
      indexContent += isArchived ? `*No archived entries.*\n\n` : `*No active entries.*\n\n`;
      continue;
    }

    files.sort((a, b) => path.relative(wikiDir, a).localeCompare(path.relative(wikiDir, b)));

    for (const file of files) {
      totalCount++;
      const relPath = path.relative(wikiDir, file);
      const content = fs.readFileSync(file, 'utf-8');
      const parsed = parseFrontmatter(content);
      const fm = parsed?.frontmatter || {};

      const rawTitle = fm.title || path.basename(file, '.md');
      const title = escapeMarkdownLinkText(rawTitle);
      const summary = sanitizeInlineSummary(parsed?.summary || deriveFallbackSummary(fm));

      indexContent += `- [${title}](${relPath}) — ${summary}\n`;

      // Register normalized lookup keys only for active (non-archived) entities
      if (!isArchived) {
        const lookupKeys = collectEntityLookupKeys(fm, rawTitle);
        for (const { key } of lookupKeys) {
          registerAlias(key, relPath);
        }
      }
    }
    indexContent += `\n`;
  }

  if (aliasCollisions.length > 0) {
    log(`⚠️  Alias Collisions (${aliasCollisions.length}):`);
    aliasCollisions.forEach(c => log(`   - ${c}`));
    log('');
  }

  // Sort keys deterministically for clean diffs
  const sortedAliases = Object.create(null);
  for (const key of Object.keys(aliasesMap).sort((a, b) => a.localeCompare(b))) {
    sortedAliases[key] = aliasesMap[key];
  }

  // Write index.md
  fs.writeFileSync(path.join(wikiDir, 'index.md'), indexContent, 'utf-8');
  log(`✅ Generated index.md with ${totalCount} indexed entities.`);

  // Write aliases.json
  const aliasCount = Object.keys(sortedAliases).length;
  fs.writeFileSync(
    path.join(wikiDir, 'aliases.json'),
    JSON.stringify(sortedAliases, null, 2) + '\n',
    'utf-8'
  );
  log(`✅ Generated aliases.json with ${aliasCount} alias entries.`);

  return { totalCount, aliasCount, aliasCollisions, aliasesMap: sortedAliases };
}

if (isMainModule(import.meta)) {
  try {
    const wikiDir = getWikiDir();
    buildIndex(wikiDir);
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

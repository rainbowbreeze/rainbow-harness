#!/usr/bin/env node

import fs from 'fs';
import path from 'path';
import { getWikiDir, isMainModule } from './resolve-brain.mjs';
import {
  CANONICAL_DIR_TYPES,
  YEAR_PARTITIONED_DIRS,
  DOMAIN_RELATION_FIELDS,
  UNIVERSAL_BASE_FIELDS,
  VALID_STATUSES,
  ALLOWED_ROOT_MD_FILES,
  getEntityDirs,
  getAllMarkdownFiles,
  parseFrontmatter,
  extractMarkdownLinks,
  hasTwoLayerSeparator,
  hasTimelineAfterSeparator,
  resolveRelationTarget,
  isInsideDir,
  isValidIsoDate,
  isKebabCase,
  normalizePhone,
  collectEntityLookupKeys
} from './lib.mjs';

const DATE_FIELDS = ['updated_at', 'date', 'start_date', 'end_date', 'patti_digitali_subscribed_at'];
const ARRAY_BASE_FIELDS = new Set(['aliases', 'tags', 'relations']);

/**
 * Validates all wiki entities, frontmatter schemas, lookup key uniqueness,
 * path containment, links, relations, and structural invariants.
 */
export function runLint(wikiDir, { silent = false } = {}) {
  const log = (...args) => {
    if (!silent) console.log(...args);
  };
  const errLog = (...args) => {
    if (!silent) console.error(...args);
  };

  log(`🔍 Running Knowledge Base Linter targeting: ${wikiDir}\n`);
  const errors = [];
  const warnings = [];

  const lookupKeyMap = new Map(); // normalized key -> { relPath, source }

  // 1. Validate ${RAINBOW_WIKI_PATH}/.version metadata file if present
  const versionFilePath = path.join(wikiDir, '.version');
  if (fs.existsSync(versionFilePath)) {
    try {
      const versionContent = fs.readFileSync(versionFilePath, 'utf-8');
      const versionData = JSON.parse(versionContent);
      if (!versionData.version) {
        errors.push(`[.version] Missing mandatory field "version" in ${versionFilePath}`);
      }
    } catch (err) {
      errors.push(`[.version] Malformed JSON in ${versionFilePath}: ${err.message}`);
    }
  } else {
    warnings.push(
      `[.version] Version file missing at ${versionFilePath}. Consider running a framework update.`
    );
  }

  // 1b. Validate ${RAINBOW_WIKI_PATH}/graph.json cache file if present
  const graphJsonPath = path.join(wikiDir, 'graph.json');
  if (fs.existsSync(graphJsonPath)) {
    try {
      const graphData = JSON.parse(fs.readFileSync(graphJsonPath, 'utf-8'));
      if (!graphData || typeof graphData.nodes !== 'object' || !Array.isArray(graphData.edges)) {
        errors.push(`[graph.json] Invalid schema in ${graphJsonPath} (regenerate via graph.mjs).`);
      }
    } catch (err) {
      errors.push(`[graph.json] Malformed JSON in ${graphJsonPath}: ${err.message}`);
    }
  }

  // 2. Check for misplaced entity .md files directly in wikiDir root
  if (fs.existsSync(wikiDir)) {
    for (const entry of fs.readdirSync(wikiDir, { withFileTypes: true })) {
      if (entry.isFile() && entry.name.endsWith('.md') && !ALLOWED_ROOT_MD_FILES.has(entry.name)) {
        errors.push(
          `[${entry.name}] Misplaced Markdown file in wiki root — walk RESOLVER.md and move into a domain directory.`
        );
      }
    }
  }

  const entityDirs = getEntityDirs(wikiDir);
  let entityCount = 0;

  // 3. Check inbox backlog (temporary staging invariant)
  const inboxFiles = getAllMarkdownFiles(path.join(wikiDir, 'inbox'));
  if (inboxFiles.length > 0) {
    warnings.push(
      `[inbox] ${inboxFiles.length} unclassified item(s) waiting in inbox/ — walk RESOLVER.md to refile.`
    );
  }

  for (const { dir: dirName } of entityDirs) {
    const dirPath = path.join(wikiDir, dirName);
    const files = getAllMarkdownFiles(dirPath);
    const isArchived = dirName === 'archive';
    const expectedType = CANONICAL_DIR_TYPES[dirName] || null;
    const domainIds = new Set();

    for (const filePath of files) {
      entityCount++;
      const relPath = path.relative(wikiDir, filePath);
      const content = fs.readFileSync(filePath, 'utf-8');
      const parsed = parseFrontmatter(content);

      if (!parsed) {
        errors.push(`[${relPath}] Missing or malformed YAML frontmatter.`);
        continue;
      }

      const { frontmatter, body } = parsed;

      // 4. Check ALL 8 Universal Base Schema Mandatory Fields
      for (const field of UNIVERSAL_BASE_FIELDS) {
        const value = frontmatter[field];
        if (ARRAY_BASE_FIELDS.has(field)) {
          if (!Array.isArray(value)) {
            errors.push(
              `[${relPath}] Mandatory Universal Base field "${field}" must be a YAML array (use [] if empty).`
            );
          }
        } else if (value === undefined || value === null || String(value).trim() === '') {
          errors.push(`[${relPath}] Missing mandatory Universal Base field: "${field}"`);
        }
      }

      // 5. Enforce binding status enum
      if (frontmatter.status !== undefined && frontmatter.status !== null && String(frontmatter.status).trim() !== '') {
        const statusStr = String(frontmatter.status).trim();
        if (!VALID_STATUSES.has(statusStr)) {
          errors.push(
            `[${relPath}] Invalid status "${statusStr}". Allowed values: ${Array.from(VALID_STATUSES).join(', ')}.`
          );
        }
      }

      // 6. Enforce type <-> directory coherence for canonical permanent domains
      if (expectedType && frontmatter.type && String(frontmatter.type).trim() !== expectedType) {
        errors.push(
          `[${relPath}] Type "${frontmatter.type}" does not match directory "${dirName}/" (expected "${expectedType}").`
        );
      }

      // 6b. Enforce YYYY/ year-partitioning for chronological domains (meetings/, events/)
      if (YEAR_PARTITIONED_DIRS.has(dirName)) {
        const relInDomain = path.relative(dirPath, filePath);
        const yearMatch = relInDomain.match(/^(\d{4})\/[^/]+\.md$/);
        if (!yearMatch) {
          errors.push(
            `[${relPath}] Chronological domain "${dirName}/" requires year-partitioned path "${dirName}/YYYY/<slug>.md" (e.g. "${dirName}/2026/${path.basename(filePath)}").`
          );
        } else {
          const folderYear = yearMatch[1];
          const primaryDate =
            dirName === 'meetings' ? frontmatter.date : frontmatter.start_date;
          const dateYearMatch =
            typeof primaryDate === 'string' && isValidIsoDate(primaryDate.trim())
              ? primaryDate.trim().slice(0, 4)
              : path.basename(filePath, '.md').match(/^(\d{4})-/)?.[1] || null;
          if (dateYearMatch && dateYearMatch !== folderYear) {
            warnings.push(
              `[${relPath}] Folder year "${folderYear}" does not match entity date year "${dateYearMatch}".`
            );
          }
        }
      }

      // 7. Enforce kebab-case lowercase ID and filename match
      const expectedId = path.basename(filePath, '.md');
      if (frontmatter.id) {
        const idStr = String(frontmatter.id).trim();
        domainIds.add(idStr);
        if (!isKebabCase(idStr)) {
          errors.push(
            `[${relPath}] ID "${idStr}" must be lowercase kebab-case (matching /^[a-z0-9]+(?:-[a-z0-9]+)*$/).`
          );
        }
        if (idStr !== expectedId) {
          errors.push(
            `[${relPath}] ID "${idStr}" does not match filename slug "${expectedId}".`
          );
        }
      }

      // 8. Validate real calendar dates across date fields
      for (const dateField of DATE_FIELDS) {
        const rawDate = frontmatter[dateField];
        if (rawDate !== undefined && rawDate !== null && String(rawDate).trim() !== '') {
          const dateStr = String(rawDate).trim();
          if (!isValidIsoDate(dateStr)) {
            errors.push(
              `[${relPath}] Field "${dateField}" ("${dateStr}") is not a valid YYYY-MM-DD calendar date.`
            );
          }
        }
      }
      if (
        frontmatter.start_date &&
        frontmatter.end_date &&
        isValidIsoDate(String(frontmatter.start_date).trim()) &&
        isValidIsoDate(String(frontmatter.end_date).trim()) &&
        String(frontmatter.end_date).trim() < String(frontmatter.start_date).trim()
      ) {
        errors.push(
          `[${relPath}] Field "end_date" ("${frontmatter.end_date}") precedes "start_date" ("${frontmatter.start_date}").`
        );
      }

      // 9. Strict uniqueness across active entities for id, title, aliases, emails, phones
      if (!isArchived) {
        const lookupKeys = collectEntityLookupKeys(frontmatter, expectedId);
        for (const { key, source, raw } of lookupKeys) {
          if (lookupKeyMap.has(key)) {
            const existing = lookupKeyMap.get(key);
            errors.push(
              `[${relPath}] Duplicate lookup identifier "${raw}" (${source}) collides with [${existing.relPath}] (${existing.source}).`
            );
          } else {
            lookupKeyMap.set(key, { relPath, source });
          }
        }
      }

      // 10. Warn if emails/phones are duplicated inside aliases
      if (Array.isArray(frontmatter.aliases)) {
        const contactNorms = new Set();
        if (Array.isArray(frontmatter.emails)) {
          for (const e of frontmatter.emails) {
            const n = String(e || '').toLowerCase().trim();
            if (n) contactNorms.add(n);
          }
        }
        if (Array.isArray(frontmatter.phones)) {
          for (const p of frontmatter.phones) {
            const n = String(p || '').toLowerCase().trim();
            const np = normalizePhone(String(p || ''));
            if (n) contactNorms.add(n);
            if (np) contactNorms.add(np);
          }
        }
        for (const alias of frontmatter.aliases) {
          const normAlias = String(alias || '').toLowerCase().trim();
          const normPhoneAlias = normalizePhone(String(alias || ''));
          if (contactNorms.has(normAlias) || (normPhoneAlias && contactNorms.has(normPhoneAlias))) {
            warnings.push(
              `[${relPath}] Alias "${alias}" duplicates a value already listed in emails/phones (omit it from aliases).`
            );
          }
        }
      }

      // 11. Validate domain relation fields & explicit frontmatter relations (Single Source of Truth)
      const domainRelationTargets = new Set();
      for (const { field, requireSlashPath } of DOMAIN_RELATION_FIELDS) {
        const val = frontmatter[field];
        if (val === undefined || val === null) continue;
        const items = Array.isArray(val) ? val : [val];
        for (const raw of items) {
          if (typeof raw !== 'string') continue;
          const targetStr = raw.trim();
          if (!targetStr) continue;
          if (requireSlashPath && !targetStr.includes('/')) continue;

          const resolved = resolveRelationTarget(wikiDir, targetStr);
          if (!resolved || !resolved.isInsideWiki) {
            errors.push(
              `[${relPath}] Field "${field}" target "${targetStr}" escapes wiki directory (path traversal blocked).`
            );
            continue;
          }
          domainRelationTargets.add(resolved.relPath);
          if (resolved.relPath === relPath) {
            errors.push(`[${relPath}] Self-referencing target in field "${field}": "${targetStr}".`);
            continue;
          }
          if (!isArchived && resolved.relPath.startsWith('archive' + path.sep)) {
            warnings.push(
              `[${relPath}] Active entity links via field "${field}" to archived target: "${targetStr}".`
            );
          }
          if (!resolved.exists) {
            const msg = `[${relPath}] Unresolved target in field "${field}": "${targetStr}"`;
            if (isArchived) warnings.push(msg);
            else errors.push(msg);
          }
        }
      }

      if (Array.isArray(frontmatter.relations)) {
        const seenRelations = new Set();
        for (const rel of frontmatter.relations) {
          if (!rel || typeof rel !== 'object' || !rel.target || typeof rel.target !== 'string') {
            errors.push(
              `[${relPath}] Malformed entry in "relations" (expected object with "target" and "type").`
            );
            continue;
          }
          if (!rel.type || typeof rel.type !== 'string' || rel.type.trim() === '') {
            errors.push(`[${relPath}] Relation to "${rel.target}" is missing "type".`);
          }

          const resolved = resolveRelationTarget(wikiDir, rel.target);
          if (!resolved || !resolved.isInsideWiki) {
            errors.push(
              `[${relPath}] Relation target "${rel.target}" escapes wiki directory (path traversal blocked).`
            );
            continue;
          }

          if (domainRelationTargets.has(resolved.relPath)) {
            warnings.push(
              `[${relPath}] Relation to "${rel.target}" duplicates a target already declared in a domain field (omit redundant entry from "relations").`
            );
          }

          const relSig = `${resolved.relPath}::${String(rel.type || '').trim()}`;
          if (seenRelations.has(relSig)) {
            warnings.push(
              `[${relPath}] Duplicate relation entry to "${rel.target}" (type: "${rel.type || ''}").`
            );
          } else {
            seenRelations.add(relSig);
          }

          if (resolved.relPath === relPath) {
            errors.push(`[${relPath}] Self-referencing relation target: "${rel.target}".`);
            continue;
          }

          if (!isArchived && resolved.relPath.startsWith('archive' + path.sep)) {
            warnings.push(
              `[${relPath}] Active entity links via relation to archived target: "${rel.target}".`
            );
          }

          if (!resolved.exists) {
            const msg = `[${relPath}] Unresolved relation target: "${rel.target}"`;
            if (isArchived) warnings.push(msg);
            else errors.push(msg);
          }
        }
      }

      // 12. Two-Layer separator (---) AND ## Timeline section below it
      if (!hasTwoLayerSeparator(body)) {
        const msg = `[${relPath}] Missing two-layer divider (---) separating Compiled Truth from Timeline.`;
        if (isArchived) warnings.push(msg);
        else errors.push(msg);
      } else if (!hasTimelineAfterSeparator(body)) {
        const msg = `[${relPath}] Missing "## Timeline" heading below the two-layer divider (---).`;
        if (isArchived) warnings.push(msg);
        else errors.push(msg);
      }

      // 13. Markdown Link Integrity (ignoring code blocks and inline code)
      const links = extractMarkdownLinks(body);
      for (const link of links) {
        if (link.isExternal || link.isAnchorOnly || !link.cleanPath) continue;
        const targetAbs = path.resolve(path.dirname(filePath), link.cleanPath);

        if (!isInsideDir(wikiDir, targetAbs)) {
          errors.push(
            `[${relPath}] Relative link "${link.target}" escapes wiki directory (path traversal blocked).`
          );
          continue;
        }

        if (targetAbs === filePath && !link.target.includes('#')) {
          warnings.push(`[${relPath}] Self-referencing Markdown link: "${link.target}".`);
        }

        if (!fs.existsSync(targetAbs)) {
          const msg = `[${relPath}] Broken relative link: "${link.target}"`;
          if (isArchived) warnings.push(msg);
          else errors.push(msg);
        }
      }
    }

    // 14. Check for orphaned .raw/ sidecars in domains that have a .raw directory
    const rawDir = path.join(dirPath, '.raw');
    if (fs.existsSync(rawDir) && fs.statSync(rawDir).isDirectory()) {
      for (const rawEntry of fs.readdirSync(rawDir, { withFileTypes: true })) {
        if (!rawEntry.isFile() || rawEntry.name.startsWith('.')) continue;
        const matchesEntity = Array.from(domainIds).some(
          id => rawEntry.name === id || rawEntry.name.startsWith(`${id}-`) || rawEntry.name.startsWith(`${id}.`)
        );
        if (!matchesEntity) {
          warnings.push(
            `[${dirName}/.raw/${rawEntry.name}] Orphaned raw sidecar with no matching entity slug in ${dirName}/.`
          );
        }
      }
    }
  }

  log(`Scanned ${entityCount} entity file(s) across ${entityDirs.length} domain(s).`);

  if (warnings.length > 0) {
    log(`\n⚠️  Warnings (${warnings.length}):`);
    warnings.forEach(w => log(`   - ${w}`));
  }

  if (errors.length > 0) {
    errLog(`\n❌ Errors (${errors.length}):`);
    errors.forEach(e => errLog(`   - ${e}`));
    errLog('\n❌ Lint check failed.');
  } else {
    log('\n✅ All lint checks passed successfully!');
  }

  return { errors, warnings, entityCount, domainCount: entityDirs.length };
}

if (isMainModule(import.meta)) {
  try {
    const wikiDir = getWikiDir();
    const result = runLint(wikiDir);
    if (result.errors.length > 0) {
      process.exit(1);
    }
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

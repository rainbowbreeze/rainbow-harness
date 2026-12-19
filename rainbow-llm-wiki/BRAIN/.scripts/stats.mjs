#!/usr/bin/env node

import fs from 'fs';
import path from 'path';
import { getWikiDir, isMainModule } from './resolve-brain.mjs';
import {
  getEntityDirs,
  getAllMarkdownFiles,
  parseFrontmatter,
  extractTimelineSection,
  buildGraphModel
} from './lib.mjs';

const TIMELINE_ENTRY_RE = /^-\s+\*\*\d{4}-\d{2}-\d{2}\*\*/gm;

/**
 * Computes knowledge base metrics using the unified graph model (matching graph.mjs).
 */
export function runStats(wikiDir, { silent = false } = {}) {
  const log = (...args) => {
    if (!silent) console.log(...args);
  };

  log(`📊 Computing Knowledge Base Metrics for: ${wikiDir}\n`);

  const countsByDir = {};
  const entityDirs = getEntityDirs(wikiDir);
  let totalEntities = 0;
  let totalTimelineEntries = 0;

  for (const { dir } of entityDirs) {
    const dirFiles = getAllMarkdownFiles(path.join(wikiDir, dir));
    countsByDir[dir] = dirFiles.length;
    totalEntities += dirFiles.length;

    for (const file of dirFiles) {
      const content = fs.readFileSync(file, 'utf-8');
      const parsed = parseFrontmatter(content);
      const body = parsed ? parsed.body : content;
      const timelineSection = extractTimelineSection(body);
      if (timelineSection) {
        const matches = timelineSection.match(TIMELINE_ENTRY_RE);
        if (matches) totalTimelineEntries += matches.length;
      }
    }
  }

  // Reuse unified graph model so active entity, edge, typed relation, and orphan counts match graph.mjs
  const graph = buildGraphModel(wikiDir);
  const activeEntities = graph.nodes.size;
  const uniqueEdges = graph.edges.length;
  const typedEdges = graph.typedEdgeCount;
  const orphanCount = graph.orphans.length;
  const linkDensity = activeEntities > 0 ? Number((uniqueEdges / activeEntities).toFixed(2)) : 0;
  const inboxBacklog = countsByDir['inbox'] || 0;

  const padWidth = Math.max(16, ...Object.keys(countsByDir).map(d => d.length));

  log('📂 Entities by Domain:');
  for (const [dir, count] of Object.entries(countsByDir)) {
    log(`   - ${dir.padEnd(padWidth)} : ${count}`);
  }

  log('\n📈 System Totals:');
  log(`   - Total Entities        : ${totalEntities} (${activeEntities} active)`);
  log(`   - Total Timeline Events : ${totalTimelineEntries}`);
  log(`   - Unique Graph Edges    : ${uniqueEdges} (${typedEdges} typed via frontmatter)`);
  log(`   - Link Density          : ${linkDensity.toFixed(2)} edges/active entity`);
  log(`   - Orphan Entities       : ${orphanCount}`);
  log(`   - Inbox Backlog         : ${inboxBacklog} items`);
  log('\n✅ Stats computed successfully.');

  return {
    countsByDir,
    totalEntities,
    activeEntities,
    totalTimelineEntries,
    uniqueEdges,
    typedEdges,
    linkDensity,
    orphanCount,
    inboxBacklog
  };
}

if (isMainModule(import.meta)) {
  try {
    const wikiDir = getWikiDir();
    runStats(wikiDir);
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

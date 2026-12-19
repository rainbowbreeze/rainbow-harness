#!/usr/bin/env node

/**
 * @file query.mjs
 * @description Compact CLI query utility for Rainbow LLM Wiki.
 * Allows agents to query lookup keys, backlinks, neighbors, open threads,
 * Compiled Truth slices (--truth), active full-text search (--search),
 * tags, domains, and orphans without loading entire index/graph files into context.
 * Automatically reuses `graph.json` when fresh (mtime-verified) for fast graph queries.
 */

import fs from 'fs';
import path from 'path';
import { getWikiDir, isMainModule } from './resolve-brain.mjs';
import {
  buildGraphModel,
  loadCachedGraphModel,
  parseFrontmatter,
  stripMarkdownCode,
  splitCompiledTruthAndBelow,
  extractTimelineSection,
  collectEntityLookupKeys,
  normalizePhone,
  isPhoneLike,
  extractOpenThreads
} from './lib.mjs';

const TIMELINE_ENTRY_RE = /^-\s+\*\*\d{4}-\d{2}-\d{2}\*\*/gm;

function loadGraphForTopology(wikiDir) {
  return loadCachedGraphModel(wikiDir) || buildGraphModel(wikiDir);
}

function resolveEntityNode(wikiDir, graph, queryTerm) {
  const raw = String(queryTerm || '').trim();
  if (!raw) return null;

  // 1. Direct relPath match (with or without .md)
  const normalizedPath = raw.replace(/^\.\//, '');
  const withExt = normalizedPath.endsWith('.md') ? normalizedPath : `${normalizedPath}.md`;
  if (graph.nodes.has(normalizedPath)) return normalizedPath;
  if (graph.nodes.has(withExt)) return withExt;

  const normQuery = raw.toLowerCase();
  const phoneQuery = isPhoneLike(raw) ? normalizePhone(raw) : '';

  // 2. Fast match against cached node ids and titles
  for (const [relPath, node] of graph.nodes.entries()) {
    if (node.id.toLowerCase() === normQuery || node.title.toLowerCase() === normQuery) {
      return relPath;
    }
  }

  // 3. Fast match against aliases.json when graph was loaded from cache
  if (!graph.parsedCache) {
    const aliasesPath = path.join(wikiDir, 'aliases.json');
    if (fs.existsSync(aliasesPath)) {
      try {
        const aliases = JSON.parse(fs.readFileSync(aliasesPath, 'utf-8'));
        const byNorm = aliases[normQuery];
        if (byNorm && graph.nodes.has(byNorm)) return byNorm;
        if (phoneQuery && aliases[phoneQuery] && graph.nodes.has(aliases[phoneQuery])) {
          return aliases[phoneQuery];
        }
      } catch {
        // fall through to full scan
      }
    }
  }

  // 4. Full lookup-key scan across entity frontmatters
  const fullGraph = graph.parsedCache ? graph : buildGraphModel(wikiDir);
  for (const [relPath, { parsed }] of fullGraph.parsedCache.entries()) {
    const node = fullGraph.nodes.get(relPath);
    const keys = collectEntityLookupKeys(parsed?.frontmatter || {}, node?.title || '');
    for (const { key } of keys) {
      if (key === normQuery || (phoneQuery && key === phoneQuery)) {
        return relPath;
      }
    }
  }

  return null;
}

function summarizeNode(node) {
  return {
    path: node.relPath,
    id: node.id,
    type: node.type,
    title: node.title,
    status: node.status,
    tags: node.tags,
    summary: node.summary
  };
}

function truncateSnippet(line, maxLen = 160) {
  const clean = line.replace(/\s+/g, ' ').trim();
  if (clean.length <= maxLen) return clean;
  return `${clean.slice(0, maxLen - 1)}…`;
}

/**
 * Executes a structured query against wikiDir.
 */
export function runQuery(wikiDir, options = {}) {
  // 1. Compiled Truth reader (--truth <entity>): returns only frontmatter + Compiled Truth above ---
  if (options.truth !== undefined) {
    const graph = loadGraphForTopology(wikiDir);
    const targetRel = resolveEntityNode(wikiDir, graph, options.truth);
    if (!targetRel) {
      return { query: 'truth', target: options.truth, found: false };
    }
    const filePath = path.join(wikiDir, targetRel);
    const raw = fs.readFileSync(filePath, 'utf-8');
    const parsed = parseFrontmatter(raw);
    const body = parsed ? parsed.body : raw;
    const { hasDivider, compiledTruth } = splitCompiledTruthAndBelow(body);
    const timelineSection = extractTimelineSection(body);
    const timelineMatches = timelineSection ? timelineSection.match(TIMELINE_ENTRY_RE) : null;
    const timelineEventCount = timelineMatches ? timelineMatches.length : 0;

    return {
      query: 'truth',
      found: true,
      path: targetRel,
      title: parsed?.frontmatter?.title || path.basename(targetRel, '.md'),
      type: parsed?.frontmatter?.type || '',
      status: parsed?.frontmatter?.status || '',
      frontmatter: parsed?.frontmatter || {},
      compiledTruth,
      timelineEventCount,
      truncatedBelowDivider: hasDivider
    };
  }

  // 2. Full-text search (--search <keyword> [--scope truth|all] [--domain dir] [--tag tag] [--limit N])
  if (options.search !== undefined) {
    const rawQuery = String(options.search).trim();
    const normQuery = rawQuery.toLowerCase();
    const tokens = normQuery.split(/\s+/).filter(Boolean);
    const scope = options.scope === 'all' ? 'all' : 'truth';
    const domainFilter = options.domain
      ? String(options.domain).trim().replace(/\/+$/, '')
      : null;
    const tagFilter = options.tag ? String(options.tag).trim().toLowerCase() : null;
    const limit =
      Number.isFinite(options.limit) && options.limit > 0 ? Math.floor(options.limit) : 20;

    const graph = buildGraphModel(wikiDir);
    const hits = [];

    for (const [relPath, { parsed, content }] of graph.parsedCache.entries()) {
      const node = graph.nodes.get(relPath);
      if (domainFilter && relPath.split(path.sep)[0] !== domainFilter) continue;
      if (
        tagFilter &&
        !node.tags.some(t => String(t).trim().toLowerCase() === tagFilter)
      ) {
        continue;
      }

      const fm = parsed?.frontmatter || {};
      const body = parsed ? parsed.body : content;
      const { compiledTruth, belowDivider } = splitCompiledTruthAndBelow(body);
      const truthText = stripMarkdownCode(compiledTruth);
      const belowText = scope === 'all' ? stripMarkdownCode(belowDivider) : '';

      const metaText = [
        node.title,
        node.id,
        ...(Array.isArray(fm.aliases) ? fm.aliases : []),
        ...(Array.isArray(fm.tags) ? fm.tags : []),
        fm.role,
        fm.company,
        fm.city,
        fm.industry,
        fm.domain
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      const summaryLower = node.summary.toLowerCase();
      const truthLower = truthText.toLowerCase();
      const belowLower = belowText.toLowerCase();
      const combinedLower = `${metaText}\n${summaryLower}\n${truthLower}\n${belowLower}`;

      if (tokens.length === 0 || !tokens.every(tok => combinedLower.includes(tok))) {
        continue;
      }

      let score = 0;
      const matchedIn = new Set();

      if (metaText.includes(normQuery)) {
        score += 10;
        matchedIn.add('metadata');
      } else if (tokens.some(t => metaText.includes(t))) {
        score += 5;
        matchedIn.add('metadata');
      }
      if (summaryLower.includes(normQuery)) {
        score += 6;
        matchedIn.add('summary');
      } else if (tokens.some(t => summaryLower.includes(t))) {
        score += 3;
        matchedIn.add('summary');
      }
      if (truthLower.includes(normQuery)) {
        score += 4;
        matchedIn.add('compiled-truth');
      } else if (tokens.some(t => truthLower.includes(t))) {
        score += 2;
        matchedIn.add('compiled-truth');
      }
      if (scope === 'all' && belowLower) {
        if (belowLower.includes(normQuery)) {
          score += 2;
          matchedIn.add('below-divider');
        } else if (tokens.some(t => belowLower.includes(t))) {
          score += 1;
          matchedIn.add('below-divider');
        }
      }

      const snippetSource = scope === 'all' ? `${truthText}\n${belowText}` : truthText;
      const snippets = [];
      for (const line of snippetSource.split('\n')) {
        const l = line.toLowerCase();
        if (l.includes(normQuery) || tokens.some(t => l.includes(t))) {
          const clean = truncateSnippet(line);
          if (clean && !snippets.includes(clean)) {
            snippets.push(clean);
            if (snippets.length >= 3) break;
          }
        }
      }

      hits.push({
        ...summarizeNode(node),
        score,
        matchedIn: Array.from(matchedIn),
        snippets
      });
    }

    hits.sort((a, b) => b.score - a.score || a.path.localeCompare(b.path));

    return {
      query: 'search',
      term: rawQuery,
      scope,
      domain: domainFilter,
      tag: tagFilter,
      totalMatches: hits.length,
      results: hits.slice(0, limit)
    };
  }

  // 3. Lookup (--lookup <term>)
  if (options.lookup !== undefined) {
    const graph = buildGraphModel(wikiDir);
    const raw = String(options.lookup).trim();
    const norm = raw.toLowerCase();
    const phoneNorm = isPhoneLike(raw) ? normalizePhone(raw) : '';
    const exactMatches = [];
    const partialMatches = [];

    for (const [relPath, { parsed }] of graph.parsedCache.entries()) {
      const node = graph.nodes.get(relPath);
      const fm = parsed?.frontmatter || {};
      const keys = collectEntityLookupKeys(fm, node.title);

      const exactKey = keys.find(
        k => k.key === norm || (phoneNorm && k.key === phoneNorm)
      );
      if (exactKey) {
        exactMatches.push({
          ...summarizeNode(node),
          matchType: 'exact',
          matchedBy: exactKey.source,
          matchedValue: exactKey.raw
        });
        continue;
      }

      const partialKey = keys.find(
        k => k.key.includes(norm) || (phoneNorm && k.key.includes(phoneNorm))
      );
      if (partialKey) {
        partialMatches.push({
          ...summarizeNode(node),
          matchType: 'partial',
          matchedBy: partialKey.source,
          matchedValue: partialKey.raw
        });
      }
    }

    return {
      query: 'lookup',
      term: raw,
      results: [...exactMatches, ...partialMatches]
    };
  }

  // 4. Graph topology queries (automatically reuse fresh graph.json cache!)
  if (options.backlinks !== undefined) {
    const graph = loadGraphForTopology(wikiDir);
    const targetRel = resolveEntityNode(wikiDir, graph, options.backlinks);
    if (!targetRel) {
      return {
        query: 'backlinks',
        target: options.backlinks,
        found: false,
        fromCache: graph.fromCache,
        backlinks: []
      };
    }
    const backlinks = [];
    for (const edge of graph.edges) {
      if (edge.target === targetRel) {
        const sourceNode = graph.nodes.get(edge.source);
        backlinks.push({
          source: edge.source,
          title: sourceNode.title,
          type: sourceNode.type,
          relTypes: Array.from(edge.relTypes)
        });
      }
    }
    return {
      query: 'backlinks',
      target: targetRel,
      title: graph.nodes.get(targetRel).title,
      found: true,
      fromCache: graph.fromCache,
      backlinks
    };
  }

  if (options.neighbors !== undefined) {
    const graph = loadGraphForTopology(wikiDir);
    const targetRel = resolveEntityNode(wikiDir, graph, options.neighbors);
    if (!targetRel) {
      return {
        query: 'neighbors',
        target: options.neighbors,
        found: false,
        fromCache: graph.fromCache,
        inbound: [],
        outbound: []
      };
    }
    const inbound = [];
    const outbound = [];
    for (const edge of graph.edges) {
      if (edge.target === targetRel) {
        const sourceNode = graph.nodes.get(edge.source);
        inbound.push({
          path: edge.source,
          title: sourceNode.title,
          type: sourceNode.type,
          relTypes: Array.from(edge.relTypes)
        });
      }
      if (edge.source === targetRel) {
        const destNode = graph.nodes.get(edge.target);
        outbound.push({
          path: edge.target,
          title: destNode.title,
          type: destNode.type,
          relTypes: Array.from(edge.relTypes)
        });
      }
    }
    return {
      query: 'neighbors',
      target: targetRel,
      title: graph.nodes.get(targetRel).title,
      found: true,
      fromCache: graph.fromCache,
      inbound,
      outbound
    };
  }

  if (options.openThreads) {
    const graph = buildGraphModel(wikiDir);
    const threads = [];
    for (const [relPath, { parsed, content }] of graph.parsedCache.entries()) {
      const node = graph.nodes.get(relPath);
      const items = extractOpenThreads(parsed ? parsed.body : content);
      if (items.length > 0) {
        threads.push({
          path: relPath,
          title: node.title,
          type: node.type,
          items
        });
      }
    }
    return { query: 'open-threads', results: threads };
  }

  if (options.tag !== undefined) {
    const graph = loadGraphForTopology(wikiDir);
    const wanted = String(options.tag).trim().toLowerCase();
    const results = [];
    for (const node of graph.nodes.values()) {
      if (node.tags.some(t => String(t).trim().toLowerCase() === wanted)) {
        results.push(summarizeNode(node));
      }
    }
    return { query: 'tag', tag: options.tag, fromCache: graph.fromCache, results };
  }

  if (options.domain !== undefined) {
    const graph = loadGraphForTopology(wikiDir);
    const wantedDir = String(options.domain).trim().replace(/\/+$/, '');
    const results = [];
    for (const node of graph.nodes.values()) {
      const topDir = node.relPath.split(path.sep)[0];
      if (topDir === wantedDir) {
        results.push(summarizeNode(node));
      }
    }
    return { query: 'domain', domain: wantedDir, fromCache: graph.fromCache, results };
  }

  if (options.orphans) {
    const graph = loadGraphForTopology(wikiDir);
    const results = graph.orphans.map(relPath => summarizeNode(graph.nodes.get(relPath)));
    return { query: 'orphans', fromCache: graph.fromCache, results };
  }

  return { query: 'help' };
}

function parseCliArgs(argv) {
  const opts = { json: false };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--json') opts.json = true;
    else if (arg === '--open-threads') opts.openThreads = true;
    else if (arg === '--orphans') opts.orphans = true;
    else if (arg === '--help' || arg === '-h') opts.help = true;
    else if (arg === '--lookup' && i + 1 < argv.length) opts.lookup = argv[++i];
    else if (arg === '--truth' && i + 1 < argv.length) opts.truth = argv[++i];
    else if (arg === '--search' && i + 1 < argv.length) opts.search = argv[++i];
    else if (arg === '--scope' && i + 1 < argv.length) opts.scope = argv[++i];
    else if (arg === '--limit' && i + 1 < argv.length) opts.limit = parseInt(argv[++i], 10);
    else if (arg === '--backlinks' && i + 1 < argv.length) opts.backlinks = argv[++i];
    else if (arg === '--neighbors' && i + 1 < argv.length) opts.neighbors = argv[++i];
    else if (arg === '--tag' && i + 1 < argv.length) opts.tag = argv[++i];
    else if (arg === '--domain' && i + 1 < argv.length) opts.domain = argv[++i];
  }
  return opts;
}

function printUsage() {
  console.log(`🔎 Rainbow LLM Wiki Query CLI

Usage:
  bun \${RAINBOW_WIKI_PATH}/.scripts/query.mjs <command> [options]

Commands:
  --lookup <term>       Find entities by id, title, alias, email, or phone (exact + fuzzy)
  --truth <entity>      Read only frontmatter + Compiled Truth (above ---), omitting long Timelines/transcripts
  --search <keyword>    Full-text search across active entities (default --scope truth; combine with --domain/--tag/--limit)
  --backlinks <entity>  List all entities linking TO <entity> (reuses fresh graph.json cache)
  --neighbors <entity>  List both inbound and outbound links for <entity> (reuses fresh graph.json cache)
  --open-threads        Extract active items under "## Open Threads" across active entities
  --tag <tag>           List all active entities with the given tag (reuses fresh graph.json cache)
  --domain <dir>        List all active entities inside a domain directory (e.g. people, schools)
  --orphans             List completely isolated active entities (0 inbound & 0 outbound links)

Options:
  --scope truth|all     For --search: search Compiled Truth only (default) or include Timeline/transcripts
  --limit <N>           For --search: maximum results to return (default: 20)
  --json                Output machine-readable JSON
  -h, --help            Show this help message`);
}

function printHumanResult(res) {
  if (res.query === 'help') {
    printUsage();
    return;
  }

  if (res.query === 'truth') {
    if (!res.found) {
      console.log(`⚠️ Entity not found: "${res.target}"`);
      return;
    }
    console.log(`📄 Compiled Truth — ${res.title} [${res.path}] (${res.type}, ${res.status})\n`);
    console.log(res.compiledTruth);
    if (res.truncatedBelowDivider) {
      console.log(`\n[Timeline / raw section omitted: ${res.timelineEventCount} timeline event(s) below ---]`);
    }
    return;
  }

  if (res.query === 'search') {
    const scopeInfo = `scope=${res.scope}${res.domain ? `, domain=${res.domain}` : ''}${res.tag ? `, tag=${res.tag}` : ''}`;
    console.log(`🔍 Search "${res.term}" (${res.results.length}/${res.totalMatches} matches, ${scopeInfo}):`);
    for (const r of res.results) {
      console.log(`  - [${r.path}] ${r.title} (${r.type}, ${r.status}) [score=${r.score}, in=${r.matchedIn.join(',')}]`);
      for (const s of r.snippets) {
        console.log(`      ${s}`);
      }
    }
    return;
  }

  if (res.query === 'lookup') {
    console.log(`🔎 Lookup results for "${res.term}" (${res.results.length}):`);
    for (const r of res.results) {
      console.log(`  - [${r.path}] ${r.title} (${r.type}, ${r.status}) [${r.matchType} via ${r.matchedBy}: "${r.matchedValue}"]`);
      if (r.summary) console.log(`    ${r.summary}`);
    }
    return;
  }

  if (res.query === 'backlinks') {
    if (!res.found) {
      console.log(`⚠️ Entity not found: "${res.target}"`);
      return;
    }
    console.log(`⬅️ Backlinks to ${res.title} [${res.target}] (${res.backlinks.length}):`);
    for (const b of res.backlinks) {
      const relStr = b.relTypes.length > 0 ? ` (${b.relTypes.join(', ')})` : '';
      console.log(`  - [${b.source}] ${b.title}${relStr}`);
    }
    return;
  }

  if (res.query === 'neighbors') {
    if (!res.found) {
      console.log(`⚠️ Entity not found: "${res.target}"`);
      return;
    }
    console.log(`🕸️ Neighbors of ${res.title} [${res.target}]:`);
    console.log(`  Inbound (${res.inbound.length}):`);
    for (const n of res.inbound) {
      const relStr = n.relTypes.length > 0 ? ` (${n.relTypes.join(', ')})` : '';
      console.log(`    - [${n.path}] ${n.title}${relStr}`);
    }
    console.log(`  Outbound (${res.outbound.length}):`);
    for (const n of res.outbound) {
      const relStr = n.relTypes.length > 0 ? ` (${n.relTypes.join(', ')})` : '';
      console.log(`    - [${n.path}] ${n.title}${relStr}`);
    }
    return;
  }

  if (res.query === 'open-threads') {
    console.log(`🧵 Active Open Threads (${res.results.length} page(s)):`);
    for (const entry of res.results) {
      console.log(`  - [${entry.path}] ${entry.title}:`);
      for (const item of entry.items) {
        console.log(`      • ${item}`);
      }
    }
    return;
  }

  if (res.query === 'tag') {
    console.log(`🏷️ Entities tagged "${res.tag}" (${res.results.length}):`);
    for (const r of res.results) {
      console.log(`  - [${r.path}] ${r.title} (${r.type})`);
    }
    return;
  }

  if (res.query === 'domain') {
    console.log(`📂 Entities in "${res.domain}/" (${res.results.length}):`);
    for (const r of res.results) {
      console.log(`  - [${r.path}] ${r.title} (${r.status})`);
    }
    return;
  }

  if (res.query === 'orphans') {
    console.log(`🏝️ Orphan Entities (${res.results.length}):`);
    for (const r of res.results) {
      console.log(`  - [${r.path}] ${r.title}`);
    }
  }
}

if (isMainModule(import.meta)) {
  try {
    const opts = parseCliArgs(process.argv.slice(2));
    if (opts.help) {
      printUsage();
      process.exit(0);
    }
    const wikiDir = getWikiDir();
    const res = runQuery(wikiDir, opts);
    if (opts.json) {
      console.log(JSON.stringify(res, null, 2));
    } else {
      printHumanResult(res);
    }
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

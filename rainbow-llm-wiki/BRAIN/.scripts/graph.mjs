#!/usr/bin/env node

import fs from 'fs';
import path from 'path';
import { getWikiDir, isMainModule } from './resolve-brain.mjs';
import { buildGraphModel, toMermaidNodeId, escapeMermaidLabel } from './lib.mjs';

export const DEFAULT_MAX_MERMAID_NODES = 60;

/**
 * Generates two synchronized graph artifacts inside wikiDir:
 *   1. `graph.json`: complete machine-readable graph (all active nodes, edges, orphans, and fileMtimes cache)
 *   2. `graph.md`: human-readable Mermaid visualization bounded to the top `maxNodes` hub entities
 *      (grouped by domain subgraph) so rendering stays fast on 500-1000+ entity wikis.
 */
export function buildGraph(
  wikiDir,
  { silent = false, maxNodes = DEFAULT_MAX_MERMAID_NODES } = {}
) {
  const log = (...args) => {
    if (!silent) console.log(...args);
  };

  const nodeCap = Number.isFinite(maxNodes) && maxNodes > 0 ? Math.floor(maxNodes) : DEFAULT_MAX_MERMAID_NODES;

  log(`🕸️  Extracting Relationship Graph & Backlinks from: ${wikiDir}\n`);

  const { nodes, edges, orphans, typedEdgeCount, fileMtimes } = buildGraphModel(wikiDir);

  log(`Knowledge Graph Summary:`);
  log(`- Nodes (Active Entities): ${nodes.size}`);
  log(`- Unique Edges           : ${edges.length} (${typedEdgeCount} typed via frontmatter)`);
  log(`- Orphan Entities        : ${orphans.length}\n`);

  if (nodes.size > 0) {
    log(`Top Connected Entities (by incoming backlinks):`);
    const sortedNodes = Array.from(nodes.entries()).sort(
      (a, b) => b[1].inDegree - a[1].inDegree || b[1].outDegree - a[1].outDegree || a[0].localeCompare(b[0])
    );
    for (const [nodePath, stats] of sortedNodes.slice(0, 10)) {
      log(
        `  - [${nodePath}] : ${stats.inDegree} backlinks, ${stats.outDegree} outbound links`
      );
    }
  }

  if (orphans.length > 0) {
    log(`\nOrphan Entities (no inbound or outbound links):`);
    for (const orphan of orphans) {
      log(`  - [${orphan}]`);
    }
  }

  // 1. Write complete machine-readable graph.json (sorted deterministically)
  const serializedNodes = Object.create(null);
  for (const relPath of Array.from(nodes.keys()).sort((a, b) => a.localeCompare(b))) {
    const n = nodes.get(relPath);
    serializedNodes[relPath] = {
      id: n.id,
      type: n.type,
      title: n.title,
      status: n.status,
      tags: n.tags,
      summary: n.summary,
      inDegree: n.inDegree,
      outDegree: n.outDegree
    };
  }

  const serializedEdges = [...edges]
    .sort((a, b) => a.source.localeCompare(b.source) || a.target.localeCompare(b.target))
    .map(e => ({
      source: e.source,
      target: e.target,
      relTypes: Array.from(e.relTypes).sort((a, b) => a.localeCompare(b)),
      sources: Array.from(e.sources).sort((a, b) => a.localeCompare(b))
    }));

  const sortedOrphans = [...orphans].sort((a, b) => a.localeCompare(b));
  const sortedMtimes = Object.create(null);
  for (const key of Object.keys(fileMtimes).sort((a, b) => a.localeCompare(b))) {
    sortedMtimes[key] = fileMtimes[key];
  }

  const graphJsonPayload = {
    generated_at: new Date().toISOString(),
    stats: {
      nodes: nodes.size,
      edges: serializedEdges.length,
      typedEdges: typedEdgeCount,
      orphans: sortedOrphans.length
    },
    nodes: serializedNodes,
    edges: serializedEdges,
    orphans: sortedOrphans,
    fileMtimes: sortedMtimes
  };

  fs.writeFileSync(
    path.join(wikiDir, 'graph.json'),
    JSON.stringify(graphJsonPayload, null, 2) + '\n',
    'utf-8'
  );
  log(`\n✅ Generated graph.json (${nodes.size} nodes, ${serializedEdges.length} edges) in ${wikiDir}`);

  // 2. Write bounded Mermaid visualization to graph.md (top-N hubs grouped by domain)
  const participatingSet = new Set();
  for (const edge of serializedEdges) {
    participatingSet.add(edge.source);
    participatingSet.add(edge.target);
  }

  const participatingRanked = Array.from(participatingSet).sort((a, b) => {
    const na = nodes.get(a);
    const nb = nodes.get(b);
    const degDiff = nb.inDegree + nb.outDegree - (na.inDegree + na.outDegree);
    if (degDiff !== 0) return degDiff;
    if (nb.inDegree !== na.inDegree) return nb.inDegree - na.inDegree;
    return a.localeCompare(b);
  });

  const isTruncated = participatingRanked.length > nodeCap;
  const visibleNodeList = isTruncated ? participatingRanked.slice(0, nodeCap) : participatingRanked;
  const visibleNodeSet = new Set(visibleNodeList);
  const visibleEdges = serializedEdges.filter(
    e => visibleNodeSet.has(e.source) && visibleNodeSet.has(e.target)
  );

  // Group visible nodes by top-level domain directory for clean Mermaid subgraphs
  const nodesByDomain = new Map();
  for (const relPath of visibleNodeList) {
    const domain = relPath.split(path.sep)[0] || 'other';
    if (!nodesByDomain.has(domain)) nodesByDomain.set(domain, []);
    nodesByDomain.get(domain).push(relPath);
  }

  let mermaid = '```mermaid\ngraph TD\n';
  for (const [domain, domainNodes] of Array.from(nodesByDomain.entries()).sort((a, b) =>
    a[0].localeCompare(b[0])
  )) {
    const sgId = `sg_${domain.replace(/[^a-zA-Z0-9]/g, '_')}`;
    const sgTitle = escapeMermaidLabel(domain.charAt(0).toUpperCase() + domain.slice(1));
    mermaid += `    subgraph ${sgId}["${sgTitle}"]\n`;
    for (const relPath of domainNodes.sort((a, b) => a.localeCompare(b))) {
      const id = toMermaidNodeId(relPath);
      const label = escapeMermaidLabel(nodes.get(relPath).title);
      mermaid += `        ${id}["${label}"]\n`;
    }
    mermaid += `    end\n`;
  }

  for (const edge of visibleEdges) {
    const sId = toMermaidNodeId(edge.source);
    const tId = toMermaidNodeId(edge.target);
    if (edge.relTypes.length > 0) {
      const label = escapeMermaidLabel(edge.relTypes.join(', '));
      mermaid += `    ${sId} -->|"${label}"| ${tId}\n`;
    } else {
      mermaid += `    ${sId} --> ${tId}\n`;
    }
  }
  mermaid += '```\n';

  const headerNote = isTruncated
    ? `> Auto-generated relationship graph (showing top ${visibleNodeList.length} most connected hubs out of ${participatingRanked.length} linked entities; full graph stored in \`graph.json\` and queryable via \`query.mjs\`).`
    : `> Auto-generated relationship graph (full machine-readable graph stored in \`graph.json\`).`;

  fs.writeFileSync(
    path.join(wikiDir, 'graph.md'),
    `# Relationship Graph\n\n${headerNote}\n\n${
      visibleEdges.length > 0 ? mermaid : '*No cross-links present yet.*\n'
    }`,
    'utf-8'
  );
  log(
    `✅ Generated graph.md (${visibleNodeList.length} rendered node(s), ${visibleEdges.length} edge(s)${
      isTruncated ? `, capped at --max-nodes ${nodeCap}` : ''
    }) in ${wikiDir}`
  );

  return {
    nodes,
    edges,
    orphans: sortedOrphans,
    typedEdgeCount,
    renderedNodes: visibleNodeList.length,
    renderedEdges: visibleEdges.length,
    isTruncated,
    graphJson: graphJsonPayload
  };
}

if (isMainModule(import.meta)) {
  try {
    const args = process.argv.slice(2);
    const maxIdx = args.indexOf('--max-nodes');
    const maxNodes =
      maxIdx >= 0 && maxIdx + 1 < args.length
        ? parseInt(args[maxIdx + 1], 10)
        : DEFAULT_MAX_MERMAID_NODES;
    const wikiDir = getWikiDir();
    buildGraph(wikiDir, { maxNodes });
  } catch (err) {
    console.error(`\n❌ Error: ${err.message}\n`);
    process.exit(1);
  }
}

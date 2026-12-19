#!/usr/bin/env python3
"""Knowledge Base Health & Metrics utility for Rainbow LLM Wiki."""

from __future__ import annotations

import os
import re
import sys
from typing import Any

sys.dont_write_bytecode = True

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lib import (  # noqa: E402
    build_graph_model,
    extract_timeline_section,
    get_all_markdown_files,
    get_entity_dirs,
    parse_frontmatter,
)
from resolve_brain import get_wiki_dir  # noqa: E402

TIMELINE_ENTRY_RE = re.compile(r"^-\s+\*\*\d{4}-\d{2}-\d{2}\*\*", re.MULTILINE)


def run_stats(wiki_dir: str, *, silent: bool = False) -> dict[str, Any]:
    """Computes knowledge base metrics using the unified graph model (matching graph.py)."""

    def log(*args: Any) -> None:
        if not silent:
            print(*args)

    log(f"📊 Computing Knowledge Base Metrics for: {wiki_dir}\n")

    counts_by_dir: dict[str, int] = {}
    entity_dirs = get_entity_dirs(wiki_dir)
    total_entities = 0
    total_timeline_entries = 0

    for section in entity_dirs:
        dir_name = section["dir"]
        dir_files = get_all_markdown_files(os.path.join(wiki_dir, dir_name))
        counts_by_dir[dir_name] = len(dir_files)
        total_entities += len(dir_files)

        for file_path in dir_files:
            with open(file_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            parsed = parse_frontmatter(content)
            body = parsed["body"] if parsed else content
            timeline_section = extract_timeline_section(body)
            if timeline_section:
                matches = TIMELINE_ENTRY_RE.findall(timeline_section)
                total_timeline_entries += len(matches)

    graph = build_graph_model(wiki_dir)
    active_entities = len(graph["nodes"])
    unique_edges = len(graph["edges"])
    typed_edges = graph["typedEdgeCount"]
    orphan_count = len(graph["orphans"])
    link_density = (
        round(unique_edges / active_entities, 2) if active_entities > 0 else 0.0
    )
    inbox_backlog = counts_by_dir.get("inbox", 0)

    pad_width = max([16, *(len(d) for d in counts_by_dir.keys())])

    log("📂 Entities by Domain:")
    for dir_name, count in counts_by_dir.items():
        log(f"   - {dir_name.ljust(pad_width)} : {count}")

    log("\n📈 System Totals:")
    log(f"   - Total Entities        : {total_entities} ({active_entities} active)")
    log(f"   - Total Timeline Events : {total_timeline_entries}")
    log(f"   - Unique Graph Edges    : {unique_edges} ({typed_edges} typed via frontmatter)")
    log(f"   - Link Density          : {link_density:.2f} edges/active entity")
    log(f"   - Orphan Entities       : {orphan_count}")
    log(f"   - Inbox Backlog         : {inbox_backlog} items")
    log("\n✅ Stats computed successfully.")

    return {
        "countsByDir": counts_by_dir,
        "totalEntities": total_entities,
        "activeEntities": active_entities,
        "totalTimelineEntries": total_timeline_entries,
        "uniqueEdges": unique_edges,
        "typedEdges": typed_edges,
        "linkDensity": link_density,
        "orphanCount": orphan_count,
        "inboxBacklog": inbox_backlog,
    }


def main() -> int:
    try:
        wiki_dir = get_wiki_dir()
        run_stats(wiki_dir)
        return 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

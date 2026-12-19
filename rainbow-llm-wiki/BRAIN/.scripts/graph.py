#!/usr/bin/env python3
"""Relationship Graph & Backlinks generator for Rainbow LLM Wiki."""

from __future__ import annotations

import datetime
import json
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
    escape_mermaid_label,
    to_mermaid_node_id,
)
from resolve_brain import get_wiki_dir  # noqa: E402

DEFAULT_MAX_MERMAID_NODES = 60


def _iso_utc_now_ms() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def build_graph(
    wiki_dir: str,
    *,
    silent: bool = False,
    max_nodes: int = DEFAULT_MAX_MERMAID_NODES,
) -> dict[str, Any]:
    """Generates synchronized `graph.json` and bounded Mermaid `graph.md` inside wiki_dir."""

    def log(*args: Any) -> None:
        if not silent:
            print(*args)

    node_cap = (
        int(max_nodes)
        if isinstance(max_nodes, (int, float)) and not isinstance(max_nodes, bool) and max_nodes > 0
        else DEFAULT_MAX_MERMAID_NODES
    )

    log(f"🕸️  Extracting Relationship Graph & Backlinks from: {wiki_dir}\n")

    model = build_graph_model(wiki_dir)
    nodes = model["nodes"]
    edges = model["edges"]
    orphans = model["orphans"]
    typed_edge_count = model["typedEdgeCount"]
    file_mtimes = model["fileMtimes"]

    log("Knowledge Graph Summary:")
    log(f"- Nodes (Active Entities): {len(nodes)}")
    log(f"- Unique Edges           : {len(edges)} ({typed_edge_count} typed via frontmatter)")
    log(f"- Orphan Entities        : {len(orphans)}\n")

    if nodes:
        log("Top Connected Entities (by incoming backlinks):")
        sorted_nodes = sorted(
            nodes.items(),
            key=lambda item: (-item[1]["inDegree"], -item[1]["outDegree"], item[0]),
        )
        for node_path, stats in sorted_nodes[:10]:
            log(
                f'  - [{node_path}] : {stats["inDegree"]} backlinks, '
                f'{stats["outDegree"]} outbound links'
            )

    if orphans:
        log("\nOrphan Entities (no inbound or outbound links):")
        for orphan in orphans:
            log(f"  - [{orphan}]")

    # 1. Write complete machine-readable graph.json (sorted deterministically)
    serialized_nodes: dict[str, dict[str, Any]] = {}
    for rel_path in sorted(nodes.keys()):
        n = nodes[rel_path]
        serialized_nodes[rel_path] = {
            "id": n["id"],
            "type": n["type"],
            "title": n["title"],
            "status": n["status"],
            "tags": n["tags"],
            "summary": n["summary"],
            "inDegree": n["inDegree"],
            "outDegree": n["outDegree"],
        }

    serialized_edges = [
        {
            "source": e["source"],
            "target": e["target"],
            "relTypes": sorted(e["relTypes"]),
            "sources": sorted(e["sources"]),
        }
        for e in sorted(edges, key=lambda edge: (edge["source"], edge["target"]))
    ]

    sorted_orphans = sorted(orphans)
    sorted_mtimes = {k: file_mtimes[k] for k in sorted(file_mtimes.keys())}

    graph_json_payload: dict[str, Any] = {
        "generated_at": _iso_utc_now_ms(),
        "stats": {
            "nodes": len(nodes),
            "edges": len(serialized_edges),
            "typedEdges": typed_edge_count,
            "orphans": len(sorted_orphans),
        },
        "nodes": serialized_nodes,
        "edges": serialized_edges,
        "orphans": sorted_orphans,
        "fileMtimes": sorted_mtimes,
    }

    with open(os.path.join(wiki_dir, "graph.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(graph_json_payload, indent=2, ensure_ascii=False) + "\n")
    log(
        f"\n✅ Generated graph.json ({len(nodes)} nodes, {len(serialized_edges)} edges) in {wiki_dir}"
    )

    # 2. Write bounded Mermaid visualization to graph.md (top-N hubs grouped by domain)
    participating_set: set[str] = set()
    for edge in serialized_edges:
        participating_set.add(edge["source"])
        participating_set.add(edge["target"])

    participating_ranked = sorted(
        participating_set,
        key=lambda rel: (
            -(nodes[rel]["inDegree"] + nodes[rel]["outDegree"]),
            -nodes[rel]["inDegree"],
            rel,
        ),
    )

    is_truncated = len(participating_ranked) > node_cap
    visible_node_list = (
        participating_ranked[:node_cap] if is_truncated else participating_ranked
    )
    visible_node_set = set(visible_node_list)
    visible_edges = [
        e
        for e in serialized_edges
        if e["source"] in visible_node_set and e["target"] in visible_node_set
    ]

    nodes_by_domain: dict[str, list[str]] = {}
    for rel_path in visible_node_list:
        domain = rel_path.split("/", 1)[0] or "other"
        nodes_by_domain.setdefault(domain, []).append(rel_path)

    mermaid_lines: list[str] = ["```mermaid", "graph TD"]
    for domain in sorted(nodes_by_domain.keys()):
        sg_id = f'sg_{re.sub(r"[^a-zA-Z0-9]", "_", domain)}'
        sg_title = escape_mermaid_label(domain[0].upper() + domain[1:])
        mermaid_lines.append(f'    subgraph {sg_id}["{sg_title}"]')
        for rel_path in sorted(nodes_by_domain[domain]):
            node_id = to_mermaid_node_id(rel_path)
            label = escape_mermaid_label(nodes[rel_path]["title"])
            mermaid_lines.append(f'        {node_id}["{label}"]')
        mermaid_lines.append("    end")

    for edge in visible_edges:
        s_id = to_mermaid_node_id(edge["source"])
        t_id = to_mermaid_node_id(edge["target"])
        if edge["relTypes"]:
            label = escape_mermaid_label(", ".join(edge["relTypes"]))
            mermaid_lines.append(f'    {s_id} -->|"{label}"| {t_id}')
        else:
            mermaid_lines.append(f"    {s_id} --> {t_id}")
    mermaid_lines.append("```\n")
    mermaid = "\n".join(mermaid_lines)

    if is_truncated:
        header_note = (
            f"> Auto-generated relationship graph (showing top {len(visible_node_list)} "
            f"most connected hubs out of {len(participating_ranked)} linked entities; "
            "full graph stored in `graph.json` and queryable via `query.py`)."
        )
    else:
        header_note = (
            "> Auto-generated relationship graph "
            "(full machine-readable graph stored in `graph.json`)."
        )

    body_block = mermaid if visible_edges else "*No cross-links present yet.*\n"
    with open(os.path.join(wiki_dir, "graph.md"), "w", encoding="utf-8") as fh:
        fh.write(f"# Relationship Graph\n\n{header_note}\n\n{body_block}")

    cap_note = f", capped at --max-nodes {node_cap}" if is_truncated else ""
    log(
        f"✅ Generated graph.md ({len(visible_node_list)} rendered node(s), "
        f"{len(visible_edges)} edge(s){cap_note}) in {wiki_dir}"
    )

    return {
        "nodes": nodes,
        "edges": edges,
        "orphans": sorted_orphans,
        "typedEdgeCount": typed_edge_count,
        "renderedNodes": len(visible_node_list),
        "renderedEdges": len(visible_edges),
        "isTruncated": is_truncated,
        "graphJson": graph_json_payload,
    }


def main(argv: list[str] | None = None) -> int:
    try:
        args = sys.argv[1:] if argv is None else argv
        max_nodes = DEFAULT_MAX_MERMAID_NODES
        if "--max-nodes" in args:
            idx = args.index("--max-nodes")
            if idx + 1 < len(args):
                try:
                    max_nodes = int(args[idx + 1])
                except ValueError:
                    max_nodes = DEFAULT_MAX_MERMAID_NODES
        wiki_dir = get_wiki_dir()
        build_graph(wiki_dir, max_nodes=max_nodes)
        return 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

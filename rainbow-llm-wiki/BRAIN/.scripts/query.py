#!/usr/bin/env python3
"""Compact CLI query utility for Rainbow LLM Wiki.

Allows agents to query lookup keys, backlinks, neighbors, open threads,
Compiled Truth slices (--truth), active full-text search (--search),
tags, domains, and orphans without loading entire index/graph files into context.
Automatically reuses `graph.json` when fresh (mtime-verified) for fast graph queries.
"""

from __future__ import annotations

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
    collect_entity_lookup_keys,
    extract_open_threads,
    extract_timeline_section,
    is_phone_like,
    load_cached_graph_model,
    normalize_phone,
    parse_frontmatter,
    split_compiled_truth_and_below,
    strip_markdown_code,
    yaml_value_to_str,
)
from resolve_brain import get_wiki_dir  # noqa: E402

TIMELINE_ENTRY_RE = re.compile(r"^-\s+\*\*\d{4}-\d{2}-\d{2}\*\*", re.MULTILINE)


def _load_graph_for_topology(wiki_dir: str) -> dict[str, Any]:
    return load_cached_graph_model(wiki_dir) or build_graph_model(wiki_dir)


def _resolve_entity_node(
    wiki_dir: str, graph: dict[str, Any], query_term: Any
) -> str | None:
    raw = yaml_value_to_str(query_term).strip()
    if not raw:
        return None

    # 1. Direct relPath match (with or without .md)
    normalized_path = re.sub(r"^\./", "", raw).replace("\\", "/")
    with_ext = (
        normalized_path if normalized_path.endswith(".md") else f"{normalized_path}.md"
    )
    nodes = graph["nodes"]
    if normalized_path in nodes:
        return normalized_path
    if with_ext in nodes:
        return with_ext

    norm_query = raw.lower()
    phone_query = normalize_phone(raw) if is_phone_like(raw) else ""

    # 2. Fast match against cached node ids and titles
    for rel_path, node in nodes.items():
        if (
            yaml_value_to_str(node["id"]).lower() == norm_query
            or yaml_value_to_str(node["title"]).lower() == norm_query
        ):
            return rel_path

    # 3. Fast match against aliases.json when graph was loaded from cache
    if graph["parsedCache"] is None:
        aliases_path = os.path.join(wiki_dir, "aliases.json")
        if os.path.exists(aliases_path):
            try:
                with open(aliases_path, "r", encoding="utf-8") as fh:
                    aliases = json.load(fh)
                if isinstance(aliases, dict):
                    by_norm = aliases.get(norm_query)
                    if by_norm and by_norm in nodes:
                        return by_norm
                    if (
                        phone_query
                        and aliases.get(phone_query)
                        and aliases[phone_query] in nodes
                    ):
                        return aliases[phone_query]
            except (OSError, ValueError):
                pass

    # 4. Full lookup-key scan across entity frontmatters
    full_graph = graph if graph["parsedCache"] is not None else build_graph_model(wiki_dir)
    for rel_path, cached in full_graph["parsedCache"].items():
        node = full_graph["nodes"][rel_path]
        parsed = cached["parsed"]
        fm = parsed["frontmatter"] if parsed else {}
        keys = collect_entity_lookup_keys(fm, yaml_value_to_str(node.get("title")))
        for entry in keys:
            if entry["key"] == norm_query or (
                phone_query and entry["key"] == phone_query
            ):
                return rel_path

    return None


def _summarize_node(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": node["relPath"],
        "id": node["id"],
        "type": node["type"],
        "title": node["title"],
        "status": node["status"],
        "tags": node["tags"],
        "summary": node["summary"],
    }


def _truncate_snippet(line: str, max_len: int = 160) -> str:
    clean = re.sub(r"\s+", " ", line).strip()
    if len(clean) <= max_len:
        return clean
    return f"{clean[: max_len - 1]}…"


def run_query(
    wiki_dir: str, options: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Executes a structured query against wiki_dir."""
    opts = options if isinstance(options, dict) else {}

    # 1. Compiled Truth reader (--truth <entity>)
    if opts.get("truth") is not None:
        graph = _load_graph_for_topology(wiki_dir)
        target_rel = _resolve_entity_node(wiki_dir, graph, opts["truth"])
        if not target_rel:
            return {"query": "truth", "target": opts["truth"], "found": False}
        file_path = os.path.join(wiki_dir, target_rel)
        with open(file_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
        parsed = parse_frontmatter(raw)
        body = parsed["body"] if parsed else raw
        split = split_compiled_truth_and_below(body)
        timeline_section = extract_timeline_section(body)
        timeline_event_count = (
            len(TIMELINE_ENTRY_RE.findall(timeline_section)) if timeline_section else 0
        )
        fm = parsed["frontmatter"] if parsed else {}
        stem = os.path.splitext(os.path.basename(target_rel))[0]

        return {
            "query": "truth",
            "found": True,
            "path": target_rel,
            "title": fm.get("title") or stem,
            "type": fm.get("type") or "",
            "status": fm.get("status") or "",
            "frontmatter": fm,
            "compiledTruth": split["compiled_truth"],
            "timelineEventCount": timeline_event_count,
            "truncatedBelowDivider": split["has_divider"],
        }

    # 2. Full-text search (--search <keyword> [--scope truth|all] [--domain dir] [--tag tag] [--limit N])
    if opts.get("search") is not None:
        raw_query = yaml_value_to_str(opts["search"]).strip()
        norm_query = raw_query.lower()
        tokens = [t for t in norm_query.split() if t]
        scope = "all" if opts.get("scope") == "all" else "truth"
        raw_domain = opts.get("domain")
        domain_filter = (
            re.sub(r"/+\Z", "", yaml_value_to_str(raw_domain).strip())
            if raw_domain
            else None
        )
        raw_tag = opts.get("tag")
        tag_filter = yaml_value_to_str(raw_tag).strip().lower() if raw_tag else None
        raw_limit = opts.get("limit")
        limit = (
            int(raw_limit)
            if isinstance(raw_limit, (int, float))
            and not isinstance(raw_limit, bool)
            and raw_limit > 0
            else 20
        )

        graph = build_graph_model(wiki_dir)
        hits: list[dict[str, Any]] = []

        for rel_path, cached in graph["parsedCache"].items():
            node = graph["nodes"][rel_path]
            if domain_filter and rel_path.split("/", 1)[0] != domain_filter:
                continue
            if tag_filter and not any(
                yaml_value_to_str(t).strip().lower() == tag_filter
                for t in node["tags"]
            ):
                continue

            parsed = cached["parsed"]
            content = cached["content"]
            fm = parsed["frontmatter"] if parsed else {}
            body = parsed["body"] if parsed else content
            split = split_compiled_truth_and_below(body)
            truth_text = strip_markdown_code(split["compiled_truth"])
            below_text = (
                strip_markdown_code(split["below_divider"]) if scope == "all" else ""
            )

            meta_parts: list[Any] = [node["title"], node["id"]]
            if isinstance(fm.get("aliases"), list):
                meta_parts.extend(fm["aliases"])
            if isinstance(fm.get("tags"), list):
                meta_parts.extend(fm["tags"])
            meta_parts.extend(
                [
                    fm.get("role"),
                    fm.get("company"),
                    fm.get("city"),
                    fm.get("industry"),
                    fm.get("domain"),
                ]
            )
            meta_text = " ".join(
                yaml_value_to_str(p) for p in meta_parts if p
            ).lower()
            summary_lower = yaml_value_to_str(node["summary"]).lower()
            truth_lower = truth_text.lower()
            below_lower = below_text.lower()
            combined_lower = f"{meta_text}\n{summary_lower}\n{truth_lower}\n{below_lower}"

            if not tokens or not all(tok in combined_lower for tok in tokens):
                continue

            score = 0
            matched_in: list[str] = []

            if norm_query in meta_text:
                score += 10
                matched_in.append("metadata")
            elif any(t in meta_text for t in tokens):
                score += 5
                matched_in.append("metadata")

            if norm_query in summary_lower:
                score += 6
                matched_in.append("summary")
            elif any(t in summary_lower for t in tokens):
                score += 3
                matched_in.append("summary")

            if norm_query in truth_lower:
                score += 4
                matched_in.append("compiled-truth")
            elif any(t in truth_lower for t in tokens):
                score += 2
                matched_in.append("compiled-truth")

            if scope == "all" and below_lower:
                if norm_query in below_lower:
                    score += 2
                    matched_in.append("below-divider")
                elif any(t in below_lower for t in tokens):
                    score += 1
                    matched_in.append("below-divider")

            snippet_source = (
                f"{truth_text}\n{below_text}" if scope == "all" else truth_text
            )
            snippets: list[str] = []
            for line in snippet_source.split("\n"):
                lower_line = line.lower()
                if norm_query in lower_line or any(t in lower_line for t in tokens):
                    clean = _truncate_snippet(line)
                    if clean and clean not in snippets:
                        snippets.append(clean)
                        if len(snippets) >= 3:
                            break

            hit = _summarize_node(node)
            hit["score"] = score
            hit["matchedIn"] = matched_in
            hit["snippets"] = snippets
            hits.append(hit)

        hits.sort(key=lambda h: (-h["score"], h["path"]))

        return {
            "query": "search",
            "term": raw_query,
            "scope": scope,
            "domain": domain_filter,
            "tag": tag_filter,
            "totalMatches": len(hits),
            "results": hits[:limit],
        }

    # 3. Lookup (--lookup <term>)
    if opts.get("lookup") is not None:
        graph = build_graph_model(wiki_dir)
        raw = yaml_value_to_str(opts["lookup"]).strip()
        norm = raw.lower()
        phone_norm = normalize_phone(raw) if is_phone_like(raw) else ""
        exact_matches: list[dict[str, Any]] = []
        partial_matches: list[dict[str, Any]] = []

        for rel_path, cached in graph["parsedCache"].items():
            node = graph["nodes"][rel_path]
            parsed = cached["parsed"]
            fm = parsed["frontmatter"] if parsed else {}
            keys = collect_entity_lookup_keys(fm, yaml_value_to_str(node["title"]))

            exact_key = next(
                (
                    k
                    for k in keys
                    if k["key"] == norm or (phone_norm and k["key"] == phone_norm)
                ),
                None,
            )
            if exact_key:
                entry = _summarize_node(node)
                entry["matchType"] = "exact"
                entry["matchedBy"] = exact_key["source"]
                entry["matchedValue"] = exact_key["raw"]
                exact_matches.append(entry)
                continue

            partial_key = next(
                (
                    k
                    for k in keys
                    if norm in k["key"] or (phone_norm and phone_norm in k["key"])
                ),
                None,
            )
            if partial_key:
                entry = _summarize_node(node)
                entry["matchType"] = "partial"
                entry["matchedBy"] = partial_key["source"]
                entry["matchedValue"] = partial_key["raw"]
                partial_matches.append(entry)

        return {
            "query": "lookup",
            "term": raw,
            "results": exact_matches + partial_matches,
        }

    # 4. Graph topology queries (automatically reuse fresh graph.json cache)
    if opts.get("backlinks") is not None:
        graph = _load_graph_for_topology(wiki_dir)
        target_rel = _resolve_entity_node(wiki_dir, graph, opts["backlinks"])
        if not target_rel:
            return {
                "query": "backlinks",
                "target": opts["backlinks"],
                "found": False,
                "fromCache": graph["fromCache"],
                "backlinks": [],
            }
        backlinks: list[dict[str, Any]] = []
        for edge in graph["edges"]:
            if edge["target"] == target_rel:
                source_node = graph["nodes"][edge["source"]]
                backlinks.append(
                    {
                        "source": edge["source"],
                        "title": source_node["title"],
                        "type": source_node["type"],
                        "relTypes": sorted(edge["relTypes"]),
                    }
                )
        return {
            "query": "backlinks",
            "target": target_rel,
            "title": graph["nodes"][target_rel]["title"],
            "found": True,
            "fromCache": graph["fromCache"],
            "backlinks": backlinks,
        }

    if opts.get("neighbors") is not None:
        graph = _load_graph_for_topology(wiki_dir)
        target_rel = _resolve_entity_node(wiki_dir, graph, opts["neighbors"])
        if not target_rel:
            return {
                "query": "neighbors",
                "target": opts["neighbors"],
                "found": False,
                "fromCache": graph["fromCache"],
                "inbound": [],
                "outbound": [],
            }
        inbound: list[dict[str, Any]] = []
        outbound: list[dict[str, Any]] = []
        for edge in graph["edges"]:
            if edge["target"] == target_rel:
                source_node = graph["nodes"][edge["source"]]
                inbound.append(
                    {
                        "path": edge["source"],
                        "title": source_node["title"],
                        "type": source_node["type"],
                        "relTypes": sorted(edge["relTypes"]),
                    }
                )
            if edge["source"] == target_rel:
                dest_node = graph["nodes"][edge["target"]]
                outbound.append(
                    {
                        "path": edge["target"],
                        "title": dest_node["title"],
                        "type": dest_node["type"],
                        "relTypes": sorted(edge["relTypes"]),
                    }
                )
        return {
            "query": "neighbors",
            "target": target_rel,
            "title": graph["nodes"][target_rel]["title"],
            "found": True,
            "fromCache": graph["fromCache"],
            "inbound": inbound,
            "outbound": outbound,
        }

    if opts.get("openThreads") or opts.get("open_threads"):
        graph = build_graph_model(wiki_dir)
        threads: list[dict[str, Any]] = []
        for rel_path, cached in graph["parsedCache"].items():
            node = graph["nodes"][rel_path]
            parsed = cached["parsed"]
            body = parsed["body"] if parsed else cached["content"]
            items = extract_open_threads(body)
            if items:
                threads.append(
                    {
                        "path": rel_path,
                        "title": node["title"],
                        "type": node["type"],
                        "items": items,
                    }
                )
        return {"query": "open-threads", "results": threads}

    if opts.get("tag") is not None:
        graph = _load_graph_for_topology(wiki_dir)
        wanted = yaml_value_to_str(opts["tag"]).strip().lower()
        results = [
            _summarize_node(node)
            for node in graph["nodes"].values()
            if any(
                yaml_value_to_str(t).strip().lower() == wanted for t in node["tags"]
            )
        ]
        return {
            "query": "tag",
            "tag": opts["tag"],
            "fromCache": graph["fromCache"],
            "results": results,
        }

    if opts.get("domain") is not None:
        graph = _load_graph_for_topology(wiki_dir)
        wanted_dir = re.sub(r"/+\Z", "", yaml_value_to_str(opts["domain"]).strip())
        results = [
            _summarize_node(node)
            for node in graph["nodes"].values()
            if node["relPath"].split("/", 1)[0] == wanted_dir
        ]
        return {
            "query": "domain",
            "domain": wanted_dir,
            "fromCache": graph["fromCache"],
            "results": results,
        }

    if opts.get("orphans"):
        graph = _load_graph_for_topology(wiki_dir)
        results = [
            _summarize_node(graph["nodes"][rel_path]) for rel_path in graph["orphans"]
        ]
        return {"query": "orphans", "fromCache": graph["fromCache"], "results": results}

    return {"query": "help"}


def _parse_cli_args(argv: list[str]) -> dict[str, Any]:
    opts: dict[str, Any] = {"json": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--json":
            opts["json"] = True
        elif arg == "--open-threads":
            opts["openThreads"] = True
        elif arg == "--orphans":
            opts["orphans"] = True
        elif arg in ("--help", "-h"):
            opts["help"] = True
        elif arg == "--lookup" and i + 1 < len(argv):
            i += 1
            opts["lookup"] = argv[i]
        elif arg == "--truth" and i + 1 < len(argv):
            i += 1
            opts["truth"] = argv[i]
        elif arg == "--search" and i + 1 < len(argv):
            i += 1
            opts["search"] = argv[i]
        elif arg == "--scope" and i + 1 < len(argv):
            i += 1
            opts["scope"] = argv[i]
        elif arg == "--limit" and i + 1 < len(argv):
            i += 1
            try:
                opts["limit"] = int(argv[i])
            except ValueError:
                opts["limit"] = None
        elif arg == "--backlinks" and i + 1 < len(argv):
            i += 1
            opts["backlinks"] = argv[i]
        elif arg == "--neighbors" and i + 1 < len(argv):
            i += 1
            opts["neighbors"] = argv[i]
        elif arg == "--tag" and i + 1 < len(argv):
            i += 1
            opts["tag"] = argv[i]
        elif arg == "--domain" and i + 1 < len(argv):
            i += 1
            opts["domain"] = argv[i]
        i += 1
    return opts


def _print_usage() -> None:
    print(
        """🔎 Rainbow LLM Wiki Query CLI

Usage:
  python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py <command> [options]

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
  -h, --help            Show this help message"""
    )


def _print_human_result(res: dict[str, Any]) -> None:
    query = res["query"]

    if query == "help":
        _print_usage()
        return

    if query == "truth":
        if not res["found"]:
            print(f'⚠️ Entity not found: "{res["target"]}"')
            return
        print(
            f'📄 Compiled Truth — {res["title"]} [{res["path"]}] '
            f'({res["type"]}, {res["status"]})\n'
        )
        print(res["compiledTruth"])
        if res["truncatedBelowDivider"]:
            print(
                f'\n[Timeline / raw section omitted: {res["timelineEventCount"]} '
                "timeline event(s) below ---]"
            )
        return

    if query == "search":
        scope_parts = [f'scope={res["scope"]}']
        if res.get("domain"):
            scope_parts.append(f'domain={res["domain"]}')
        if res.get("tag"):
            scope_parts.append(f'tag={res["tag"]}')
        scope_info = ", ".join(scope_parts)
        print(
            f'🔍 Search "{res["term"]}" ({len(res["results"])}/{res["totalMatches"]} '
            f"matches, {scope_info}):"
        )
        for r in res["results"]:
            print(
                f'  - [{r["path"]}] {r["title"]} ({r["type"]}, {r["status"]}) '
                f'[score={r["score"]}, in={",".join(r["matchedIn"])}]'
            )
            for s in r["snippets"]:
                print(f"      {s}")
        return

    if query == "lookup":
        print(f'🔎 Lookup results for "{res["term"]}" ({len(res["results"])}):')
        for r in res["results"]:
            print(
                f'  - [{r["path"]}] {r["title"]} ({r["type"]}, {r["status"]}) '
                f'[{r["matchType"]} via {r["matchedBy"]}: "{r["matchedValue"]}"]'
            )
            if r.get("summary"):
                print(f'    {r["summary"]}')
        return

    if query == "backlinks":
        if not res["found"]:
            print(f'⚠️ Entity not found: "{res["target"]}"')
            return
        print(
            f'⬅️ Backlinks to {res["title"]} [{res["target"]}] '
            f'({len(res["backlinks"])}):'
        )
        for b in res["backlinks"]:
            rel_str = f' ({", ".join(b["relTypes"])})' if b["relTypes"] else ""
            print(f'  - [{b["source"]}] {b["title"]}{rel_str}')
        return

    if query == "neighbors":
        if not res["found"]:
            print(f'⚠️ Entity not found: "{res["target"]}"')
            return
        print(f'🕸️ Neighbors of {res["title"]} [{res["target"]}]:')
        print(f'  Inbound ({len(res["inbound"])}):')
        for n in res["inbound"]:
            rel_str = f' ({", ".join(n["relTypes"])})' if n["relTypes"] else ""
            print(f'    - [{n["path"]}] {n["title"]}{rel_str}')
        print(f'  Outbound ({len(res["outbound"])}):')
        for n in res["outbound"]:
            rel_str = f' ({", ".join(n["relTypes"])})' if n["relTypes"] else ""
            print(f'    - [{n["path"]}] {n["title"]}{rel_str}')
        return

    if query == "open-threads":
        print(f'🧵 Active Open Threads ({len(res["results"])} page(s)):')
        for entry in res["results"]:
            print(f'  - [{entry["path"]}] {entry["title"]}:')
            for item in entry["items"]:
                print(f"      • {item}")
        return

    if query == "tag":
        print(f'🏷️ Entities tagged "{res["tag"]}" ({len(res["results"])}):')
        for r in res["results"]:
            print(f'  - [{r["path"]}] {r["title"]} ({r["type"]})')
        return

    if query == "domain":
        print(f'📂 Entities in "{res["domain"]}/" ({len(res["results"])}):')
        for r in res["results"]:
            print(f'  - [{r["path"]}] {r["title"]} ({r["status"]})')
        return

    if query == "orphans":
        print(f'🏝️ Orphan Entities ({len(res["results"])}):')
        for r in res["results"]:
            print(f'  - [{r["path"]}] {r["title"]}')


def main(argv: list[str] | None = None) -> int:
    try:
        opts = _parse_cli_args(sys.argv[1:] if argv is None else argv)
        if opts.get("help"):
            _print_usage()
            return 0
        wiki_dir = get_wiki_dir()
        res = run_query(wiki_dir, opts)
        if opts.get("json"):
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            _print_human_result(res)
        return 0
    except Exception as err:
        print(f"\n❌ Error: {err}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

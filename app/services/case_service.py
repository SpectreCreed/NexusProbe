"""
Analyst Case Workspace Service (Phase B).
Handles Case CRUD orchestration, cross-search Identity Graph fusion,
merged Timeline/Geo delegation, and Case Dossier JSON export.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app import database
from app.services.geo_service import merge_case_geo
from app.services.timeline_service import merge_case_timelines


def _normalize_node_label(label: str) -> str:
    return label.strip().lstrip("@").lower()


def merge_case_graphs(search_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fuse identity_graph payloads from multiple searches into one corroborated graph."""
    canonical_nodes: Dict[tuple[str, str], Dict[str, Any]] = {}
    id_remap: Dict[tuple[str, str], str] = {}  # (search_id, old_id) -> canonical_id

    for rec in search_records:
        sid = str(rec.get("id") or "")
        results = rec.get("results") or {}
        graph = results.get("identity_graph") or {}
        for node in graph.get("nodes") or []:
            ntype = str(node.get("node_type") or "pivot").lower()
            label = str(node.get("label") or node.get("id") or "")
            key = (ntype, _normalize_node_label(label))
            old_id = str(node.get("id") or "")

            existing = canonical_nodes.get(key)
            if existing:
                id_remap[(sid, old_id)] = existing["id"]
                existing["confidence"] = min(
                    0.99,
                    round(max(float(existing.get("confidence", 0.5)), float(node.get("confidence", 0.5))) + 0.08, 2),
                )
                if not existing.get("avatar_url") and node.get("avatar_url"):
                    existing["avatar_url"] = node["avatar_url"]
                if not existing.get("url") and node.get("url"):
                    existing["url"] = node["url"]
                meta = existing.setdefault("metadata", {})
                if isinstance(node.get("metadata"), dict):
                    for mk, mv in node["metadata"].items():
                        if mk not in meta and mv is not None:
                            meta[mk] = mv
                sids = set(meta.get("source_search_ids", []))
                sids.add(sid)
                meta["source_search_ids"] = sorted(sids)
            else:
                cloned = dict(node)
                meta = dict(cloned.get("metadata") or {})
                meta["source_search_ids"] = [sid]
                cloned["metadata"] = meta
                canonical_nodes[key] = cloned
                id_remap[(sid, old_id)] = cloned["id"]

    merged_edges: Dict[tuple[str, str, str], Dict[str, Any]] = {}
    for rec in search_records:
        sid = str(rec.get("id") or "")
        results = rec.get("results") or {}
        graph = results.get("identity_graph") or {}
        for edge in graph.get("edges") or []:
            src = id_remap.get((sid, str(edge.get("source") or "")), str(edge.get("source") or ""))
            tgt = id_remap.get((sid, str(edge.get("target") or "")), str(edge.get("target") or ""))
            rel = str(edge.get("relationship") or "linked")
            if not src or not tgt or src == tgt:
                continue
            ekey = (src, tgt, rel)
            existing_e = merged_edges.get(ekey)
            if existing_e:
                existing_e["confidence"] = min(
                    0.99,
                    round(max(float(existing_e.get("confidence", 0.5)), float(edge.get("confidence", 0.5))) + 0.05, 2),
                )
            else:
                merged_edges[ekey] = {
                    "id": edge.get("id") or f"{src}->{tgt}:{rel}",
                    "source": src,
                    "target": tgt,
                    "relationship": rel,
                    "confidence": float(edge.get("confidence", 0.6)),
                }

    nodes_list = list(canonical_nodes.values())
    edges_list = list(merged_edges.values())
    corroborated = sum(
        1 for n in nodes_list if len((n.get("metadata") or {}).get("source_search_ids", [])) > 1
    )
    return {
        "nodes": nodes_list,
        "edges": edges_list,
        "stats": {
            "node_count": len(nodes_list),
            "edge_count": len(edges_list),
            "corroborated_nodes": corroborated,
            "search_count": len(search_records),
        },
    }


async def build_case_dossier(case_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
    case = database.get_case(case_id, user_id)
    if not case:
        return None
    searches = database.get_case_searches(case_id, user_id)
    notes = database.list_case_notes(case_id, user_id)
    graph = merge_case_graphs(searches)
    timeline = merge_case_timelines(searches)
    geo = await merge_case_geo(searches)
    return {
        "schema_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "case": case,
        "notes": notes,
        "searches": [
            {
                "id": s.get("id"),
                "target": (s.get("results") or {}).get("target") or s.get("email"),
                "target_type": (s.get("results") or {}).get("target_type") or "email",
                "status": s.get("status"),
                "created_at": s.get("created_at"),
                "added_at": s.get("added_at"),
                "case_notes": s.get("case_notes", ""),
            }
            for s in searches
        ],
        "identity_graph": graph,
        "timeline": timeline,
        "geo": geo,
    }

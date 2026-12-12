"""
Graph Pivot Safety Guard & Delta Streaming (Phase B).
Enforces pivot depth limits, per-search pivot caps, duplicate prevention,
cooldown rate limiting, and emits live `graph_delta` SSE events.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from app import database
from app.services.event_bus import event_bus

MAX_PIVOT_DEPTH = 2
PIVOT_COOLDOWN_SECONDS = 30
MAX_PIVOTS_PER_SEARCH = 15

_pivot_cooldowns: Dict[str, float] = {}


def _canonical_pivot_key(node_type: str, value: str) -> str:
    return f"{node_type.strip().lower()}:{value.strip().lstrip('@').lower()}"


def validate_pivot_request(
    search_record: Dict[str, Any],
    *,
    node_id: str,
    node_type: str,
    value: str,
    depth: int,
) -> str:
    """Validate pivot safety rails; return canonical key or raise HTTPException."""
    if depth > MAX_PIVOT_DEPTH:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum pivot depth ({MAX_PIVOT_DEPTH}) reached.",
        )

    search_id = str(search_record.get("id") or "")
    results = search_record.get("results") or {}
    pivot_meta = results.get("_pivot_meta") or {}
    pivoted = pivot_meta.get("pivoted_entities") or []

    if len(pivoted) >= MAX_PIVOTS_PER_SEARCH:
        raise HTTPException(
            status_code=429,
            detail=f"Pivot limit ({MAX_PIVOTS_PER_SEARCH}) reached for this search.",
        )

    canon = _canonical_pivot_key(node_type, value)
    if any(p.get("key") == canon for p in pivoted):
        raise HTTPException(
            status_code=409,
            detail=f"Entity '{value}' has already been pivoted in this search.",
        )

    now = time.monotonic()
    last_ts = _pivot_cooldowns.get(search_id)
    if last_ts is not None and (now - last_ts) < PIVOT_COOLDOWN_SECONDS:
        retry_after = max(1, int(PIVOT_COOLDOWN_SECONDS - (now - last_ts)) + 1)
        raise HTTPException(
            status_code=429,
            detail=f"Pivot cooldown active. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    _pivot_cooldowns[search_id] = now
    return canon


def record_pivot_in_search(
    search_id: str,
    *,
    canon_key: str,
    node_id: str,
    depth: int,
    job_id: str,
) -> None:
    rec = database.get_search(search_id)
    if not rec:
        return
    results = dict(rec.get("results") or {})
    meta = dict(results.get("_pivot_meta") or {})
    pivoted = list(meta.get("pivoted_entities") or [])
    pivoted.append({
        "key": canon_key,
        "node_id": node_id,
        "depth": depth,
        "job_id": job_id,
        "timestamp": time.time(),
    })
    meta["pivoted_entities"] = pivoted
    results["_pivot_meta"] = meta
    database.update_search(search_id, results=results)


def compute_graph_delta(
    prev_graph: Optional[Dict[str, Any]],
    next_graph: Optional[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, int]:
    """Return (new_and_updated_nodes, new_edges, added_nodes_count, added_edges_count)."""
    prev_nodes = {n["id"]: n for n in ((prev_graph or {}).get("nodes") or []) if n.get("id")}
    prev_edges = {e["id"]: e for e in ((prev_graph or {}).get("edges") or []) if e.get("id")}

    delta_nodes: List[Dict[str, Any]] = []
    added_nodes = 0
    for n in (next_graph or {}).get("nodes") or []:
        nid = n.get("id")
        if not nid:
            continue
        if nid not in prev_nodes:
            added_nodes += 1
            delta_nodes.append(n)
        elif n.get("confidence") != prev_nodes[nid].get("confidence"):
            delta_nodes.append(n)

    delta_edges: List[Dict[str, Any]] = []
    for e in (next_graph or {}).get("edges") or []:
        eid = e.get("id")
        if eid and eid not in prev_edges:
            delta_edges.append(e)

    return delta_nodes, delta_edges, added_nodes, len(delta_edges)


async def run_graph_pivot_scan(
    *,
    search_id: str,
    node_id: str,
    node_type: str,
    value: str,
    depth: int,
    job_id: str,
) -> Dict[str, Any]:
    """Execute a graph node pivot and stream graph_delta over SSE."""
    from app.services.osint_runner import run_pivot_deep_scan

    rec = database.get_search(search_id)
    prev_graph = ((rec or {}).get("results") or {}).get("identity_graph") or {"nodes": [], "edges": []}

    event_bus.reopen(search_id)
    event_bus.publish(
        search_id,
        "pivot_started",
        {
            "job_id": job_id,
            "node_id": node_id,
            "pivot_type": node_type,
            "pivot_value": value,
            "depth": depth,
        },
    )

    try:
        await database.update_background_job(job_id, status="running", progress_total=1)
        handle = value.strip().lstrip("@")
        if "@" in handle and node_type in ("email", "seed"):
            handle = handle.split("@", 1)[0]

        await run_pivot_deep_scan(search_id, handle, include_maigret=True)

        updated_rec = database.get_search(search_id)
        next_graph = ((updated_rec or {}).get("results") or {}).get("identity_graph") or {"nodes": [], "edges": []}
        delta_nodes, delta_edges, added_n, added_e = compute_graph_delta(prev_graph, next_graph)

        event_bus.publish(
            search_id,
            "graph_delta",
            {
                "job_id": job_id,
                "pivot_node_id": node_id,
                "depth": depth,
                "nodes": delta_nodes,
                "edges": delta_edges,
            },
        )
        event_bus.complete(
            search_id,
            "pivot_complete",
            {
                "job_id": job_id,
                "node_id": node_id,
                "added_nodes": added_n,
                "added_edges": added_e,
                "progress": 100,
            },
        )
        await database.update_background_job(
            job_id,
            status="completed",
            progress_current=1,
            progress_total=1,
            result_ref={"search_id": search_id, "added_nodes": added_n, "added_edges": added_e},
        )
        return {"added_nodes": added_n, "added_edges": added_e}
    except Exception as exc:
        event_bus.complete(
            search_id,
            "pivot_error",
            {"job_id": job_id, "node_id": node_id, "error": str(exc)},
        )
        await database.update_background_job(job_id, status="failed", error_message=str(exc))
        raise


def reset_pivot_cooldowns() -> None:
    """Clear in-memory pivot cooldowns (used by tests)."""
    _pivot_cooldowns.clear()

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.services.geo_service import extract_search_geo, sanitize_location_query
from app.services.pivot_guard import compute_graph_delta, reset_pivot_cooldowns
from app.services.timeline_service import extract_search_timeline, normalize_date


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(database, "get_supabase", lambda: None)
    database._memory_store["searches"].clear()
    database._memory_store["background_jobs"].clear()
    database._memory_store["cases"].clear()
    database._memory_store["case_searches"].clear()
    database._memory_store["case_notes"].clear()
    database._memory_store["geocode_cache"].clear()
    reset_pivot_cooldowns()
    return TestClient(app)


def test_timeline_date_normalization_and_extraction():
    assert normalize_date("2020")[1:] == ("2020", "year")
    assert normalize_date("2021-06")[1:] == ("2021-06", "month")
    assert normalize_date("20190512142201")[1:] == ("2019-05-12", "exact")
    assert normalize_date("2023-08-14T12:30:00Z")[1:] == ("2023-08-14", "exact")

    rec = {
        "id": "s-1",
        "results": {
            "domain": {"domain": "example.com", "creation_date": "2010-01-15"},
            "breaches": [{"name": "LeakDB", "breach_date": "2021-06", "data_classes": ["Passwords"]}],
            "public_records": {
                "wayback": [{"target_url": "https://example.com", "first_ts": "20150401120000", "snapshot_count": 5}],
                "academic_profiles": [{"display_name": "Alice", "recent_works": [{"title": "Paper", "publication_year": 2022}]}],
            },
        },
    }
    events = extract_search_timeline(rec)
    assert len(events) == 4
    assert events[0]["date_display"] == "2022"
    assert any(e["severity"] == "critical" for e in events)


@pytest.mark.asyncio
async def test_geo_sanitization_and_offline_gazetteer(monkeypatch):
    monkeypatch.setattr(database, "get_supabase", lambda: None)
    database._memory_store["geocode_cache"].clear()

    assert sanitize_location_query("123 Main St, Apt 4B, Berlin, Germany") == "Main St, , Berlin, Germany" or "Berlin" in str(sanitize_location_query("123 Main St, Apt 4B, Berlin, Germany"))
    assert sanitize_location_query("remote") is None
    assert sanitize_location_query("localhost") is None

    rec = {
        "id": "s-geo-1",
        "results": {
            "github": {"found": True, "username": "alice", "location": "Berlin, Germany"},
            "phone": {"e164": "+447700900123"},
        },
    }
    geo = await extract_search_geo(rec)
    assert geo["stats"]["total_points"] == 2
    assert set(geo["stats"]["countries"]) == {"DE", "GB"}


def test_case_workspace_lifecycle_and_graph_fusion(client: TestClient):
    s1 = database.create_search(None, "alice@example.com")
    database.update_search(
        s1["id"],
        status="completed",
        results={
            "target": "alice@example.com",
            "identity_graph": {
                "nodes": [
                    {"id": "n1", "label": "alice@example.com", "node_type": "seed", "confidence": 0.9},
                    {"id": "n2", "label": "alice_dev", "node_type": "pivot", "confidence": 0.7},
                ],
                "edges": [{"id": "e1", "source": "n1", "target": "n2", "relationship": "handle", "confidence": 0.7}],
            },
        },
    )
    s2 = database.create_search(None, "alice_dev")
    database.update_search(
        s2["id"],
        status="completed",
        results={
            "target": "alice_dev",
            "identity_graph": {
                "nodes": [
                    {"id": "m1", "label": "alice_dev", "node_type": "pivot", "confidence": 0.8},
                    {"id": "m2", "label": "GitHub: alice_dev", "node_type": "social", "confidence": 0.85},
                ],
                "edges": [{"id": "e2", "source": "m1", "target": "m2", "relationship": "profile", "confidence": 0.85}],
            },
        },
    )

    c_resp = client.post("/api/v1/cases", json={"title": "Case Alpha", "tags": ["test"]})
    assert c_resp.status_code == 201
    case_id = c_resp.json()["case"]["id"]

    assert client.post(f"/api/v1/cases/{case_id}/searches", json={"search_id": s1["id"]}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/searches", json={"search_id": s2["id"]}).status_code == 200

    n_resp = client.post(f"/api/v1/cases/{case_id}/notes", json={"title": "Lead", "content": "**Confirmed**"})
    assert n_resp.status_code == 201

    g_resp = client.get(f"/api/v1/cases/{case_id}/graph")
    assert g_resp.status_code == 200
    stats = g_resp.json()["graph"]["stats"]
    assert stats["node_count"] == 3  # alice_dev fused across s1 and s2
    assert stats["corroborated_nodes"] == 1

    exp_resp = client.get(f"/api/v1/cases/{case_id}/export?format=envelope")
    assert exp_resp.status_code == 200
    assert exp_resp.json()["dossier"]["schema_version"] == "1.0"


def test_pivot_safety_and_graph_delta(client: TestClient, monkeypatch):
    async def _noop_pivot(*args, **kwargs):
        return {"added_nodes": 0, "added_edges": 0}

    monkeypatch.setattr("app.services.pivot_guard.run_graph_pivot_scan", _noop_pivot)

    s = database.create_search(None, "alice@example.com")
    database.update_search(s["id"], status="completed", results={"target": "alice@example.com"})

    # Invalid depth > 2
    bad_depth = client.post(
        f"/api/v1/search/{s['id']}/graph-pivot",
        json={"node_id": "n1", "node_type": "username", "value": "alice_dev", "depth": 3},
    )
    assert bad_depth.status_code == 422

    # Valid pivot
    ok_resp = client.post(
        f"/api/v1/search/{s['id']}/graph-pivot",
        json={"node_id": "n1", "node_type": "username", "value": "alice_dev", "depth": 1},
    )
    assert ok_resp.status_code == 202
    assert ok_resp.json()["status"] == "queued"

    # Duplicate pivot -> 409
    dup_resp = client.post(
        f"/api/v1/search/{s['id']}/graph-pivot",
        json={"node_id": "n1", "node_type": "username", "value": "alice_dev", "depth": 1},
    )
    assert dup_resp.status_code == 409

    # Different entity within cooldown -> 429
    cd_resp = client.post(
        f"/api/v1/search/{s['id']}/graph-pivot",
        json={"node_id": "n2", "node_type": "username", "value": "alice_alt", "depth": 1},
    )
    assert cd_resp.status_code == 429

    # Delta helper check
    prev = {"nodes": [{"id": "n1", "confidence": 0.7}], "edges": []}
    nxt = {
        "nodes": [{"id": "n1", "confidence": 0.7}, {"id": "n2", "confidence": 0.85}],
        "edges": [{"id": "e1", "source": "n1", "target": "n2"}],
    }
    dn, de, an, ae = compute_graph_delta(prev, nxt)
    assert an == 1 and ae == 1 and len(dn) == 1 and len(de) == 1

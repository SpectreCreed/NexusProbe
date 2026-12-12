from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.models import ModuleProgressEvent


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(database, "get_supabase", lambda: None)
    database._memory_store["searches"].clear()
    database._memory_store["background_jobs"].clear()
    return TestClient(app)


def test_health_endpoint(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "redis_configured" in body


def test_module_progress_event_model():
    ev = ModuleProgressEvent(
        search_id="s-1",
        module="github",
        status="completed",
        duration_ms=145,
        findings_count=3,
    )
    assert ev.module == "github"
    assert ev.status == "completed"
    assert ev.findings_count == 3


def test_quick_index_and_diff_query(client: TestClient):
    s1 = database.create_search(None, "alice@example.com")
    database.update_search(
        s1["id"],
        status="completed",
        results={"target": "alice@example.com", "email": "alice@example.com", "risk": {"score": 10, "label": "Low", "color": "#10b981"}},
    )
    s2 = database.create_search(None, "alice@example.com")
    database.update_search(
        s2["id"],
        status="completed",
        results={
            "target": "alice@example.com",
            "email": "alice@example.com",
            "risk": {"score": 45, "label": "Medium", "color": "#f59e0b"},
            "breaches": [{"name": "TestBreach", "domain": "example.com"}],
        },
    )

    qi = client.get("/api/v1/search/quick-index")
    assert qi.status_code == 200
    items = qi.json()["items"]
    assert len(items) == 2

    diff_resp = client.get(f"/api/v1/diff?base_id={s1['id']}&compare_id={s2['id']}")
    assert diff_resp.status_code == 200
    diff = diff_resp.json()
    assert diff["risk_delta"] == 35
    assert len(diff["added_breaches"]) == 1


@pytest.mark.asyncio
async def test_jobs_list_get_and_cancel(client: TestClient):
    job = await database.create_background_job(
        user_id=None,
        job_type="bulk_scan",
        payload={"batch_id": "b-1"},
        progress_total=5,
    )
    list_resp = client.get("/api/v1/jobs")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["jobs"]) == 1

    get_resp = client.get(f"/api/v1/jobs/{job['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["job"]["status"] == "queued"

    cancel_resp = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["job"]["status"] == "cancelled"

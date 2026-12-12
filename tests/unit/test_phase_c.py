from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.services import optout, redaction_service, report_builder


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(database, "get_supabase", lambda: None)
    database._memory_store["searches"].clear()
    database._memory_store["optout_requests"].clear()
    database._memory_store["remediation_items"].clear()
    database._memory_store["shared_reports"].clear()
    database._memory_store["report_branding"].clear()
    optout._memory_optouts.clear()
    return TestClient(app)


@pytest.mark.asyncio
async def test_optout_hmac_legacy_and_dns_txt(client: TestClient, monkeypatch):
    # Legacy hash check
    legacy_h = optout._legacy_sha256_hash("legacy@example.com", "email")
    optout._memory_optouts.add(legacy_h)
    assert await optout.is_opted_out("legacy@example.com", "email") is True

    # DNS TXT challenge flow
    req_resp = client.post(
        "/api/v1/optout/request",
        json={"target": "example.org", "target_type": "domain", "verification_method": "dns_txt"},
    )
    assert req_resp.status_code == 200
    body = req_resp.json()
    token = body["challenge_token"]
    assert token.startswith("nexusprobe-verify=")

    monkeypatch.setattr(optout, "_resolve_txt_records", lambda dom: [token])
    ver_resp = client.post("/api/v1/optout/verify", json={"request_id": body["request_id"]})
    assert ver_resp.status_code == 200
    assert ver_resp.json()["status"] == "verified"
    assert await optout.is_opted_out("example.org", "domain") is True


def test_self_audit_remediation_and_scoring(client: TestClient):
    s = database.create_search(None, "alice@example.com")
    database.update_search(
        s["id"],
        status="completed",
        results={
            "target": "alice@example.com",
            "email": "alice@example.com",
            "breaches": [{"name": "LeakDB", "data_classes": ["Passwords"]}],
            "github": {"found": True, "username": "alice", "email": "alice@example.com"},
            "gravatar": {"found": True},
        },
    )

    gen = client.post(f"/api/v1/self-audit/{s['id']}/generate")
    assert gen.status_code == 200
    summary = gen.json()["summary"]
    assert summary["exposure_reduction_score"] == 0
    assert summary["total_count"] >= 3

    first_id = summary["items"][0]["id"]
    patch = client.patch(f"/api/v1/self-audit/items/{first_id}", json={"status": "done"})
    assert patch.status_code == 200
    assert patch.json()["summary"]["exposure_reduction_score"] > 0

    # Re-generate preserves 'done' status
    gen2 = client.post(f"/api/v1/self-audit/{s['id']}/generate")
    assert gen2.status_code == 200
    assert gen2.json()["summary"]["completed_count"] == 1


def test_redaction_and_share_lifecycle(client: TestClient):
    s = database.create_search(None, "alice@example.com")
    database.update_search(
        s["id"],
        status="completed",
        results={
            "target": "alice@example.com",
            "email": "alice@example.com",
            "breaches": [{"name": "AcmeLeak", "breach_date": "2023-01"}],
            "domain": {"domain": "example.com", "ip_addresses": ["203.0.113.42"]},
        },
    )

    # Create passphrase-protected, max_views=1 partial share
    c_resp = client.post(
        "/api/v1/shares",
        json={
            "resource_type": "search",
            "resource_id": s["id"],
            "redaction_mode": "partial",
            "passphrase": "secret123",
            "max_views": 1,
            "expires_in_hours": 24,
        },
    )
    assert c_resp.status_code == 201
    token = c_resp.json()["token"]
    share_id = c_resp.json()["share"]["id"]

    # Missing passphrase -> 401
    assert client.post(f"/api/v1/public/shares/{token}", json={}).status_code == 401

    # Valid passphrase -> 200 with redacted email & IP + security headers
    ok = client.post(f"/api/v1/public/shares/{token}", json={"passphrase": "secret123"})
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "no-store"
    assert ok.headers["x-robots-tag"] == "noindex, nofollow"
    assert "alice@example.com" not in ok.text
    assert "203.0.113.42" not in ok.text

    # 2nd view exceeds max_views=1 -> 410 Gone
    gone = client.post(f"/api/v1/public/shares/{token}", json={"passphrase": "secret123"})
    assert gone.status_code == 410

    # Revoke & unknown token
    assert client.delete(f"/api/v1/shares/{share_id}").status_code == 200
    assert client.post("/api/v1/public/shares/nonexistent-token", json={}).status_code == 404


@pytest.mark.asyncio
async def test_branding_report_builder_and_ssrf_block(client: TestClient):
    put_resp = client.put(
        "/api/v1/settings/branding",
        json={
            "org_name": "RedTeam Sec",
            "primary_color": "#1E293B",
            "default_tlp": "TLP:RED",
            "footer_text": "Internal Only",
        },
    )
    assert put_resp.status_code == 200

    # SSRF logo check
    assert await report_builder.fetch_safe_logo_bytes("http://127.0.0.1/logo.png") is None
    assert await report_builder.fetch_safe_logo_bytes("https://169.254.169.254/latest/meta-data") is None

    s = database.create_search(None, "alice@example.com")
    database.update_search(
        s["id"],
        status="completed",
        results={"target": "alice@example.com", "risk": {"score": 50, "label": "Medium", "color": "#f59e0b"}},
    )

    html_resp = client.post(
        "/api/v1/export/custom",
        json={"search_id": s["id"], "format": "html", "tlp_level": "TLP:RED"},
    )
    assert html_resp.status_code == 200
    assert "TLP:RED" in html_resp.text
    assert "RedTeam Sec" in html_resp.text

    pdf_resp = client.post(
        "/api/v1/export/custom",
        json={"search_id": s["id"], "format": "pdf", "tlp_level": "TLP:AMBER"},
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")

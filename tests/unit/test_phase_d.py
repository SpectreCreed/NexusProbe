from __future__ import annotations

import asyncio
import base64
import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.services import alert_service, provider_context, watchlist_service
from app.utils.crypto import (
    VaultDecryptionError,
    build_byok_aad,
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(database, "get_supabase", lambda: None)
    database._memory_store["searches"].clear()
    database._memory_store["watchlists"].clear()
    database._memory_store["alert_channels"].clear()
    database._memory_store["alert_deliveries"].clear()
    database._memory_store["api_keys"].clear()
    database._memory_store["user_provider_keys"].clear()
    return TestClient(app)


def test_crypto_roundtrip_aad_and_tamper():
    aad_a = build_byok_aad("userA", "openai")
    aad_b = build_byok_aad("userB", "openai")
    c1 = encrypt_secret("sk-super-secret-1234", aad=aad_a)
    c2 = encrypt_secret("sk-super-secret-1234", aad=aad_a)
    assert c1.startswith("v1:")
    assert c1 != c2  # distinct nonces
    assert decrypt_secret(c1, aad=aad_a) == "sk-super-secret-1234"
    assert mask_secret("sk-super-secret-1234") == "...1234"

    with pytest.raises(VaultDecryptionError):
        decrypt_secret(c1, aad=aad_b)

    raw = bytearray(base64.urlsafe_b64decode(c1[3:].encode("ascii")))
    raw[-1] ^= 0xFF
    tampered = "v1:" + base64.urlsafe_b64encode(bytes(raw)).decode("ascii")
    with pytest.raises(VaultDecryptionError):
        decrypt_secret(tampered, aad=aad_a)


def test_ssrf_url_validation_and_channel_creation(client: TestClient, monkeypatch):
    for bad_url in [
        "http://example.com/hook",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/hook",
        "https://192.168.1.10/hook",
        "https://[::1]/hook",
        "https://user:pass@hooks.example.com/hook",
    ]:
        with pytest.raises(alert_service.SSRFBlockedError):
            alert_service.validate_outbound_url(bad_url)

    resp = client.post(
        "/api/v1/alerts/channels",
        json={
            "name": "Bad Hook",
            "channel_type": "webhook",
            "config": {"url": "https://127.0.0.1/hook"},
        },
    )
    assert resp.status_code == 400

    # Mock public DNS resolution for valid channel
    monkeypatch.setattr(
        alert_service.socket,
        "getaddrinfo",
        lambda host, port, type=0: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    ok_resp = client.post(
        "/api/v1/alerts/channels",
        json={
            "name": "Valid Hook",
            "channel_type": "webhook",
            "config": {"url": "https://hooks.example.com/nexus"},
        },
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["signing_secret"].startswith("whsec_")


@pytest.mark.asyncio
async def test_api_keys_scopes_and_byok_isolation(client: TestClient):
    # Mint read-only API key
    k_resp = client.post(
        "/api/v1/developer/api-keys",
        json={"name": "Reader", "scopes": ["watchlists:read"]},
    )
    assert k_resp.status_code == 201
    raw_key = k_resp.json()["api_key"]
    key_id = k_resp.json()["key"]["id"]
    assert raw_key.startswith("nxp_live_")

    # Valid scope succeeds
    assert client.get("/api/v1/watchlists", headers={"X-API-Key": raw_key}).status_code == 200
    # Missing scope -> 403
    assert (
        client.post(
            "/api/v1/watchlists",
            json={"target_value": "a@example.com"},
            headers={"X-API-Key": raw_key},
        ).status_code
        == 403
    )
    # API key cannot mint other API keys -> 403
    assert (
        client.post(
            "/api/v1/developer/api-keys",
            json={"name": "Escalate", "scopes": ["watchlists:read"]},
            headers={"X-API-Key": raw_key},
        ).status_code
        == 403
    )

    # Revoke -> 401
    assert client.delete(f"/api/v1/developer/api-keys/{key_id}").status_code == 200
    assert client.get("/api/v1/watchlists", headers={"X-API-Key": raw_key}).status_code == 401

    # BYOK upsert + ContextVar isolation
    client.put("/api/v1/settings/byok/openai", json={"api_key": "sk-guest-key-9999"})
    list_byok = client.get("/api/v1/settings/byok").json()["providers"]
    openai_row = next(p for p in list_byok if p["provider"] == "openai")
    assert openai_row["configured"] is True
    assert openai_row["key_hint"] == "...9999"

    async with provider_context.use_user_providers("guest"):
        assert provider_context.get_provider_key("openai") == "sk-guest-key-9999"
    assert provider_context.get_provider_key("openai") is None


@pytest.mark.asyncio
async def test_watchlist_diff_to_alert_and_auto_pause(client: TestClient, monkeypatch):
    # Create watchlist
    w_resp = client.post(
        "/api/v1/watchlists",
        json={"target_value": "alice@example.com", "target_type": "email", "alert_on": "risk_increase"},
    )
    assert w_resp.status_code == 201
    wl_id = w_resp.json()["watchlist"]["id"]

    # Duplicate target -> 409
    assert (
        client.post(
            "/api/v1/watchlists",
            json={"target_value": "alice@example.com", "target_type": "email"},
        ).status_code
        == 409
    )

    # Mock osint_runner.run_osint and alert_service.dispatch_watchlist_alert
    scan_calls = {"n": 0}
    dispatched = []

    async def _fake_run_osint(search_id: str, query: str, **kwargs):
        scan_calls["n"] += 1
        score = 20 if scan_calls["n"] == 1 else 65
        breaches = [] if scan_calls["n"] == 1 else [{"name": "NewBreach", "domain": "example.com"}]
        database.update_search(
            search_id,
            status="completed",
            results={
                "target": query,
                "email": query,
                "risk": {"score": score, "label": "Medium", "color": "#f59e0b"},
                "breaches": breaches,
            },
        )

    async def _fake_dispatch(user_id, wl, diff, event_type="watchlist.diff"):
        dispatched.append((event_type, diff))
        return []

    monkeypatch.setattr("app.services.osint_runner.run_osint", _fake_run_osint)
    monkeypatch.setattr(alert_service, "dispatch_watchlist_alert", _fake_dispatch)

    # Run 1 (baseline) -> no alert
    r1 = client.post(f"/api/v1/watchlists/{wl_id}/run-now?sync=true")
    assert r1.status_code == 200
    assert r1.json()["result"]["alerted"] is False

    # Run 2 (risk_delta = +45, new breach) -> alert dispatched!
    r2 = client.post(f"/api/v1/watchlists/{wl_id}/run-now?sync=true")
    assert r2.status_code == 200
    assert r2.json()["result"]["alerted"] is True
    assert dispatched[-1][0] == "watchlist.diff"

    # 5 consecutive failures -> auto-pause
    async def _failing_osint(*args, **kwargs):
        raise RuntimeError("Upstream down")

    monkeypatch.setattr("app.services.osint_runner.run_osint", _failing_osint)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            await watchlist_service.execute_watchlist_run(wl_id)

    wl_after = database.get_watchlist(wl_id)
    assert wl_after["is_active"] is False
    assert wl_after["consecutive_failures"] == 5
    assert dispatched[-1][0] == "watchlist.paused"

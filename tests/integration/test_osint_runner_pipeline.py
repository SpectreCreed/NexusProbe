import pytest

from app import database
from app.models import (
    AccountEntry,
    DomainResult,
    GitHubProfile,
    GoogleEcosystem,
    GravatarResult,
    KeybaseResult,
    PgpResult,
    SearchType,
    SocialProfile,
)
from app.services import osint_runner


@pytest.mark.asyncio
async def test_email_scan_promotes_dot_stripped_handle_and_records_telemetry(monkeypatch):
    record = database.create_search(user_id=None, email="chinmay.cb98@gmail.com")
    search_id = record["id"]

    async def _fake_gravatar(_email):
        return GravatarResult(found=False)

    async def _fake_breaches(_email):
        return [], None

    async def _fake_domain(_email):
        return DomainResult(domain="gmail.com")

    async def _fake_holehe(_email):
        return (
            [AccountEntry(service="reddit", exists=True, url="https://reddit.com", category="social")],
            {"checked": 121, "found": 1, "rate_limited": 0, "timed_out": 0, "errored": 0},
        )

    async def _fake_github(_q, target_type=SearchType.EMAIL):
        return GitHubProfile(found=False)

    async def _fake_google(_email):
        return GoogleEcosystem(found=False), None

    async def _fake_pgp(_email):
        return PgpResult(found=False)

    async def _fake_dorks(**_kwargs):
        return []

    async def _fake_social(candidates, domain=None):
        return [
            SocialProfile(
                platform="Reddit",
                username="chinmaycb98",
                url="https://www.reddit.com/user/chinmaycb98",
                display_name="Chinmay",
                source="social_service",
            )
        ]

    async def _fake_keybase(_u):
        return KeybaseResult(found=False)

    maigret_called_with = []

    async def _fake_maigret(handle, **_kwargs):
        maigret_called_with.append(handle)
        return [], []

    monkeypatch.setattr(osint_runner, "fetch_gravatar", _fake_gravatar)
    monkeypatch.setattr(osint_runner, "fetch_breaches", _fake_breaches)
    monkeypatch.setattr(osint_runner, "fetch_domain_intel", _fake_domain)
    monkeypatch.setattr(osint_runner, "check_accounts_with_telemetry", _fake_holehe)
    monkeypatch.setattr(osint_runner, "fetch_github_profile", _fake_github)
    monkeypatch.setattr(osint_runner, "fetch_google_ecosystem", _fake_google)
    monkeypatch.setattr(osint_runner, "fetch_pgp_profile", _fake_pgp)
    monkeypatch.setattr(osint_runner, "fetch_dork_results", _fake_dorks)
    monkeypatch.setattr(osint_runner, "check_social_profiles", _fake_social)
    monkeypatch.setattr(osint_runner, "fetch_keybase_profile", _fake_keybase)
    monkeypatch.setattr(osint_runner, "scan_username_maigret", _fake_maigret)
    monkeypatch.setattr(osint_runner, "MAIGRET_AVAILABLE", True)

    await osint_runner.run_osint(search_id, "chinmay.cb98@gmail.com", SearchType.EMAIL, force_refresh=True)

    saved = database.get_search(search_id)
    assert saved is not None
    assert saved["status"] == "completed"
    res = saved["results"]
    assert "chinmaycb98" in maigret_called_with
    assert len(res["module_statuses"]) >= 7
    assert res["unified_identity"] is not None
    assert "chinmaycb98" in res["unified_identity"]["verified_handles"]

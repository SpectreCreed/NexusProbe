import pytest

from app.services import holehe_service


def test_parse_holehe_output_preserves_recovery_hints():
    raw = [
        {
            "name": "github",
            "domain": "github.com",
            "exists": True,
            "rateLimit": False,
            "emailrecovery": "c***@gmail.com",
            "phoneNumber": None,
            "others": None,
        },
        {
            "name": "twitter",
            "domain": "twitter.com",
            "exists": False,
            "rateLimit": False,
        },
    ]
    entries = holehe_service._parse_holehe_output(raw)
    assert len(entries) == 1
    assert entries[0].service == "github"
    assert entries[0].category == "developer"
    assert entries[0].url == "https://github.com"
    assert entries[0].extra["email_recovery"] == "c***@gmail.com"


@pytest.mark.asyncio
async def test_check_accounts_with_telemetry_uses_inprocess_trio(monkeypatch):
    async def _fake_trio(email: str):
        return (
            [{"name": "spotify", "domain": "spotify.com", "exists": True, "rateLimit": False}],
            {"checked": 120, "found": 0, "rate_limited": 1, "timed_out": 0, "errored": 0},
        )

    monkeypatch.setattr(holehe_service, "_run_holehe_trio", _fake_trio)
    entries, stats = await holehe_service.check_accounts_with_telemetry("user@example.com")
    assert len(entries) == 1
    assert entries[0].service == "spotify"
    assert stats["checked"] == 120
    assert stats["found"] == 1

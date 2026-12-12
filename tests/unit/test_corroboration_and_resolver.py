import pytest

from app.models import (
    AccountEntry,
    ConfidenceLevel,
    DiscoveredPivot,
    OsintResults,
    SearchType,
    SocialProfile,
)
from app.services.osint_runner import _promote_corroborated_pivots
from app.services.resolver import _is_placeholder_avatar_url, resolve_entities


def test_promote_corroborated_pivots_via_holehe_overlap():
    pivots = [
        DiscoveredPivot(
            pivot_type="username",
            value="chinmaycb98",
            source="email.dot_stripped",
            confidence=ConfidenceLevel.MEDIUM,
        )
    ]
    accounts = [AccountEntry(service="reddit", exists=True)]
    socials = [
        SocialProfile(
            platform="Reddit",
            username="chinmaycb98",
            url="https://www.reddit.com/user/chinmaycb98",
            display_name="Chinmay",
        )
    ]
    updated, promoted = _promote_corroborated_pivots(
        pivots,
        accounts=accounts,
        social_profiles=socials,
        github_result=None,
        keybase_result=None,
    )
    assert len(promoted) == 1
    assert updated[0].confidence == ConfidenceLevel.HIGH
    assert "corroborated" in updated[0].source


def test_placeholder_avatar_detection():
    assert _is_placeholder_avatar_url("https://www.gravatar.com/avatar/abc?s=400&d=mp&r=g") is True
    assert _is_placeholder_avatar_url("https://avatars.githubusercontent.com/u/12345?v=4") is False


@pytest.mark.asyncio
async def test_resolve_entities_builds_unified_identity_and_tiers():
    results = OsintResults(
        email="alex.dev99@gmail.com",
        target="alex.dev99@gmail.com",
        target_type=SearchType.EMAIL,
        pivots=[
            DiscoveredPivot(
                pivot_type="username",
                value="alexdev99",
                source="github.login",
                confidence=ConfidenceLevel.HIGH,
            )
        ],
        social_profiles=[
            SocialProfile(
                platform="Dev.to",
                username="alexdev99",
                url="https://dev.to/alexdev99",
                display_name="Alex Dev",
                bio="Systems engineer",
                source="social_service",
            ),
            SocialProfile(
                platform="SomeSite",
                username="alex",
                url="https://example.com/alex",
                source="maigret",
            ),
        ],
    )
    resolved = await resolve_entities(results, "alex.dev99@gmail.com", SearchType.EMAIL)
    assert resolved.unified_identity is not None
    assert "alexdev99" in resolved.unified_identity.verified_handles
    assert resolved.social_profiles[0].username == "alexdev99"
    assert resolved.social_profiles[1].verification_tier == "UNVERIFIED"

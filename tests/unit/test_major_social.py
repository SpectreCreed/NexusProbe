"""YouTube HTML, major-social URL parsing, resolver scoring, and SERP query builder."""

import pytest

from app.models import ConfidenceLevel, OsintResults, SearchType, SocialProfile
from app.services.dork_service import build_major_social_serp_queries, parse_major_social_profile_url
from app.services.resolver import resolve_entities
from app.services.social_service import parse_youtube_channel_html


_VALID_YT_HTML = """
<html><head>
<link rel="canonical" href="https://www.youtube.com/@TestCreator" />
<meta property="og:url" content="https://www.youtube.com/@TestCreator" />
<meta property="og:title" content="Test Creator - YouTube" />
<meta property="og:image" content="https://yt3.googleusercontent.com/avatar.jpg" />
</head></html>
"""

_CONSENT_YT_HTML = """
<html><head><title>Before you continue to YouTube</title></head></html>
"""

_NOT_FOUND_YT_HTML = """
<html><head>
<meta property="og:url" content="https://www.youtube.com/@Nobody" />
<meta property="og:title" content="404 Not Found" />
</head></html>
"""


def test_youtube_channel_html_parses_metadata():
    profile = parse_youtube_channel_html(_VALID_YT_HTML, "TestCreator")
    assert profile is not None
    assert profile.platform == "YouTube"
    assert profile.username == "TestCreator"
    assert profile.metadata.get("existence_confirmed") is True
    assert profile.display_name == "Test Creator"


def test_youtube_consent_page_not_confirmed():
    assert parse_youtube_channel_html(_CONSENT_YT_HTML, "x") is None


def test_youtube_404_title_not_confirmed():
    assert parse_youtube_channel_html(_NOT_FOUND_YT_HTML, "Nobody") is None


def test_instagram_profile_url_accepted():
    prof = parse_major_social_profile_url(
        "https://www.instagram.com/janedoe/",
        known_handles={"janedoe"},
    )
    assert prof is not None
    assert prof.platform == "Instagram"
    assert prof.username == "janedoe"
    assert prof.metadata.get("existence_confirmed") is True


def test_instagram_reel_rejected():
    assert parse_major_social_profile_url("https://www.instagram.com/reel/ABC123/") is None


def test_facebook_vanity_accepted():
    prof = parse_major_social_profile_url(
        "https://www.facebook.com/john.smith",
        known_handles={"john.smith"},
    )
    assert prof is not None
    assert prof.platform == "Facebook"
    assert prof.username == "john.smith"


def test_facebook_groups_rejected():
    assert parse_major_social_profile_url("https://www.facebook.com/groups/12345") is None


def test_youtube_watch_rejected():
    assert parse_major_social_profile_url("https://www.youtube.com/watch?v=abc") is None


@pytest.mark.asyncio
async def test_resolver_confirmed_handle_scores_likely():
    handle = "testcreator"
    results = OsintResults(
        social_profiles=[
            SocialProfile(
                platform="YouTube",
                username=handle,
                url=f"https://www.youtube.com/@{handle}",
                confidence=ConfidenceLevel.MEDIUM,
                source="social_service",
                metadata={"existence_confirmed": True},
            )
        ]
    )
    resolved = await resolve_entities(results, query=handle, search_type=SearchType.USERNAME)
    sp = resolved.social_profiles[0]
    assert sp.confidence_score >= 0.50
    assert sp.bucket == "likely"


@pytest.mark.asyncio
async def test_resolver_name_only_slug_stays_possible():
    results = OsintResults(
        social_profiles=[
            SocialProfile(
                platform="Instagram",
                username="randomslug",
                url="https://www.instagram.com/randomslug",
                confidence=ConfidenceLevel.LOW,
                source="social_serp",
                metadata={},
            )
        ]
    )
    resolved = await resolve_entities(results, query="janedoe", search_type=SearchType.USERNAME)
    sp = resolved.social_profiles[0]
    assert sp.bucket == "possible"
    assert sp.confidence_score < 0.40


def test_major_social_queries_independent_of_seven_cap():
    phone_queries = [
        '"+15551212"',
        '( "+15551212" ) (site:linkedin.com OR site:facebook.com)',
        '( "+15551212" ) (filetype:pdf OR filetype:xlsx)',
        '( "+15551212" ) (site:pastebin.com OR site:github.com)',
    ]
    email_queries = ['"a@b.com"', 'site:linkedin.com "a@b.com"', 'site:pastebin.com "a@b.com"']
    assert len(phone_queries) + len(email_queries) >= 7
    major = build_major_social_serp_queries(username="janedoe", full_name="Jane Doe")
    assert len(major) == 2
    assert "instagram.com/janedoe" in major[0][0]
    assert "youtube.com" in major[1][0]
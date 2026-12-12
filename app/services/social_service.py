"""
Curated Social Service — async httpx checkers for high-signal public platforms
that expose structured JSON/HTML profile metadata without authwalls.
"""
from __future__ import annotations

import asyncio
import html
import re
from typing import Optional
from urllib.parse import quote, unquote

import httpx

from app.models import ConfidenceLevel, SocialProfile

_TIMEOUT = 6.0
_CONCURRENCY = 8
_USER_AGENT = "NexusProbe/1.0 (OSINT Public Profile Lookup)"
_TAG_RE = re.compile(r"<[^>]+>")
_PYPI_NAME_RE = re.compile(r'<h1[^>]*class="author-profile__name"[^>]*>(.*?)</h1>', re.DOTALL)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_SOFT_404_MARKERS = ("page not found", "404", "sign in", "log in", "just a moment", "access denied")
_META_CONTENT_RE = re.compile(
    r'<meta\s+(?:property|name)=["\'](?P<key>og:[^"\']+|og:[^"\']+)["\']\s+content=["\'](?P<val>[^"\']+)["\']'
    r'|<meta\s+content=["\'](?P<val2>[^"\']+)["\']\s+(?:property|name)=["\'](?P<key2>og:[^"\']+)["\']',
    re.IGNORECASE,
)
_LINK_CANONICAL_RE = re.compile(
    r'<link\s+rel=["\']canonical["\']\s+href=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_YT_CHANNEL_PATH_RE = re.compile(
    r"youtube\.com/(?:@(?P<handle>[\w.-]+)|channel/(?P<channel>UC[\w-]+)|c/(?P<custom>[\w.-]+)|user/(?P<user>[\w.-]+))",
    re.IGNORECASE,
)
_YT_INCONCLUSIVE_MARKERS = ("before you continue", "consent.youtube", "just a moment", "unusual traffic")


def _is_soft_404_html(html_text: str) -> bool:
    m = _TITLE_RE.search(html_text[:4096])
    if not m:
        return False
    title = _clean_html(m.group(1)) or ""
    low = title.lower()
    return any(marker in low for marker in _SOFT_404_MARKERS)

_FREEMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
}


def _extract_og_tags(html_text: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for m in _META_CONTENT_RE.finditer(html_text[:65536]):
        key = (m.group("key") or m.group("key2") or "").lower()
        val = m.group("val") or m.group("val2") or ""
        if key.startswith("og:"):
            tags[key] = unquote(val).strip()
    return tags


def _youtube_page_inconclusive(html_text: str) -> bool:
    low = html_text[:8192].lower()
    if any(marker in low for marker in _YT_INCONCLUSIVE_MARKERS):
        return True
    return _is_soft_404_html(html_text)


def parse_youtube_channel_html(
    html_text: str,
    requested_handle: str,
) -> Optional[SocialProfile]:
    """
    Parse a public YouTube @handle page. Used by the live checker and unit tests.
    """
    if _youtube_page_inconclusive(html_text):
        return None
    og = _extract_og_tags(html_text)
    canonical_m = _LINK_CANONICAL_RE.search(html_text[:65536])
    profile_url = og.get("og:url") or (canonical_m.group(1) if canonical_m else None)
    if not profile_url or "youtube.com" not in profile_url.lower():
        return None
    path_m = _YT_CHANNEL_PATH_RE.search(profile_url)
    if not path_m:
        return None
    handle = requested_handle.strip().lstrip("@")
    handle_low = handle.lower()
    slug = path_m.group("handle") or path_m.group("custom") or path_m.group("user")
    is_handle_match = slug is not None and slug.lower() == handle_low
    is_channel_id = bool(path_m.group("channel"))
    if not is_handle_match and not is_channel_id:
        return None
    title = og.get("og:title") or ""
    if title and any(m in title.lower() for m in ("not found", "404", "unavailable")):
        return None
    display = title.split(" - YouTube")[0].strip() if title else handle
    username = slug or path_m.group("channel") or handle
    return SocialProfile(
        platform="YouTube",
        username=username,
        url=profile_url.split("?")[0].rstrip("/"),
        display_name=display or username,
        avatar_url=og.get("og:image"),
        confidence=ConfidenceLevel.MEDIUM,
        source="social_service",
        metadata={"existence_confirmed": True},
    )


async def _check_youtube(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    handle = username.strip().lstrip("@")
    if not handle:
        return None
    resp = await client.get(
        f"https://www.youtube.com/@{quote(handle)}",
        headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
    )
    if resp.status_code != 200:
        return None
    profile = parse_youtube_channel_html(resp.text, handle)
    if not profile:
        return None
    profile.confidence = confidence
    profile.source_pivot = source_pivot
    return profile


def _clean_html(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    text = html.unescape(_TAG_RE.sub(" ", raw))
    collapsed = " ".join(text.split()).strip()
    return collapsed or None


async def _check_reddit(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    resp = await client.get(
        f"https://www.reddit.com/user/{quote(username)}/about.json",
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    data = (resp.json() or {}).get("data") or {}
    if not data or data.get("is_suspended"):
        return None
    sub = data.get("subreddit") or {}
    name = data.get("name") or username
    avatar = data.get("icon_img") or data.get("snoovatar_img") or None
    if avatar and "?" in avatar:
        avatar = avatar.split("?", 1)[0]
    return SocialProfile(
        platform="Reddit",
        username=name,
        url=f"https://www.reddit.com/user/{name}",
        display_name=sub.get("title") or name,
        bio=sub.get("public_description") or None,
        avatar_url=avatar,
        confidence=confidence,
        source_pivot=source_pivot,
        metadata={"total_karma": data.get("total_karma")},
    )


async def _check_gitlab(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    resp = await client.get(
        "https://gitlab.com/api/v4/users",
        params={"username": username},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    users = resp.json()
    if not isinstance(users, list) or not users:
        return None
    user = next(
        (u for u in users if str(u.get("username", "")).lower() == username.lower()),
        None,
    )
    if not user:
        return None
    return SocialProfile(
        platform="GitLab",
        username=user.get("username") or username,
        url=user.get("web_url") or f"https://gitlab.com/{username}",
        display_name=user.get("name") or None,
        bio=user.get("bio") or None,
        avatar_url=user.get("avatar_url") or None,
        location=user.get("location") or None,
        confidence=confidence,
        source_pivot=source_pivot,
        metadata={"state": user.get("state")},
    )


async def _check_hackernews(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    resp = await client.get(
        f"https://hacker-news.firebaseio.com/v0/user/{quote(username)}.json",
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    data = resp.json()
    if not isinstance(data, dict) or not data.get("id"):
        return None
    uid = data["id"]
    return SocialProfile(
        platform="HackerNews",
        username=uid,
        url=f"https://news.ycombinator.com/user?id={uid}",
        display_name=uid,
        bio=_clean_html(data.get("about")),
        confidence=confidence,
        source_pivot=source_pivot,
        metadata={"karma": data.get("karma")},
    )


async def _check_bluesky(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    actor = username if "." in username else f"{username}.bsky.social"
    resp = await client.get(
        "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile",
        params={"actor": actor},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    data = resp.json()
    handle = data.get("handle") or actor
    return SocialProfile(
        platform="Bluesky",
        username=handle,
        url=f"https://bsky.app/profile/{handle}",
        display_name=data.get("displayName") or handle,
        bio=data.get("description") or None,
        avatar_url=data.get("avatar") or None,
        followers=data.get("followersCount"),
        confidence=confidence,
        source_pivot=source_pivot,
    )


async def _check_devto(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    resp = await client.get(
        "https://dev.to/api/users/by_username",
        params={"url": username},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    data = resp.json()
    if not isinstance(data, dict) or not data.get("username"):
        return None
    uname = data["username"]
    return SocialProfile(
        platform="Dev.to",
        username=uname,
        url=f"https://dev.to/{uname}",
        display_name=data.get("name") or uname,
        bio=data.get("summary") or None,
        avatar_url=data.get("profile_image") or None,
        location=data.get("location") or None,
        confidence=confidence,
        source_pivot=source_pivot,
        metadata={
            "github_username": data.get("github_username"),
            "twitter_username": data.get("twitter_username"),
        },
    )


async def _check_npm(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    resp = await client.get(
        "https://registry.npmjs.org/-/v1/search",
        params={"text": f"maintainer:{username}", "size": 3},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code != 200:
        return None
    data = resp.json() or {}
    objects = data.get("objects") or []
    if not objects:
        return None

    matched_packages: list[str] = []
    for obj in objects:
        pkg = obj.get("package") or {}
        maintainers = pkg.get("maintainers") or []
        if any(str(m.get("username", "")).lower() == username.lower() for m in maintainers):
            if pkg.get("name"):
                matched_packages.append(pkg["name"])

    if not matched_packages:
        return None

    return SocialProfile(
        platform="npm",
        username=username,
        url=f"https://www.npmjs.com/~{username}",
        display_name=username,
        bio=f"Maintainer of: {', '.join(matched_packages[:3])}",
        confidence=confidence,
        source_pivot=source_pivot,
        metadata={"packages": matched_packages[:3], "total": data.get("total", len(matched_packages))},
    )


async def _check_pypi(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> Optional[SocialProfile]:
    url = f"https://pypi.org/user/{quote(username)}/"
    resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
    if resp.status_code != 200 or _is_soft_404_html(resp.text):
        return None
    name_match = _PYPI_NAME_RE.search(resp.text)
    display_name = _clean_html(name_match.group(1)) if name_match else username
    return SocialProfile(
        platform="PyPI",
        username=username,
        url=url,
        display_name=display_name or username,
        confidence=confidence,
        source_pivot=source_pivot,
    )


async def _check_mastodon(
    client: httpx.AsyncClient,
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
    domain: Optional[str] = None,
) -> Optional[SocialProfile]:
    resp = await client.get(
        "https://mastodon.social/api/v1/accounts/lookup",
        params={"acct": username},
        headers={"User-Agent": _USER_AGENT},
    )
    if resp.status_code == 200:
        data = resp.json()
        if isinstance(data, dict) and data.get("url"):
            return SocialProfile(
                platform="Mastodon",
                username=data.get("acct") or username,
                url=data["url"],
                display_name=data.get("display_name") or username,
                bio=_clean_html(data.get("note")),
                avatar_url=data.get("avatar") or None,
                followers=data.get("followers_count"),
                confidence=confidence,
                source_pivot=source_pivot,
            )

    if domain and domain.lower() not in _FREEMAIL_DOMAINS:
        wf_resp = await client.get(
            f"https://{domain}/.well-known/webfinger",
            params={"resource": f"acct:{username}@{domain}"},
            headers={"User-Agent": _USER_AGENT},
        )
        if wf_resp.status_code == 200:
            wf_data = wf_resp.json() or {}
            for link in wf_data.get("links") or []:
                if link.get("rel") == "http://webfinger.net/rel/profile-page" and link.get("href"):
                    return SocialProfile(
                        platform="Fediverse",
                        username=f"{username}@{domain}",
                        url=link["href"],
                        display_name=username,
                        confidence=confidence,
                        source_pivot=source_pivot,
                    )
    return None


async def check_social_profiles(
    candidates: list[tuple[str, ConfidenceLevel, str]],
    domain: Optional[str] = None,
) -> list[SocialProfile]:
    """
    Concurrently probe curated public platforms for each candidate username.
    Deduplicates candidates case-insensitively (keeping highest confidence).
    """
    rank = {ConfidenceLevel.HIGH: 3, ConfidenceLevel.MEDIUM: 2, ConfidenceLevel.LOW: 1}
    deduped: dict[str, tuple[str, ConfidenceLevel, str]] = {}
    for raw_u, conf, source in candidates:
        u = raw_u.strip().lstrip("@")
        if len(u) < 2 or " " in u:
            continue
        key = u.lower()
        if key not in deduped or rank[conf] > rank[deduped[key][1]]:
            deduped[key] = (u, conf, source)

    if not deduped:
        return []

    sem = asyncio.Semaphore(_CONCURRENCY)

    async def _safe_run(coro) -> Optional[SocialProfile]:
        async with sem:
            try:
                return await coro
            except Exception:
                return None

    async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
        tasks = []
        for username, conf, source in deduped.values():
            tasks.extend([
                _safe_run(_check_reddit(client, username, conf, source)),
                _safe_run(_check_gitlab(client, username, conf, source)),
                _safe_run(_check_hackernews(client, username, conf, source)),
                _safe_run(_check_bluesky(client, username, conf, source)),
                _safe_run(_check_devto(client, username, conf, source)),
                _safe_run(_check_npm(client, username, conf, source)),
                _safe_run(_check_pypi(client, username, conf, source)),
                _safe_run(_check_mastodon(client, username, conf, source, domain=domain)),
                _safe_run(_check_youtube(client, username, conf, source)),
            ])
        results = await asyncio.gather(*tasks)

    profiles: list[SocialProfile] = []
    seen_urls: set[str] = set()
    for profile in results:
        if profile and profile.url not in seen_urls:
            seen_urls.add(profile.url)
            profiles.append(profile)
    return profiles

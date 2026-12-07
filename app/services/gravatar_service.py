"""
Gravatar service — fetches avatar image URL and profile data from Gravatar.
Uses the d=404 trick to detect whether a real custom photo exists.
"""
from __future__ import annotations
import hashlib
import httpx
from typing import Optional
from app.models import GravatarAccount, GravatarResult


def _md5_hash(email: str) -> str:
    return hashlib.md5(email.strip().lower().encode()).hexdigest()


async def fetch_gravatar(email: str) -> GravatarResult:
    """Check Gravatar for a profile linked to this email address.

    Always returns a usable avatar_url (d=mp fallback).
    Sets has_custom_avatar=True only when a real, non-default photo is found.
    Parses extended JSON fields (preferredUsername, aboutMe, urls, accounts).
    """
    email_hash = _md5_hash(email)

    # d=mp: mystery-person silhouette — safe fallback for display
    avatar_url = f"https://www.gravatar.com/avatar/{email_hash}?s=400&d=mp&r=g"
    # d=404: returns HTTP 404 when no custom avatar is set — used for detection only
    check_url = f"https://www.gravatar.com/avatar/{email_hash}?s=1&d=404&r=g"
    profile_url = f"https://www.gravatar.com/{email_hash}.json"

    has_custom_avatar = False
    display_name = None
    profile_link = None
    preferred_username = None
    about_me = None
    location = None
    urls: list[dict[str, str]] = []
    accounts: list[GravatarAccount] = []

    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            # Detect whether a real custom photo exists
            try:
                check_resp = await client.head(check_url)
                has_custom_avatar = check_resp.status_code == 200
            except Exception:
                has_custom_avatar = False

            # Try to get full profile JSON for rich identity pivots
            try:
                profile_resp = await client.get(profile_url)
                if profile_resp.status_code == 200:
                    data = profile_resp.json()
                    entries = data.get("entry", [])
                    entry = entries[0] if isinstance(entries, list) and entries else {}
                    if isinstance(entry, dict):
                        preferred_username = entry.get("preferredUsername") or None
                        name_obj = entry.get("name")
                        formatted_name = (
                            name_obj.get("formatted") if isinstance(name_obj, dict) else None
                        )
                        display_name = (
                            entry.get("displayName")
                            or formatted_name
                            or preferred_username
                        )
                        about_me = entry.get("aboutMe") or None
                        location = entry.get("currentLocation") or None
                        profile_link = entry.get("profileUrl") or f"https://www.gravatar.com/{email_hash}"

                        raw_urls = entry.get("urls") or []
                        if isinstance(raw_urls, list):
                            for item in raw_urls:
                                if isinstance(item, dict) and item.get("value"):
                                    urls.append({
                                        "title": str(item.get("title") or ""),
                                        "value": str(item["value"]),
                                    })

                        raw_accounts = entry.get("accounts") or []
                        if isinstance(raw_accounts, list):
                            for acc in raw_accounts:
                                if not isinstance(acc, dict):
                                    continue
                                shortname = str(acc.get("shortname") or acc.get("domain") or "").strip()
                                if not shortname:
                                    continue
                                accounts.append(
                                    GravatarAccount(
                                        shortname=shortname,
                                        domain=acc.get("domain"),
                                        username=acc.get("username") or acc.get("display"),
                                        url=acc.get("url"),
                                        verified=bool(acc.get("verified", True)),
                                    )
                                )
            except Exception:
                pass

        return GravatarResult(
            found=bool(has_custom_avatar or profile_link),
            avatar_url=avatar_url,
            has_custom_avatar=has_custom_avatar,
            display_name=display_name,
            profile_url=profile_link,
            preferred_username=preferred_username,
            about_me=about_me,
            location=location,
            urls=urls,
            accounts=accounts,
        )

    except Exception as exc:
        print(f"[Gravatar] Error for {email}: {exc}")
        return GravatarResult(
            found=False,
            avatar_url=avatar_url,
            has_custom_avatar=False,
        )
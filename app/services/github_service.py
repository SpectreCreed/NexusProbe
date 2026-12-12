"""
GitHub Service — Phase 2+ enrichment.
Searches GitHub for a user by email address, then fetches their full profile.

GitHub Search API: https://api.github.com/search/users?q={email}+in:email
GitHub User API:   https://api.github.com/users/{username}

Rate limits:
  - Unauthenticated: 10 search requests/min, 60 requests/hr
  - Authenticated:   30 search requests/min, 5000 requests/hr
  Set GITHUB_TOKEN in .env to raise limits.
"""
from __future__ import annotations
import httpx

from app.config import settings
from app.models import GitHubProfile, SearchType


_BASE = "https://api.github.com"
_TIMEOUT = 10.0


def _headers() -> dict:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "EmailOSINT/2.0",
    }
    token = settings.github_auth_token
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


async def _fetch_commit_pivots(client: httpx.AsyncClient, username: str) -> tuple[list[str], list[str]]:
    """Extract non-noreply author emails and names from recent public PushEvents."""
    commit_emails: list[str] = []
    commit_names: list[str] = []
    seen_emails: set[str] = set()
    seen_names: set[str] = set()
    try:
        resp = await client.get(
            f"{_BASE}/users/{username}/events/public",
            params={"per_page": 15},
            headers=_headers(),
        )
        if resp.status_code != 200:
            return commit_emails, commit_names
        for event in resp.json():
            if not isinstance(event, dict) or event.get("type") != "PushEvent":
                continue
            commits = (event.get("payload") or {}).get("commits") or []
            for commit in commits:
                author = commit.get("author") or {}
                email = (author.get("email") or "").strip().lower()
                name = (author.get("name") or "").strip()
                if email and not email.endswith("@users.noreply.github.com") and email not in seen_emails:
                    seen_emails.add(email)
                    commit_emails.append(email)
                if name and name.lower() not in seen_names:
                    seen_names.add(name.lower())
                    commit_names.append(name)
    except Exception as exc:
        print(f"[GitHub] Public events fetch error for {username}: {exc}")
    return commit_emails, commit_names


async def fetch_github_profile(
    query: str,
    target_type: SearchType = SearchType.EMAIL,
) -> GitHubProfile:
    """
    Fetch a GitHub profile by email address or username, including top repos,
    twitter_username, and commit author pivots from public PushEvents.
    """
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        username: str | None = None

        if target_type == SearchType.USERNAME:
            username = query.strip().lstrip("@")
        else:
            try:
                search_resp = await client.get(
                    f"{_BASE}/search/users",
                    params={"q": f"{query} in:email", "per_page": 1},
                    headers=_headers(),
                )
                if search_resp.status_code != 200:
                    print(f"[GitHub] Search failed: {search_resp.status_code}")
                    return GitHubProfile(found=False)

                items = search_resp.json().get("items", [])
                if items:
                    username = items[0]["login"]
                else:
                    # Fallback: search public commits authored by this email
                    commit_resp = await client.get(
                        f"{_BASE}/search/commits",
                        params={"q": f"author-email:{query}", "per_page": 5},
                        headers=_headers(),
                    )
                    if commit_resp.status_code == 200:
                        for c_item in commit_resp.json().get("items", []):
                            author = c_item.get("author") or {}
                            if isinstance(author, dict) and author.get("login"):
                                username = author["login"]
                                break
                    if not username:
                        return GitHubProfile(found=False)
            except Exception as exc:
                print(f"[GitHub] Search error: {exc}")
                return GitHubProfile(found=False)

        if not username:
            return GitHubProfile(found=False)

        # Step 2: Fetch full user profile
        try:
            user_resp = await client.get(
                f"{_BASE}/users/{username}",
                headers=_headers(),
            )
            if user_resp.status_code != 200:
                return GitHubProfile(found=False)

            u = user_resp.json()
            resolved_login = u.get("login") or username

            # Step 3: Fetch pinned/top repos + public commit pivots
            repos_resp = await client.get(
                f"{_BASE}/users/{resolved_login}/repos",
                params={"sort": "stars", "per_page": 3, "type": "owner"},
                headers=_headers(),
            )
            top_repos = []
            if repos_resp.status_code == 200:
                for r in repos_resp.json()[:3]:
                    top_repos.append({
                        "name": r.get("name"),
                        "description": r.get("description"),
                        "stars": r.get("stargazers_count", 0),
                        "language": r.get("language"),
                        "url": r.get("html_url"),
                    })

            commit_emails, commit_names = await _fetch_commit_pivots(client, resolved_login)

            return GitHubProfile(
                found=True,
                username=resolved_login,
                name=u.get("name"),
                avatar_url=u.get("avatar_url"),
                html_url=u.get("html_url"),
                bio=u.get("bio"),
                company=u.get("company", "").strip("@") if u.get("company") else None,
                location=u.get("location"),
                blog=u.get("blog") or None,
                twitter_username=u.get("twitter_username") or None,
                followers=u.get("followers", 0),
                following=u.get("following", 0),
                public_repos=u.get("public_repos", 0),
                created_at=u.get("created_at"),
                updated_at=u.get("updated_at"),
                top_repos=top_repos,
                commit_emails=commit_emails,
                commit_names=commit_names,
            )
        except Exception as exc:
            print(f"[GitHub] Profile fetch error: {exc}")
            return GitHubProfile(found=False)

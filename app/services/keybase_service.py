"""
Keybase Service — queries Keybase public lookup API for cryptographically
verified social proofs (GitHub, Twitter/X, Reddit, HackerNews, websites).
"""
from __future__ import annotations

from urllib.parse import quote

import httpx

from app.models import KeybaseProof, KeybaseResult

_LOOKUP_URL = "https://keybase.io/_/api/1.0/user/lookup.json"
_TIMEOUT = 8.0


async def fetch_keybase_profile(
    username: str,
    service: str = "usernames",
) -> KeybaseResult:
    """Look up a Keybase user by Keybase username or linked service handle."""
    cleaned = username.strip().lstrip("@")
    if not cleaned:
        return KeybaseResult(found=False)

    param_key = service if service in {"usernames", "github", "twitter", "reddit", "hackernews"} else "usernames"

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
            resp = await client.get(
                _LOOKUP_URL,
                params={param_key: cleaned},
                headers={"User-Agent": "NexusProbe/1.0"},
            )
            if resp.status_code != 200:
                return KeybaseResult(found=False)

            data = resp.json()
            if (data.get("status") or {}).get("code") != 0:
                return KeybaseResult(found=False)

            them = data.get("them") or []
            if not isinstance(them, list) or not them:
                return KeybaseResult(found=False)

            user = them[0]
            if not isinstance(user, dict):
                return KeybaseResult(found=False)

            basics = user.get("basics") or {}
            kb_username = basics.get("username") or cleaned
            profile = user.get("profile") or {}
            pictures = user.get("pictures") or {}
            avatar_url = ((pictures.get("primary") or {}).get("url")) or None

            proofs: list[KeybaseProof] = []
            raw_proofs = (user.get("proofs_summary") or {}).get("all") or []
            for item in raw_proofs:
                if not isinstance(item, dict):
                    continue
                state = item.get("state")
                if state is not None and state != 1:
                    continue
                proof_type = str(item.get("proof_type") or "").strip()
                nametag = str(item.get("nametag") or "").strip()
                if not proof_type or not nametag:
                    continue
                proofs.append(
                    KeybaseProof(
                        proof_type=proof_type,
                        nametag=nametag,
                        service_url=item.get("service_url") or item.get("human_url"),
                        state=state,
                    )
                )

            return KeybaseResult(
                found=True,
                username=kb_username,
                full_name=profile.get("full_name") or None,
                bio=profile.get("bio") or None,
                location=profile.get("location") or None,
                avatar_url=avatar_url,
                profile_url=f"https://keybase.io/{quote(kb_username)}",
                proofs=proofs,
            )
    except Exception as exc:
        print(f"[Keybase] Error for {cleaned}: {exc}")
        return KeybaseResult(found=False)

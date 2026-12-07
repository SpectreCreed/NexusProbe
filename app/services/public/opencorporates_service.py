"""
OpenCorporates Service — searches corporate officer/director registries
for a person's full name. Degrades gracefully when API token is missing or rate-limited.
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import settings
from app.models import ConfidenceLevel, CorporateRecord

_SEARCH_URL = "https://api.opencorporates.com/v0.4/officers/search"


def _name_tokens_match(candidate: str, query: str) -> bool:
    q_tokens = [t.lower() for t in query.strip().split() if len(t) >= 2]
    c_lower = candidate.lower()
    return len(q_tokens) >= 2 and q_tokens[0] in c_lower and q_tokens[-1] in c_lower


async def fetch_corporate_records(
    full_name: str,
    *,
    company_hint: Optional[str] = None,
) -> tuple[list[CorporateRecord], Optional[str]]:
    """
    Query OpenCorporates officers search.
    Returns (records, optional_notice).
    """
    tokens = [t for t in full_name.strip().split() if len(t) >= 2]
    if len(tokens) < 2:
        return [], None

    params: dict[str, str] = {"q": full_name.strip(), "per_page": "10"}
    if settings.opencorporates_api_token and settings.opencorporates_api_token.strip():
        params["api_token"] = settings.opencorporates_api_token.strip()

    try:
        async with httpx.AsyncClient(
            timeout=settings.public_records_timeout_s,
            follow_redirects=True,
        ) as client:
            resp = await client.get(_SEARCH_URL, params=params)
            if resp.status_code in (401, 403, 429):
                return [], "OpenCorporates skipped: API token required or rate-limited."
            if resp.status_code != 200:
                return [], None

            officers = ((resp.json() or {}).get("results") or {}).get("officers") or []
            records: list[CorporateRecord] = []
            for item in officers:
                off = item.get("officer") if isinstance(item, dict) else None
                if not isinstance(off, dict):
                    continue
                off_name = str(off.get("name") or "").strip()
                comp = off.get("company") or {}
                comp_name = str(comp.get("name") or "").strip()
                if not off_name or not comp_name or not _name_tokens_match(off_name, full_name):
                    continue

                conf = (
                    ConfidenceLevel.MEDIUM
                    if company_hint and company_hint.lower() in comp_name.lower()
                    else ConfidenceLevel.LOW
                )
                records.append(
                    CorporateRecord(
                        officer_name=off_name,
                        company_name=comp_name,
                        position=off.get("position"),
                        jurisdiction_code=comp.get("jurisdiction_code"),
                        company_number=str(comp.get("company_number")) if comp.get("company_number") else None,
                        start_date=off.get("start_date"),
                        end_date=off.get("end_date"),
                        inactive=off.get("inactive"),
                        source_url=off.get("opencorporates_url"),
                        confidence=conf,
                    )
                )
            return records[:10], None
    except Exception as exc:
        print(f"[OpenCorporates] Error for '{full_name}': {exc}")
        return [], None

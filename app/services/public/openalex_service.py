"""
OpenAlex Service — queries the free OpenAlex academic graph for author profiles,
institutional affiliations, h-index, ORCID links, and top cited works.
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import settings
from app.models import AcademicProfile, AcademicWork, ConfidenceLevel

_AUTHORS_URL = "https://api.openalex.org/authors"
_WORKS_URL = "https://api.openalex.org/works"


def _short_id(openalex_id: str) -> str:
    return openalex_id.rstrip("/").rsplit("/", 1)[-1]


def _parse_author(
    author: dict,
    *,
    full_name: str,
    company_hint: Optional[str] = None,
    domain_hint: Optional[str] = None,
    orcid_matched: bool = False,
) -> Optional[AcademicProfile]:
    oa_id = str(author.get("id") or "").strip()
    display_name = str(author.get("display_name") or "").strip()
    if not oa_id or not display_name:
        return None

    works_count = int(author.get("works_count") or 0)
    if works_count <= 0 and not orcid_matched:
        return None

    # Require exact first+last token alignment when not matched via ORCID
    if not orcid_matched:
        q_tokens = [t.lower() for t in full_name.strip().split() if len(t) >= 2]
        d_lower = display_name.lower()
        if len(q_tokens) < 2 or not (q_tokens[0] in d_lower and q_tokens[-1] in d_lower):
            return None

    affiliations: list[str] = []
    for inst in author.get("last_known_institutions") or []:
        if isinstance(inst, dict) and inst.get("display_name"):
            affiliations.append(str(inst["display_name"]))
    if not affiliations and isinstance(author.get("last_known_institution"), dict):
        inst_name = author["last_known_institution"].get("display_name")
        if inst_name:
            affiliations.append(str(inst_name))

    aff_haystack = " ".join(affiliations).lower()
    inst_match = bool(
        (company_hint and company_hint.lower() in aff_haystack)
        or (domain_hint and domain_hint.split(".")[0].lower() in aff_haystack)
    )

    if orcid_matched or inst_match:
        confidence = ConfidenceLevel.HIGH
    elif display_name.lower() == full_name.strip().lower():
        confidence = ConfidenceLevel.MEDIUM
    else:
        confidence = ConfidenceLevel.LOW

    h_index = (author.get("summary_stats") or {}).get("h_index")
    return AcademicProfile(
        openalex_id=oa_id,
        display_name=display_name,
        orcid=author.get("orcid"),
        works_count=works_count,
        cited_by_count=int(author.get("cited_by_count") or 0),
        h_index=int(h_index) if h_index is not None else None,
        affiliations=affiliations[:5],
        profile_url=oa_id,
        confidence=confidence,
    )


async def fetch_academic_profiles(
    full_name: Optional[str],
    *,
    company_hint: Optional[str] = None,
    domain_hint: Optional[str] = None,
    orcid_hint: Optional[str] = None,
) -> list[AcademicProfile]:
    """Search OpenAlex by ORCID (if available) or full name and fetch top works."""
    if not orcid_hint and (not full_name or len(full_name.strip().split()) < 2):
        return []

    base_params: dict[str, str] = {}
    if settings.openalex_mailto and settings.openalex_mailto.strip():
        base_params["mailto"] = settings.openalex_mailto.strip()

    profiles: list[AcademicProfile] = []
    try:
        async with httpx.AsyncClient(
            timeout=settings.public_records_timeout_s,
            follow_redirects=True,
        ) as client:
            if orcid_hint:
                clean_orcid = orcid_hint.rstrip("/").rsplit("/", 1)[-1]
                resp = await client.get(
                    f"{_AUTHORS_URL}/https://orcid.org/{clean_orcid}",
                    params=base_params,
                )
                if resp.status_code == 200:
                    parsed = _parse_author(
                        resp.json(),
                        full_name=full_name or "",
                        company_hint=company_hint,
                        domain_hint=domain_hint,
                        orcid_matched=True,
                    )
                    if parsed:
                        profiles.append(parsed)

            if not profiles and full_name:
                resp = await client.get(
                    _AUTHORS_URL,
                    params={**base_params, "search": full_name.strip(), "per_page": "5"},
                )
                if resp.status_code == 200:
                    for raw in (resp.json() or {}).get("results") or []:
                        if not isinstance(raw, dict):
                            continue
                        parsed = _parse_author(
                            raw,
                            full_name=full_name,
                            company_hint=company_hint,
                            domain_hint=domain_hint,
                        )
                        if parsed:
                            profiles.append(parsed)

            # Sort highest confidence & citation count first, cap at 2 profiles for works fetch
            rank = {ConfidenceLevel.HIGH: 3, ConfidenceLevel.MEDIUM: 2, ConfidenceLevel.LOW: 1}
            profiles.sort(key=lambda p: (rank[p.confidence], p.cited_by_count), reverse=True)
            profiles = profiles[:2]

            for prof in profiles:
                short = _short_id(prof.openalex_id)
                w_resp = await client.get(
                    _WORKS_URL,
                    params={
                        **base_params,
                        "filter": f"author.id:{short}",
                        "sort": "cited_by_count:desc",
                        "per_page": "5",
                    },
                )
                if w_resp.status_code == 200:
                    for w in (w_resp.json() or {}).get("results") or []:
                        if not isinstance(w, dict) or not w.get("title"):
                            continue
                        prof.top_works.append(
                            AcademicWork(
                                title=str(w["title"]),
                                publication_year=w.get("publication_year"),
                                cited_by_count=int(w.get("cited_by_count") or 0),
                                doi=w.get("doi"),
                                url=w.get("doi") or w.get("id"),
                            )
                        )
    except Exception as exc:
        print(f"[OpenAlex] Error: {exc}")

    return profiles

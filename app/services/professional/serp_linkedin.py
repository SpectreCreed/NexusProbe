"""
Zero-key SERP-derived LinkedIn parser.
Extracts structured ProfessionalProfile data from LinkedIn /in/ results
returned by dork_service.py (SerpAPI / Brave / Serper / Mojeek).
"""
from __future__ import annotations

import re
from typing import Optional

from app.models import ConfidenceLevel, ExperienceEntry, ProfessionalProfile
from app.services.professional.base import EnrichmentContext

_LINKEDIN_IN_RE = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/([a-zA-Z0-9\-_%]+)",
    re.IGNORECASE,
)
_AT_ROLE_RE = re.compile(r"^(?P<role>.+?)\s+(?:at|@)\s+(?P<company>.+)$", re.IGNORECASE)
_COMMA_ROLE_RE = re.compile(r"^(?P<role>[^,]+?),\s*(?P<company>.+)$")
_LOC_SNIPPET_RE = re.compile(
    r"(?:^|[·|]\s*)(?:Location:\s*)?([A-Z][A-Za-z\s.\-]+,\s*[A-Z][A-Za-z\s.\-]+(?:,\s*[A-Z][A-Za-z\s.\-]+)?)",
)
_EXP_SNIPPET_RE = re.compile(r"Experience:\s*([^·|]+)", re.IGNORECASE)


def _canonical_linkedin_url(raw_url: str) -> Optional[str]:
    m = _LINKEDIN_IN_RE.search(raw_url)
    if not m:
        return None
    slug = m.group(1).strip("/")
    if not slug:
        return None
    return f"https://www.linkedin.com/in/{slug}"


def _parse_title(title: str) -> tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    Parse SERP LinkedIn titles such as:
      'Jane Doe - Staff Engineer at Acme Corp | LinkedIn'
      'Jane Doe – VP Engineering - Acme | LinkedIn'
      'Jane Doe | Senior Researcher, Acme | LinkedIn'
    Returns (full_name, headline, current_role, current_company).
    """
    cleaned = re.sub(r"\s*[|\-–—]\s*LinkedIn\s*$", "", title.strip(), flags=re.IGNORECASE).strip()
    if not cleaned:
        return None, None, None, None

    parts = [p.strip() for p in re.split(r"\s+[–—\-|]\s+", cleaned) if p.strip()]
    full_name = parts[0] if parts else None
    rest = " - ".join(parts[1:]) if len(parts) > 1 else None

    current_role: Optional[str] = None
    current_company: Optional[str] = None
    if rest:
        at_match = _AT_ROLE_RE.match(rest)
        if at_match:
            current_role = at_match.group("role").strip()
            current_company = at_match.group("company").strip()
        elif len(parts) >= 3:
            current_role = parts[1]
            current_company = parts[2]
        else:
            comma_match = _COMMA_ROLE_RE.match(rest)
            if comma_match:
                current_role = comma_match.group("role").strip()
                current_company = comma_match.group("company").strip()
            else:
                current_role = rest

    return full_name, rest, current_role, current_company


class SerpLinkedInProvider:
    name = "serp_linkedin"

    def is_configured(self) -> bool:
        return True

    async def enrich(self, ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
        candidates: list[tuple[int, str, dict]] = []
        target_name = (ctx.full_name or ctx.target or "").strip().lower()
        name_tokens = [t for t in target_name.split() if len(t) >= 2]

        for dork in ctx.dorks:
            url = str(dork.get("url") or "")
            canonical = _canonical_linkedin_url(url)
            if not canonical:
                continue

            title = str(dork.get("title") or "")
            snippet = str(dork.get("snippet") or "")
            haystack = f"{title} {snippet} {canonical}".lower()

            score = 1
            if target_name and target_name in haystack:
                score += 5
            elif name_tokens and all(tok in haystack for tok in name_tokens[:2]):
                score += 3
            if ctx.company_hint and ctx.company_hint.lower() in haystack:
                score += 2
            if ctx.location_hint and ctx.location_hint.lower() in haystack:
                score += 1

            candidates.append((score, canonical, dork))

        if not candidates:
            # Check if a LinkedIn URL was provided in ctx.linkedin_urls without dork metadata
            for url in ctx.linkedin_urls:
                canonical = _canonical_linkedin_url(url)
                if canonical:
                    return ProfessionalProfile(
                        full_name=ctx.full_name,
                        linkedin_url=canonical,
                        provider=self.name,
                        confidence=ConfidenceLevel.LOW,
                    )
            return None

        candidates.sort(key=lambda item: item[0], reverse=True)
        top_score, canonical_url, best = candidates[0]
        title = str(best.get("title") or "")
        snippet = str(best.get("snippet") or "")

        parsed_name, headline, current_role, current_company = _parse_title(title)
        full_name = parsed_name or ctx.full_name

        location: Optional[str] = None
        loc_match = _LOC_SNIPPET_RE.search(snippet)
        if loc_match:
            location = loc_match.group(1).strip()

        work_history: list[ExperienceEntry] = []
        if current_company:
            work_history.append(
                ExperienceEntry(
                    company=current_company,
                    role=current_role,
                    date_range="Current / Listed",
                )
            )
        exp_match = _EXP_SNIPPET_RE.search(snippet)
        if exp_match:
            exp_company = exp_match.group(1).strip()
            if exp_company and exp_company.lower() != (current_company or "").lower():
                work_history.append(ExperienceEntry(company=exp_company))

        confidence = ConfidenceLevel.MEDIUM if top_score >= 4 else ConfidenceLevel.LOW
        return ProfessionalProfile(
            full_name=full_name,
            headline=headline,
            summary=snippet or None,
            current_company=current_company,
            current_role=current_role,
            location=location or ctx.location_hint,
            linkedin_url=canonical_url,
            work_history=work_history,
            provider=self.name,
            confidence=confidence,
        )

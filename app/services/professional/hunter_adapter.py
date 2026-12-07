"""
Hunter.io enrichment adapter (optional, activated when HUNTER_API_KEY is configured).
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import settings
from app.models import ConfidenceLevel, DomainContact, ExperienceEntry, ProfessionalProfile
from app.services.cache import cached_call
from app.services.professional.base import EnrichmentContext

_COMBINED_URL = "https://api.hunter.io/v2/combined/find"
_FINDER_URL = "https://api.hunter.io/v2/email-finder"
_DOMAIN_SEARCH_URL = "https://api.hunter.io/v2/domain-search"
_TIMEOUT = 10.0


async def search_hunter_domain(domain: str) -> dict:
    """
    Query Hunter.io Domain Search for organization metadata, email pattern,
    and public contacts. Returns {} cleanly when HUNTER_API_KEY is unset.
    """
    api_key = (settings.hunter_api_key or "").strip()
    cleaned_domain = domain.strip().lower()
    if not api_key or not cleaned_domain:
        return {}

    async def _fetch() -> dict:
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT,
                proxy=settings.http_proxy or None,
                follow_redirects=True,
            ) as client:
                resp = await client.get(
                    _DOMAIN_SEARCH_URL,
                    params={"domain": cleaned_domain, "api_key": api_key, "limit": 20},
                )
                if resp.status_code != 200:
                    return {}
                data = (resp.json() or {}).get("data") or {}
                contacts: list[dict] = []
                for item in data.get("emails") or []:
                    if not isinstance(item, dict) or not item.get("value"):
                        continue
                    contacts.append(
                        DomainContact(
                            email=str(item["value"]).lower(),
                            first_name=item.get("first_name"),
                            last_name=item.get("last_name"),
                            position=item.get("position"),
                            department=item.get("department"),
                            confidence=item.get("confidence"),
                            linkedin=item.get("linkedin"),
                        ).model_dump(mode="json")
                    )
                return {
                    "organization": data.get("organization"),
                    "email_pattern": data.get("pattern"),
                    "contacts": contacts,
                }
        except Exception as exc:
            print(f"[Hunter] domain-search failed for {cleaned_domain}: {exc}")
            return {}

    return await cached_call(
        "hunter_domain",
        cleaned_domain,
        _fetch,
        ttl=86400,
        should_cache=lambda d: bool(d and (d.get("contacts") or d.get("organization"))),
    )


def _linkedin_slug(urls: list[str]) -> Optional[str]:
    for url in urls:
        if "linkedin.com/in/" in url.lower():
            slug = url.rstrip("/").split("/in/")[-1].split("?")[0].strip()
            if slug:
                return slug
    return None


class HunterProvider:
    name = "hunter"

    def is_configured(self) -> bool:
        return bool(settings.hunter_api_key and settings.hunter_api_key.strip())

    async def enrich(self, ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
        api_key = (settings.hunter_api_key or "").strip()
        if not api_key:
            return None

        slug = _linkedin_slug(ctx.linkedin_urls)
        if not ctx.email and not slug and not (ctx.full_name and ctx.domain):
            return None

        headers = {"X-API-KEY": api_key}
        async with httpx.AsyncClient(
            timeout=_TIMEOUT,
            proxy=settings.http_proxy or None,
            follow_redirects=True,
        ) as client:
            if ctx.email or slug:
                params = {"email": ctx.email} if ctx.email else {"linkedin_handle": slug}
                try:
                    resp = await client.get(_COMBINED_URL, params=params, headers=headers)
                    if resp.status_code == 200:
                        data = (resp.json() or {}).get("data") or {}
                        person = data.get("person") or {}
                        company = data.get("company") or {}
                        if person:
                            name_obj = person.get("name") or {}
                            emp = person.get("employment") or {}
                            full_name = name_obj.get("fullName") or ctx.full_name
                            comp_name = emp.get("name") or company.get("name")
                            comp_domain = emp.get("domain") or company.get("domain")
                            role = emp.get("title")
                            li_handle = (person.get("linkedin") or {}).get("handle")
                            tw_handle = (person.get("twitter") or {}).get("handle")
                            gh_handle = (person.get("github") or {}).get("handle")
                            social_urls: list[str] = []
                            if li_handle:
                                social_urls.append(f"https://www.linkedin.com/in/{li_handle}")
                            if tw_handle:
                                social_urls.append(f"https://x.com/{tw_handle}")
                            if gh_handle:
                                social_urls.append(f"https://github.com/{gh_handle}")

                            work_history = (
                                [ExperienceEntry(company=comp_name, role=role)]
                                if comp_name
                                else []
                            )
                            return ProfessionalProfile(
                                full_name=full_name,
                                headline=f"{role} at {comp_name}" if role and comp_name else role,
                                current_company=comp_name,
                                current_company_domain=comp_domain,
                                current_role=role,
                                location=person.get("location") or ctx.location_hint,
                                linkedin_url=f"https://www.linkedin.com/in/{li_handle}" if li_handle else None,
                                work_history=work_history,
                                social_urls=social_urls,
                                provider=self.name,
                                confidence=ConfidenceLevel.HIGH if ctx.email else ConfidenceLevel.MEDIUM,
                            )
                except Exception as exc:
                    print(f"[Hunter] combined/find failed: {exc}")

            if ctx.full_name and ctx.domain:
                try:
                    resp = await client.get(
                        _FINDER_URL,
                        params={"domain": ctx.domain, "full_name": ctx.full_name},
                        headers=headers,
                    )
                    if resp.status_code == 200:
                        data = (resp.json() or {}).get("data") or {}
                        li_url = data.get("linkedin_url")
                        pos = data.get("position")
                        comp = data.get("company") or ctx.company_hint
                        if li_url or pos or comp:
                            return ProfessionalProfile(
                                full_name=ctx.full_name,
                                headline=f"{pos} at {comp}" if pos and comp else pos,
                                current_company=comp,
                                current_company_domain=ctx.domain,
                                current_role=pos,
                                linkedin_url=li_url,
                                work_history=[ExperienceEntry(company=comp, role=pos)] if comp else [],
                                provider=self.name,
                                confidence=ConfidenceLevel.MEDIUM,
                            )
                except Exception as exc:
                    print(f"[Hunter] email-finder failed: {exc}")

        return None

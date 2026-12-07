"""
Apollo.io enrichment adapter (optional, activated when APOLLO_API_KEY is configured).
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import settings
from app.models import ConfidenceLevel, ExperienceEntry, ProfessionalProfile
from app.services.professional.base import EnrichmentContext

_APOLLO_URL = "https://api.apollo.io/api/v1/people/match"
_TIMEOUT = 10.0


class ApolloProvider:
    name = "apollo"

    def is_configured(self) -> bool:
        return bool(settings.apollo_api_key and settings.apollo_api_key.strip())

    async def enrich(self, ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
        api_key = (settings.apollo_api_key or "").strip()
        if not api_key:
            return None

        payload: dict[str, object] = {
            "reveal_personal_emails": settings.apollo_reveal_personal_emails,
            "reveal_phone_number": False,
        }
        if ctx.email:
            payload["email"] = ctx.email
        elif ctx.linkedin_urls:
            payload["linkedin_url"] = ctx.linkedin_urls[0]
        elif ctx.full_name and " " in ctx.full_name.strip():
            parts = ctx.full_name.strip().split()
            payload["first_name"] = parts[0]
            payload["last_name"] = " ".join(parts[1:])
            if ctx.domain:
                payload["domain"] = ctx.domain
            elif ctx.company_hint:
                payload["organization_name"] = ctx.company_hint
        else:
            return None

        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT,
                proxy=settings.http_proxy or None,
                follow_redirects=True,
            ) as client:
                resp = await client.post(
                    _APOLLO_URL,
                    json=payload,
                    headers={
                        "x-api-key": api_key,
                        "Content-Type": "application/json",
                    },
                )
                if resp.status_code != 200:
                    return None

                person = (resp.json() or {}).get("person") or {}
                if not isinstance(person, dict) or not (person.get("name") or person.get("linkedin_url")):
                    return None

                org = person.get("organization") or {}
                comp_name = org.get("name")
                comp_domain = org.get("primary_domain")
                loc_parts = [person.get("city"), person.get("state"), person.get("country")]
                location = ", ".join(str(p) for p in loc_parts if p) or None

                social_urls: list[str] = []
                for key in ("linkedin_url", "twitter_url", "github_url"):
                    if person.get(key):
                        social_urls.append(str(person[key]))

                work_history: list[ExperienceEntry] = []
                for emp in person.get("employment_history") or []:
                    if not isinstance(emp, dict):
                        continue
                    c_name = emp.get("organization_name")
                    if not c_name:
                        continue
                    start = emp.get("start_date") or ""
                    end = emp.get("end_date") or ("Present" if emp.get("current") else "")
                    date_range = f"{start} – {end}".strip(" –") if (start or end) else None
                    work_history.append(
                        ExperienceEntry(
                            company=c_name,
                            role=emp.get("title"),
                            date_range=date_range,
                            description=emp.get("description"),
                        )
                    )

                confidence = (
                    ConfidenceLevel.HIGH
                    if (ctx.email or ctx.linkedin_urls)
                    else ConfidenceLevel.MEDIUM
                )
                return ProfessionalProfile(
                    full_name=person.get("name"),
                    headline=person.get("headline") or person.get("title"),
                    current_company=comp_name,
                    current_company_domain=comp_domain,
                    current_role=person.get("title"),
                    location=location,
                    linkedin_url=person.get("linkedin_url"),
                    work_history=work_history,
                    social_urls=social_urls,
                    provider=self.name,
                    confidence=confidence,
                )
        except Exception as exc:
            print(f"[Apollo] Error: {exc}")
            return None

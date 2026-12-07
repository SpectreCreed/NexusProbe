"""
People Data Labs (PDL) enrichment adapter (optional, activated when PDL_API_KEY is configured).
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import settings
from app.models import ConfidenceLevel, EducationEntry, ExperienceEntry, ProfessionalProfile
from app.services.professional.base import EnrichmentContext

_PDL_URL = "https://api.peopledatalabs.com/v5/person/enrich"
_TIMEOUT = 10.0


class PdlProvider:
    name = "pdl"

    def is_configured(self) -> bool:
        return bool(settings.pdl_api_key and settings.pdl_api_key.strip())

    async def enrich(self, ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
        api_key = (settings.pdl_api_key or "").strip()
        if not api_key:
            return None

        params: dict[str, str] = {}
        if ctx.email:
            params["email"] = ctx.email
        elif ctx.linkedin_urls:
            params["profile"] = ctx.linkedin_urls[0]
        elif ctx.full_name:
            params["name"] = ctx.full_name
            if ctx.company_hint:
                params["company"] = ctx.company_hint
            if ctx.location_hint:
                params["location"] = ctx.location_hint
        else:
            return None

        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT,
                proxy=settings.http_proxy or None,
                follow_redirects=True,
            ) as client:
                resp = await client.get(
                    _PDL_URL,
                    params=params,
                    headers={"X-Api-Key": api_key},
                )
                if resp.status_code != 200:
                    return None

                payload = resp.json() or {}
                data = payload.get("data") if "data" in payload and isinstance(payload["data"], dict) else payload
                if not isinstance(data, dict) or not data.get("full_name"):
                    return None

                work_history: list[ExperienceEntry] = []
                for exp in data.get("experience") or []:
                    if not isinstance(exp, dict):
                        continue
                    comp_name = (exp.get("company") or {}).get("name")
                    if not comp_name:
                        continue
                    title_obj = exp.get("title") or {}
                    start = exp.get("start_date") or ""
                    end = exp.get("end_date") or ("Present" if exp.get("is_primary") else "")
                    date_range = f"{start} – {end}".strip(" –") if (start or end) else None
                    work_history.append(
                        ExperienceEntry(
                            company=comp_name,
                            role=title_obj.get("name"),
                            date_range=date_range,
                        )
                    )

                education: list[EducationEntry] = []
                for edu in data.get("education") or []:
                    if not isinstance(edu, dict):
                        continue
                    school_name = (edu.get("school") or {}).get("name")
                    if not school_name:
                        continue
                    degrees = edu.get("degrees") or []
                    majors = edu.get("majors") or []
                    education.append(
                        EducationEntry(
                            school=school_name,
                            degree=degrees[0] if degrees else None,
                            field_of_study=majors[0] if majors else None,
                            start_year=str(edu.get("start_date")) if edu.get("start_date") else None,
                            end_year=str(edu.get("end_date")) if edu.get("end_date") else None,
                        )
                    )

                social_urls = [
                    str(pr["url"])
                    for pr in (data.get("profiles") or [])
                    if isinstance(pr, dict) and pr.get("url")
                ]
                likelihood = payload.get("likelihood") or data.get("likelihood") or 0
                confidence = (
                    ConfidenceLevel.HIGH
                    if (ctx.email or ctx.linkedin_urls or likelihood >= 7)
                    else ConfidenceLevel.MEDIUM
                )

                role = data.get("job_title")
                comp = data.get("job_company_name")
                return ProfessionalProfile(
                    full_name=data.get("full_name"),
                    headline=f"{role} at {comp}" if role and comp else role,
                    current_company=comp,
                    current_company_domain=data.get("job_company_website"),
                    current_role=role,
                    location=data.get("location_name"),
                    linkedin_url=data.get("linkedin_url"),
                    work_history=work_history,
                    education=education,
                    skills=[str(s) for s in (data.get("skills") or [])[:15] if s],
                    social_urls=social_urls,
                    provider=self.name,
                    confidence=confidence,
                )
        except Exception as exc:
            print(f"[PDL] Error: {exc}")
            return None

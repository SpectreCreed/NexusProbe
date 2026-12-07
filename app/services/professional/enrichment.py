"""
Waterfall orchestrator for Professional / LinkedIn enrichment.
Runs configured providers in ENRICHMENT_WATERFALL order, feeds SERP-discovered
LinkedIn URLs into B2B adapters, merges non-empty fields, and syncs Experience.
"""
from __future__ import annotations

from typing import Optional

from app.config import settings
from app.models import ConfidenceLevel, Experience, ExperienceEntry, OsintResults, ProfessionalProfile
from app.services.cache import cached_call
from app.services.professional.apollo_adapter import ApolloProvider
from app.services.professional.base import EnrichmentContext, EnrichmentProvider
from app.services.professional.hunter_adapter import HunterProvider
from app.services.professional.pdl_adapter import PdlProvider
from app.services.professional.serp_linkedin import SerpLinkedInProvider

PROVIDER_REGISTRY: dict[str, type] = {
    "serp_linkedin": SerpLinkedInProvider,
    "hunter": HunterProvider,
    "pdl": PdlProvider,
    "apollo": ApolloProvider,
}

_CONF_RANK = {
    ConfidenceLevel.HIGH: 3,
    ConfidenceLevel.MEDIUM: 2,
    ConfidenceLevel.LOW: 1,
}


def merge_profiles(
    primary: ProfessionalProfile,
    secondary: ProfessionalProfile,
) -> ProfessionalProfile:
    """Merge two ProfessionalProfile objects, preferring non-empty fields from primary."""
    seen_work: set[tuple[str, str]] = set()
    merged_work: list[ExperienceEntry] = []
    for entry in [*primary.work_history, *secondary.work_history]:
        k = (entry.company.strip().lower(), (entry.role or "").strip().lower())
        if k not in seen_work:
            seen_work.add(k)
            merged_work.append(entry)

    seen_edu: set[str] = set()
    merged_edu = []
    for edu in [*primary.education, *secondary.education]:
        k = edu.school.strip().lower()
        if k not in seen_edu:
            seen_edu.add(k)
            merged_edu.append(edu)

    merged_skills = list(dict.fromkeys([*primary.skills, *secondary.skills]))[:15]
    merged_socials = list(dict.fromkeys([*primary.social_urls, *secondary.social_urls]))

    best_conf = (
        primary.confidence
        if _CONF_RANK[primary.confidence] >= _CONF_RANK[secondary.confidence]
        else secondary.confidence
    )
    provider_label = (
        primary.provider
        if primary.provider == secondary.provider
        else f"{primary.provider}+{secondary.provider}"
    )

    return ProfessionalProfile(
        full_name=primary.full_name or secondary.full_name,
        headline=primary.headline or secondary.headline,
        summary=primary.summary or secondary.summary,
        current_company=primary.current_company or secondary.current_company,
        current_company_domain=primary.current_company_domain or secondary.current_company_domain,
        current_role=primary.current_role or secondary.current_role,
        location=primary.location or secondary.location,
        linkedin_url=primary.linkedin_url or secondary.linkedin_url,
        work_history=merged_work,
        education=merged_edu,
        skills=merged_skills,
        social_urls=merged_socials,
        provider=provider_label,
        confidence=best_conf,
    )


async def run_professional_enrichment(ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
    """Execute configured enrichment providers in waterfall order (with TTL cache)."""
    cache_target = f"{ctx.target_type.value}:{ctx.email or ctx.full_name or ctx.target}:{','.join(settings.enrichment_provider_order)}"

    async def _execute() -> Optional[ProfessionalProfile]:
        resolved: Optional[ProfessionalProfile] = None

        for name in settings.enrichment_provider_order:
            cls = PROVIDER_REGISTRY.get(name)
            if cls is None:
                continue
            provider: EnrichmentProvider = cls()
            if not provider.is_configured():
                continue

            try:
                candidate = await provider.enrich(ctx)
            except Exception as exc:
                print(f"[Professional/{name}] Error: {exc}")
                candidate = None

            if candidate is None:
                continue

            if candidate.linkedin_url and candidate.linkedin_url not in ctx.linkedin_urls:
                ctx.linkedin_urls.append(candidate.linkedin_url)

            if resolved is None:
                resolved = candidate
            else:
                if resolved.provider == "serp_linkedin" and candidate.provider != "serp_linkedin":
                    resolved = merge_profiles(candidate, resolved)
                else:
                    resolved = merge_profiles(resolved, candidate)

            if (
                name != "serp_linkedin"
                and candidate.confidence == ConfidenceLevel.HIGH
                and (candidate.current_company or candidate.work_history)
            ):
                break

        return resolved

    return await cached_call(
        "professional",
        cache_target,
        _execute,
        serialize=lambda p: p.model_dump(mode="json") if p else None,
        deserialize=lambda raw: ProfessionalProfile.model_validate(raw) if raw else None,
        should_cache=lambda p: p is not None,
    )


def sync_experience_from_professional(results: OsintResults, profile: ProfessionalProfile) -> None:
    """Merge ProfessionalProfile.work_history into OsintResults.experience without duplicates."""
    existing = list(results.experience.entries) if results.experience else []
    seen = {(e.company.strip().lower(), (e.role or "").strip().lower()) for e in existing}

    for entry in profile.work_history:
        key = (entry.company.strip().lower(), (entry.role or "").strip().lower())
        if key not in seen:
            seen.add(key)
            existing.append(entry)

    if not existing and profile.current_company:
        existing.append(
            ExperienceEntry(
                company=profile.current_company,
                role=profile.current_role,
                date_range="Present",
            )
        )

    results.experience = Experience(found=bool(existing), entries=existing)

"""
Public Records & Archives aggregator — concurrently dispatches Wayback,
OpenAlex, OpenCorporates, and SEC EDGAR lookups.
"""
from __future__ import annotations

import asyncio
from typing import Optional

from app.models import PublicRecordsResult
from app.services.cache import cached_call
from app.services.public.openalex_service import fetch_academic_profiles
from app.services.public.opencorporates_service import fetch_corporate_records
from app.services.public.sec_edgar_service import fetch_sec_filings
from app.services.public.wayback_service import fetch_wayback_archives


async def run_public_records(
    *,
    full_name: Optional[str],
    domains_and_urls: list[str],
    company_hint: Optional[str] = None,
    domain_hint: Optional[str] = None,
    orcid_hint: Optional[str] = None,
) -> PublicRecordsResult:
    """Run all eligible public records & archive checks concurrently (with TTL cache)."""
    cache_target = f"{full_name or ''}|{','.join(sorted(domains_and_urls))}|{orcid_hint or ''}"

    async def _execute() -> PublicRecordsResult:
        has_full_name = bool(full_name and len(full_name.strip().split()) >= 2)

        wayback_coro = fetch_wayback_archives(domains_and_urls) if domains_and_urls else asyncio.sleep(0, result=[])
        openalex_coro = (
            fetch_academic_profiles(
                full_name,
                company_hint=company_hint,
                domain_hint=domain_hint,
                orcid_hint=orcid_hint,
            )
            if (has_full_name or orcid_hint)
            else asyncio.sleep(0, result=[])
        )
        corp_coro = (
            fetch_corporate_records(full_name or "", company_hint=company_hint)
            if has_full_name
            else asyncio.sleep(0, result=([], None))
        )
        sec_coro = fetch_sec_filings(full_name or "") if has_full_name else asyncio.sleep(0, result=[])

        wb_res, oa_res, corp_res, sec_res = await asyncio.gather(
            wayback_coro,
            openalex_coro,
            corp_coro,
            sec_coro,
            return_exceptions=True,
        )

        notices: list[str] = []
        wayback = wb_res if isinstance(wb_res, list) else []
        academic = oa_res if isinstance(oa_res, list) else []
        sec_filings = sec_res if isinstance(sec_res, list) else []

        corporate_records = []
        if isinstance(corp_res, tuple):
            corporate_records, corp_notice = corp_res
            if corp_notice:
                notices.append(corp_notice)

        return PublicRecordsResult(
            wayback=wayback,
            corporate_records=corporate_records,
            sec_filings=sec_filings,
            academic_profiles=academic,
            notices=notices,
        )

    return await cached_call(
        "public",
        cache_target,
        _execute,
        serialize=lambda r: r.model_dump(mode="json"),
        deserialize=lambda raw: PublicRecordsResult.model_validate(raw),
        should_cache=lambda r: bool(r.wayback or r.academic_profiles or r.corporate_records or r.sec_filings),
    )


__all__ = [
    "fetch_academic_profiles",
    "fetch_corporate_records",
    "fetch_sec_filings",
    "fetch_wayback_archives",
    "run_public_records",
]

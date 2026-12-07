"""
Scan Diffing Service (Phase 5).
Compares two OsintResults snapshots of the same target to highlight newly
discovered profiles, breaches, pivots, accounts, public records, and risk delta.
"""
from __future__ import annotations

from typing import Any

from app.models import OsintResults, ScanDiffResult


def compute_scan_diff(
    older: OsintResults,
    newer: OsintResults,
    older_id: str,
    newer_id: str,
) -> ScanDiffResult:
    score_before = older.risk.score if older.risk else 0
    score_after = newer.risk.score if newer.risk else 0

    def _profile_key(p) -> str:
        return (p.url or f"{p.platform}:{p.username}").strip().rstrip("/").lower()

    old_prof = {_profile_key(p): p.model_dump(mode="json") for p in (older.social_profiles or [])}
    new_prof = {_profile_key(p): p.model_dump(mode="json") for p in (newer.social_profiles or [])}
    added_profiles = [v for k, v in new_prof.items() if k not in old_prof]
    removed_profiles = [v for k, v in old_prof.items() if k not in new_prof]

    old_breaches = {(b.name or "").strip().lower(): b.model_dump(mode="json") for b in (older.breaches or [])}
    new_breaches = {(b.name or "").strip().lower(): b.model_dump(mode="json") for b in (newer.breaches or [])}
    added_breaches = [v for k, v in new_breaches.items() if k not in old_breaches]
    removed_breaches = [v for k, v in old_breaches.items() if k not in new_breaches]

    old_pivots = {(p.pivot_type, p.value.strip().lower()) for p in (older.pivots or [])}
    added_pivots = [
        p.model_dump(mode="json")
        for p in (newer.pivots or [])
        if (p.pivot_type, p.value.strip().lower()) not in old_pivots
    ]

    old_accounts = {
        (a.service or "").strip().lower()
        for a in (older.accounts or [])
        if a.exists
    }
    added_accounts = [
        a.model_dump(mode="json")
        for a in (newer.accounts or [])
        if a.exists and (a.service or "").strip().lower() not in old_accounts
    ]

    def _public_keys(pr) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        if not pr:
            return out
        for wb in pr.wayback or []:
            out[f"wayback:{wb.target_url.lower()}"] = {"type": "wayback", "label": wb.target_url, "count": wb.snapshot_count}
        for ap in pr.academic_profiles or []:
            out[f"academic:{ap.openalex_id.lower()}"] = {"type": "academic", "label": ap.display_name, "url": ap.profile_url}
        for cr in pr.corporate_records or []:
            out[f"corp:{cr.company_name.lower()}:{cr.officer_name.lower()}"] = {"type": "corporate", "label": cr.company_name, "position": cr.position}
        for sf in pr.sec_filings or []:
            out[f"sec:{sf.accession_number or sf.entity_name}:{sf.form_type}"] = {"type": "sec", "label": f"{sf.form_type} - {sf.entity_name}", "url": sf.filing_url}
        return out

    old_pub = _public_keys(older.public_records)
    new_pub = _public_keys(newer.public_records)
    added_public_records = [v for k, v in new_pub.items() if k not in old_pub]

    return ScanDiffResult(
        base_search_id=older_id,
        compare_search_id=newer_id,
        target=newer.target or newer.email or older.target or older.email,
        risk_score_before=score_before,
        risk_score_after=score_after,
        risk_delta=score_after - score_before,
        added_profiles=added_profiles,
        removed_profiles=removed_profiles,
        added_breaches=added_breaches,
        removed_breaches=removed_breaches,
        added_pivots=added_pivots,
        added_accounts=added_accounts,
        added_public_records=added_public_records,
    )

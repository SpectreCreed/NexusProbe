"""
Chronological Timeline Extractor & Normalizer (Phase B).
Parses partial, ambiguous, and ISO-8601 dates across WHOIS, XposedOrNot,
GitHub, Wayback Machine, OpenAlex, OpenCorporates, and SEC EDGAR payloads.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Literal, Optional, Tuple

from app.models import TimelineCategory, TimelineEvent, TimelineSeverity

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2})(?::(\d{2}))?)?")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_YEAR_RE = re.compile(r"^(\d{4})$")
_WAYBACK_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?$")
_TEXT_MONTH_RE = re.compile(
    r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s\-]+(\d{4})$",
    re.IGNORECASE,
)

_MONTH_MAP = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "oct": "10", "nov": "11", "dec": "12",
}


def normalize_date(
    raw: Any,
) -> Optional[Tuple[str, str, Literal["year", "month", "day", "exact"]]]:
    """Normalize diverse date strings into (iso_utc, display, precision)."""
    if raw is None:
        return None
    if isinstance(raw, list):
        for item in raw:
            parsed = normalize_date(item)
            if parsed:
                return parsed
        return None
    if isinstance(raw, (int, float)) and 1900 <= int(raw) <= 2100:
        y = str(int(raw))
        return f"{y}-01-01T00:00:00Z", y, "year"

    s = str(raw).strip()
    if not s or s.lower() in ("none", "null", "n/a", "unknown"):
        return None

    m = _ISO_DATE_RE.match(s)
    if m:
        y, mo, d, hh, mm, ss = m.groups()
        if hh is not None:
            return (
                f"{y}-{mo}-{d}T{hh}:{mm}:{ss or '00'}Z",
                f"{y}-{mo}-{d}",
                "exact",
            )
        return f"{y}-{mo}-{d}T00:00:00Z", f"{y}-{mo}-{d}", "day"

    m = _WAYBACK_RE.match(s)
    if m and len(s) >= 8:
        y, mo, d, hh, mm, ss = m.groups()
        if hh is not None:
            return (
                f"{y}-{mo}-{d}T{hh}:{mm or '00'}:{ss or '00'}Z",
                f"{y}-{mo}-{d}",
                "exact",
            )
        return f"{y}-{mo}-{d}T00:00:00Z", f"{y}-{mo}-{d}", "day"

    m = _MONTH_RE.match(s)
    if m:
        y, mo = m.groups()
        return f"{y}-{mo}-01T00:00:00Z", f"{y}-{mo}", "month"

    m = _TEXT_MONTH_RE.match(s)
    if m:
        mo = _MONTH_MAP[m.group(1)[:3].lower()]
        y = m.group(2)
        return f"{y}-{mo}-01T00:00:00Z", f"{y}-{mo}", "month"

    m = _YEAR_RE.match(s)
    if m and 1900 <= int(m.group(1)) <= 2100:
        y = m.group(1)
        return f"{y}-01-01T00:00:00Z", y, "year"

    for fmt in ("%d-%b-%Y", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            dt = datetime.strptime(s[:25], fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%dT00:00:00Z"), dt.strftime("%Y-%m-%d"), "day"
        except ValueError:
            continue
    return None


def _make_event(
    *,
    search_id: str,
    raw_date: Any,
    title: str,
    description: str,
    category: TimelineCategory,
    severity: TimelineSeverity,
    source_module: str,
    source_url: Optional[str] = None,
    entity_label: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    parsed = normalize_date(raw_date)
    if not parsed:
        return None
    ts, display, precision = parsed
    eid = hashlib.sha1(
        f"{search_id}:{source_module}:{ts}:{title}".encode("utf-8")
    ).hexdigest()[:16]
    return TimelineEvent(
        id=eid,
        timestamp=ts,
        date_display=display,
        date_precision=precision,
        title=title,
        description=description,
        category=category,
        severity=severity,
        source_module=source_module,
        source_url=source_url,
        entity_label=entity_label,
        search_id=search_id,
        metadata=metadata or {},
    ).model_dump(mode="json")


def extract_search_timeline(search_record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract normalized chronological events from a single search record."""
    search_id = str(search_record.get("id") or "")
    results = search_record.get("results") or {}
    events: List[Dict[str, Any]] = []

    def _add(ev: Optional[Dict[str, Any]]) -> None:
        if ev is not None:
            events.append(ev)

    # 1. Domain WHOIS
    domain = results.get("domain") or {}
    if isinstance(domain, dict) and domain.get("domain"):
        dom_name = domain["domain"]
        _add(_make_event(
            search_id=search_id,
            raw_date=domain.get("creation_date"),
            title=f"Domain Registered: {dom_name}",
            description=f"Registrar: {domain.get('registrar') or 'Unknown'}",
            category="domain",
            severity="info",
            source_module="domain_service",
            entity_label=dom_name,
        ))
        _add(_make_event(
            search_id=search_id,
            raw_date=domain.get("expiration_date"),
            title=f"Domain Expiration: {dom_name}",
            description=f"Registrar: {domain.get('registrar') or 'Unknown'}",
            category="domain",
            severity="low",
            source_module="domain_service",
            entity_label=dom_name,
        ))

    # 2. Data Breaches
    for b in results.get("breaches") or []:
        if not isinstance(b, dict):
            continue
        classes = b.get("data_classes") or []
        has_pw = any("pass" in str(c).lower() for c in classes)
        _add(_make_event(
            search_id=search_id,
            raw_date=b.get("breach_date") or b.get("xposed_date") or b.get("year"),
            title=f"Data Breach: {b.get('name') or 'Unknown'}",
            description=f"Exposed: {', '.join(classes[:6])}" if classes else "Breach record detected",
            category="breach",
            severity="critical" if has_pw else "high",
            source_module="xposedornot",
            entity_label=b.get("domain") or b.get("name"),
            metadata={"data_classes": classes},
        ))

    # 3. GitHub
    gh = results.get("github") or {}
    if isinstance(gh, dict) and gh.get("found"):
        uname = gh.get("username") or "GitHub User"
        _add(_make_event(
            search_id=search_id,
            raw_date=gh.get("created_at"),
            title=f"GitHub Account Created: @{uname}",
            description=gh.get("bio") or f"{gh.get('public_repos', 0)} public repositories",
            category="code",
            severity="info",
            source_module="github",
            source_url=gh.get("profile_url"),
            entity_label=uname,
        ))
        for repo in (gh.get("top_repos") or [])[:8]:
            if isinstance(repo, dict):
                _add(_make_event(
                    search_id=search_id,
                    raw_date=repo.get("created_at") or repo.get("pushed_at"),
                    title=f"GitHub Repo: {repo.get('name') or 'repo'}",
                    description=repo.get("description") or f"Language: {repo.get('language') or 'N/A'}",
                    category="code",
                    severity="info",
                    source_module="github",
                    source_url=repo.get("url"),
                    entity_label=uname,
                ))

    # 4. Public Records (Wayback, OpenAlex, OpenCorporates, SEC EDGAR)
    pr = results.get("public_records") or {}
    if isinstance(pr, dict):
        for wb in pr.get("wayback") or []:
            if not isinstance(wb, dict):
                continue
            target_url = wb.get("target_url") or "Archived URL"
            _add(_make_event(
                search_id=search_id,
                raw_date=wb.get("first_snapshot") or wb.get("first_ts"),
                title=f"First Wayback Snapshot: {target_url}",
                description=f"Total snapshots: {wb.get('snapshot_count', 0)}",
                category="archive",
                severity="info",
                source_module="wayback",
                source_url=wb.get("archive_url"),
                entity_label=target_url,
            ))
            _add(_make_event(
                search_id=search_id,
                raw_date=wb.get("last_snapshot") or wb.get("last_ts"),
                title=f"Latest Wayback Snapshot: {target_url}",
                description=f"Total snapshots: {wb.get('snapshot_count', 0)}",
                category="archive",
                severity="info",
                source_module="wayback",
                source_url=wb.get("archive_url"),
                entity_label=target_url,
            ))

        for ap in pr.get("academic_profiles") or []:
            if not isinstance(ap, dict):
                continue
            for pub in (ap.get("recent_works") or [])[:10]:
                if isinstance(pub, dict):
                    _add(_make_event(
                        search_id=search_id,
                        raw_date=pub.get("publication_date") or pub.get("publication_year"),
                        title=f"Publication: {pub.get('title') or 'Academic Work'}",
                        description=f"Author: {ap.get('display_name') or 'Researcher'}",
                        category="academic",
                        severity="info",
                        source_module="openalex",
                        source_url=pub.get("doi") or ap.get("profile_url"),
                        entity_label=ap.get("display_name"),
                    ))

        for cr in pr.get("corporate_records") or []:
            if not isinstance(cr, dict):
                continue
            comp = cr.get("company_name") or "Company"
            _add(_make_event(
                search_id=search_id,
                raw_date=cr.get("incorporation_date"),
                title=f"Company Incorporated: {comp}",
                description=f"Role: {cr.get('position') or 'Officer'} ({cr.get('jurisdiction') or 'N/A'})",
                category="corporate",
                severity="low",
                source_module="opencorporates",
                source_url=cr.get("company_url"),
                entity_label=comp,
            ))
            _add(_make_event(
                search_id=search_id,
                raw_date=cr.get("start_date"),
                title=f"Officer Appointment: {cr.get('officer_name') or comp}",
                description=f"{cr.get('position') or 'Officer'} at {comp}",
                category="corporate",
                severity="info",
                source_module="opencorporates",
                source_url=cr.get("company_url"),
                entity_label=comp,
            ))

        for sf in pr.get("sec_filings") or []:
            if not isinstance(sf, dict):
                continue
            form = sf.get("form_type") or "Filing"
            sev: TimelineSeverity = "medium" if form in ("8-K", "DEF 14A", "S-1", "10-K") else "info"
            _add(_make_event(
                search_id=search_id,
                raw_date=sf.get("filing_date"),
                title=f"SEC {form}: {sf.get('entity_name') or 'Issuer'}",
                description=sf.get("description") or f"Accession: {sf.get('accession_number') or 'N/A'}",
                category="filing",
                severity=sev,
                source_module="sec_edgar",
                source_url=sf.get("filing_url"),
                entity_label=sf.get("entity_name"),
            ))

    # Deduplicate by id & sort newest first
    seen: Dict[str, Dict[str, Any]] = {}
    for ev in events:
        seen[ev["id"]] = ev
    deduped = list(seen.values())
    deduped.sort(key=lambda e: e["timestamp"], reverse=True)
    return deduped


def summarize_timeline(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_cat: Dict[str, int] = {}
    by_sev: Dict[str, int] = {}
    for ev in events:
        by_cat[ev["category"]] = by_cat.get(ev["category"], 0) + 1
        by_sev[ev["severity"]] = by_sev.get(ev["severity"], 0) + 1
    return {
        "total": len(events),
        "by_category": by_cat,
        "by_severity": by_sev,
        "earliest": events[-1]["date_display"] if events else None,
        "latest": events[0]["date_display"] if events else None,
    }


def merge_case_timelines(search_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    merged_by_key: Dict[str, Dict[str, Any]] = {}
    for rec in search_records:
        sid = str(rec.get("id") or "")
        for ev in extract_search_timeline(rec):
            dedupe_key = f"{ev['source_module']}:{ev['timestamp']}:{ev['title']}".lower()
            existing = merged_by_key.get(dedupe_key)
            if existing:
                sids = set(existing.get("metadata", {}).get("search_ids", []))
                sids.add(sid)
                existing.setdefault("metadata", {})["search_ids"] = sorted(sids)
            else:
                ev.setdefault("metadata", {})["search_ids"] = [sid]
                merged_by_key[dedupe_key] = ev
    events = list(merged_by_key.values())
    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return {"events": events, "stats": summarize_timeline(events)}

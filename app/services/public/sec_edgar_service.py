"""
SEC EDGAR Full-Text Search Service — queries efts.sec.gov for executive/insider
filings (Forms 3, 4, 5, DEF 14A, SC 13D/G, 10-K, 8-K) matching a full name.
"""
from __future__ import annotations

import httpx

from app.config import settings
from app.models import SecFilingRecord

_EDGAR_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"


async def fetch_sec_filings(full_name: str) -> list[SecFilingRecord]:
    """Query SEC EDGAR full-text search with compliant User-Agent header."""
    tokens = [t for t in full_name.strip().split() if len(t) >= 2]
    if len(tokens) < 2:
        return []

    headers = {
        "User-Agent": settings.sec_edgar_user_agent,
        "Accept": "application/json",
    }
    params = {
        "q": f'"{full_name.strip()}"',
        "forms": "3,4,5,DEF 14A,SC 13D,SC 13G,10-K,8-K",
        "from": "0",
        "size": "10",
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.public_records_timeout_s,
            follow_redirects=True,
        ) as client:
            resp = await client.get(_EDGAR_SEARCH_URL, params=params, headers=headers)
            if resp.status_code != 200:
                return []

            hits = ((resp.json() or {}).get("hits") or {}).get("hits") or []
            records: list[SecFilingRecord] = []
            for hit in hits[:10]:
                if not isinstance(hit, dict):
                    continue
                src = hit.get("_source") or {}
                form = str(src.get("form") or "").strip()
                display_names = src.get("display_names") or []
                entity_name = str(display_names[0]) if display_names else "SEC Filer"
                ciks = src.get("ciks") or []
                cik = str(ciks[0]) if ciks else None
                adsh = str(src.get("adsh") or "").strip() or None

                filing_url = None
                hit_id = str(hit.get("_id") or "")
                if cik and adsh and ":" in hit_id:
                    filename = hit_id.split(":", 1)[1].strip()
                    adsh_nodashes = adsh.replace("-", "")
                    try:
                        filing_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh_nodashes}/{filename}"
                    except ValueError:
                        filing_url = None
                if not filing_url and cik:
                    filing_url = f"https://www.sec.gov/edgar/browse/?CIK={cik}"

                if form:
                    records.append(
                        SecFilingRecord(
                            form_type=form,
                            filed_date=src.get("file_date"),
                            entity_name=entity_name,
                            cik=cik,
                            accession_number=adsh,
                            filing_url=filing_url,
                            matched_name=full_name.strip(),
                        )
                    )
            return records
    except Exception as exc:
        print(f"[SEC EDGAR] Error for '{full_name}': {exc}")
        return []

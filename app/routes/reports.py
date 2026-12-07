"""
Reports routes — search history and export (JSON, PDF).
"""
from __future__ import annotations

import io
import json
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from app import database
from app.utils.auth import extract_user_id, verify_search_access

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/history", response_class=HTMLResponse)
async def history(request: Request):
    """User's past searches."""
    user_id = extract_user_id(request)
    if not user_id:
        return RedirectResponse(url="/auth/login?next=/history", status_code=303)
    user_email = request.cookies.get("user_email") or user_id
    searches = database.get_user_searches(user_id, limit=50)
    return templates.TemplateResponse(
        request,
        "history.html",
        {
            "searches": searches,
            "user_email": user_email,
        },
    )


@router.get("/export/{search_id}/json")
async def export_json(request: Request, search_id: str):
    """Export search results as a JSON file."""
    user_id = extract_user_id(request)
    record = verify_search_access(database.get_search(search_id), user_id)
    if record.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Results not available")

    content = json.dumps(record.get("results", {}), indent=2, default=str)
    raw_name = f"osint_{record['email'].replace('@', '_at_')}_{search_id[:8]}.json"
    filename = raw_name.encode("ascii", errors="ignore").decode("ascii") or f"osint_{search_id[:8]}.json"

    return StreamingResponse(
        io.BytesIO(content.encode()),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/export/{search_id}/pdf")
async def export_pdf(request: Request, search_id: str):
    """Generate and download a PDF report using FPDF2."""
    user_id = extract_user_id(request)
    record = verify_search_access(database.get_search(search_id), user_id)
    if record.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Results not available")

    try:
        pdf_bytes = _generate_pdf(record)
        raw_name = f"osint_{record['email'].replace('@', '_at_')}_{search_id[:8]}.pdf"
        filename = raw_name.encode("ascii", errors="ignore").decode("ascii") or f"osint_{search_id[:8]}.pdf"
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {exc}")


def _pdf_safe(text) -> str:
    """Sanitize text for FPDF core Latin-1 fonts (Helvetica)."""
    if text is None:
        return ""
    s = str(text)
    replacements = {
        "—": "-",
        "–": "-",
        "•": "*",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "…": "...",
        "→": "->",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    return s.encode("latin-1", errors="replace").decode("latin-1")


def _generate_pdf(record: dict) -> bytes:
    """Generate a structured Phase 1-5 OSINT PDF report with FPDF2 (zero deprecation warnings)."""
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    results = record.get("results") or {}
    target = _pdf_safe(results.get("target") or record.get("email") or "unknown")
    target_type = _pdf_safe(str(results.get("target_type") or "email").upper())
    risk = results.get("risk") or {}
    created_at = _pdf_safe(str(record.get("created_at") or ""))

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    def _line(text: str, *, font_style: str = "", size: int = 10, align: str = "L", link: str = "") -> None:
        pdf.set_font("Helvetica", font_style, size)
        pdf.cell(0, 6, _pdf_safe(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align=align, link=link)

    def _kv(key: str, value) -> None:
        if value is None or value == "":
            return
        pdf.set_font("Helvetica", "B", 10)
        pdf.write(6, _pdf_safe(f"{key}: "))
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _pdf_safe(value), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Title & Executive Summary
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(30, 30, 60)
    pdf.cell(0, 11, "NexusProbe OSINT Dossier", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")

    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(90, 95, 115)
    pdf.cell(0, 7, _pdf_safe(f"Target: {target}  [{target_type}]"), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    if created_at:
        pdf.cell(0, 6, _pdf_safe(f"Scan ID: {record.get('id', '')} | Generated: {created_at[:19]}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.ln(4)

    # Risk Assessment
    _pdf_section(pdf, "Executive Risk Summary")
    score = risk.get("score", 0)
    label = _pdf_safe(risk.get("label", "Unknown"))
    _line(f"Risk Score: {score}/100 - {label}", font_style="B", size=14)
    social_profiles = results.get("social_profiles") or []
    verified_count = len([p for p in social_profiles if p.get("bucket") == "verified"])
    likely_count = len([p for p in social_profiles if p.get("bucket") == "likely"])
    breaches = results.get("breaches") or []
    pivots = results.get("pivots") or []
    _line(
        f"Verified Socials: {verified_count} | Likely Socials: {likely_count} | Breaches: {len(breaches)} | Pivots: {len(pivots)}",
        size=10,
    )
    pdf.ln(2)

    # Phone Intelligence
    phone = results.get("phone")
    if isinstance(phone, dict) and (phone.get("e164") or phone.get("raw")):
        _pdf_section(pdf, "Phone Intelligence")
        _kv("E.164", phone.get("e164") or phone.get("raw"))
        _kv("Valid", "Yes" if phone.get("valid") else "No")
        _kv("Region", phone.get("region"))
        _kv("Carrier", phone.get("carrier"))
        _kv("Line Type", phone.get("line_type"))
        if phone.get("timezones"):
            _kv("Timezones", ", ".join(phone["timezones"]))
        pdf.ln(2)

    # Professional & LinkedIn Profile
    prof = results.get("professional")
    if isinstance(prof, dict):
        _pdf_section(pdf, "Professional & LinkedIn Profile")
        _kv("Name", prof.get("full_name"))
        _kv("Headline", prof.get("headline"))
        _kv("Current Role", prof.get("current_role"))
        _kv("Company", prof.get("current_company"))
        _kv("Location", prof.get("location"))
        _kv("Provider", f"{prof.get('provider', '')} ({prof.get('confidence', '')})")
        if prof.get("linkedin_url"):
            _line(f"LinkedIn: {prof['linkedin_url']}", link=prof["linkedin_url"])
        for exp in (prof.get("work_history") or [])[:5]:
            role_part = f"{exp.get('role')} @ " if exp.get("role") else ""
            date_part = f" ({exp.get('date_range')})" if exp.get("date_range") else ""
            _line(f"  * {role_part}{exp.get('company', '')}{date_part}", size=9)
        pdf.ln(2)

    # Verified & Likely Social Profiles
    confident_socials = [p for p in social_profiles if p.get("bucket") != "possible"]
    possible_count = len(social_profiles) - len(confident_socials)
    if confident_socials or possible_count:
        _pdf_section(pdf, f"Social Profiles ({len(confident_socials)} Verified/Likely)")
        for sp in confident_socials[:25]:
            pct = round(float(sp.get("confidence_score") or 0) * 100)
            bucket = str(sp.get("bucket") or sp.get("confidence") or "").upper()
            _line(
                f"* {sp.get('platform', '?')} (@{sp.get('username', '')}) [{bucket} {pct}%]",
                font_style="B",
                size=10,
            )
            if sp.get("url"):
                _line(f"  {sp['url']}", size=9, link=sp["url"])
        if possible_count > 0:
            _line(f"Note: {possible_count} low-confidence (<40%) possible matches omitted.", font_style="I", size=9)
        pdf.ln(2)

    # Cryptographic Proofs (PGP & Keybase)
    pgp = results.get("pgp") or {}
    keybase = results.get("keybase") or {}
    if pgp.get("found") or keybase.get("found"):
        _pdf_section(pdf, "Cryptographic Proofs (PGP & Keybase)")
        if pgp.get("found"):
            _kv("PGP Fingerprint", pgp.get("fingerprint"))
            for uid in (pgp.get("uids") or [])[:5]:
                _line(f"  * UID: {uid}", size=9)
        if keybase.get("found"):
            _kv("Keybase", f"@{keybase.get('username', '')} ({keybase.get('profile_url', '')})")
            for pr in (keybase.get("proofs") or [])[:8]:
                _line(f"  * {pr.get('proof_type', '')}: {pr.get('nametag', '')}", size=9)
        pdf.ln(2)

    # Public Records
    pub = results.get("public_records") or {}
    if any(pub.get(k) for k in ("wayback", "academic_profiles", "corporate_records", "sec_filings")):
        _pdf_section(pdf, "Public Records & Web Archives")
        for wb in (pub.get("wayback") or [])[:3]:
            _line(f"* Wayback ({wb.get('target_url')}): {wb.get('snapshot_count', 0)} snapshots ({wb.get('first_capture', '')} to {wb.get('last_capture', '')})", size=9)
        for ap in (pub.get("academic_profiles") or [])[:3]:
            _line(f"* OpenAlex: {ap.get('display_name')} | Works: {ap.get('works_count', 0)} | Citations: {ap.get('cited_by_count', 0)}", size=9)
        for cr in (pub.get("corporate_records") or [])[:5]:
            _line(f"* Corporate: {cr.get('company_name')} ({cr.get('position') or 'Officer'}) [{cr.get('jurisdiction_code') or ''}]", size=9)
        for sf in (pub.get("sec_filings") or [])[:5]:
            _line(f"* SEC {sf.get('form_type')}: {sf.get('entity_name')} ({sf.get('filed_date') or ''})", size=9)
        pdf.ln(2)

    # Breaches
    _pdf_section(pdf, f"Data Breaches ({len(breaches)} found)")
    if breaches:
        for b in breaches:
            b_name = _pdf_safe(b.get("name", "Unknown"))
            b_date = _pdf_safe(b.get("breach_date", "N/A"))
            _line(f"* {b_name} ({b_date})", font_style="B", size=10)
            classes = _pdf_safe(", ".join(b.get("data_classes", [])))
            if classes:
                pdf.set_font("Helvetica", "", 9)
                pdf.multi_cell(0, 5, f"  Data exposed: {classes}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        _line("No breaches found.", font_style="I", size=10)
    pdf.ln(2)

    # Registered Accounts (Holehe)
    accounts = [a for a in (results.get("accounts") or []) if a.get("exists")]
    if accounts:
        _pdf_section(pdf, f"Registered Accounts ({len(accounts)} found)")
        for a in accounts:
            _line(f"* {a.get('service', '?')} [{a.get('category', 'other')}]", size=10)
        pdf.ln(2)

    # Domain Intelligence
    domain = results.get("domain") or {}
    if domain and (domain.get("registrar") or domain.get("mx_records") or domain.get("contacts")):
        _pdf_section(pdf, f"Domain Intelligence: {domain.get('domain', '')}")
        _kv("Registrar", domain.get("registrar"))
        _kv("Organization", domain.get("organization"))
        _kv("Email Pattern", domain.get("email_pattern"))
        _kv("Created", domain.get("creation_date"))
        _kv("Expires", domain.get("expiration_date"))
        _kv("SPF", domain.get("spf_record"))
        _kv("DMARC", domain.get("dmarc_record"))
        if domain.get("mx_records"):
            _kv("MX Records", ", ".join(domain["mx_records"]))
        for ct in (domain.get("contacts") or [])[:10]:
            _line(f"  * {ct.get('email', '')} ({ct.get('position') or 'Contact'})", size=9)
        pdf.ln(2)

    # Discovered Pivots
    if pivots:
        _pdf_section(pdf, f"Discovered Pivots ({len(pivots)})")
        for pv in pivots[:25]:
            _line(f"* [{pv.get('pivot_type', '')}] {pv.get('value', '')} (source: {pv.get('source', '')}, {pv.get('confidence', '')})", size=9)

    return bytes(pdf.output())


def _pdf_section(pdf, title: str):
    from fpdf.enums import XPos, YPos

    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(40, 60, 140)
    pdf.cell(0, 9, _pdf_safe(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_draw_color(40, 60, 140)
    pdf.line(pdf.get_x(), pdf.get_y(), pdf.get_x() + 180, pdf.get_y())
    pdf.ln(3)
    pdf.set_text_color(30, 30, 30)

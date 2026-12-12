"""
Branded Custom HTML5 & PDF Report Builder (Phase C).
Supports TLP 2.0 classification banners, organization branding, SSRF-safe
logo fetching, section toggles, and Windows+Docker compatible fpdf2 PDF output.
"""
from __future__ import annotations

import base64
import html
import ipaddress
import re
import socket
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from fpdf import FPDF, XPos, YPos
import httpx

from app import database
from app.config import settings
from app.models import CustomReportRequest, ReportBrandingConfig, TlpLevel
from app.services import case_service, redaction_service, remediation_service

TLP_STYLES: Dict[TlpLevel, Tuple[str, str, str]] = {
    "TLP:CLEAR": ("#F1F5F9", "#0F172A", "Disclosure is not limited."),
    "TLP:GREEN": ("#DCFCE7", "#166534", "Limited disclosure: recipients may share within their community."),
    "TLP:AMBER": ("#FEF3C7", "#92400E", "Limited disclosure: share only within organization and clients on need-to-know."),
    "TLP:RED": ("#FEE2E2", "#991B1B", "Not for disclosure: restricted to participants present."),
}

_MAX_LOGO_BYTES = 512 * 1024


def _pdf_text(val: Any) -> str:
    """Sanitize text for fpdf2 core fonts (latin-1 safe)."""
    s = str(val or "")
    replacements = {
        "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'",
        "\u201c": '"', "\u201d": '"', "\u2022": "*", "\u2192": "->",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return s.encode("latin-1", errors="replace").decode("latin-1")


async def fetch_safe_logo_bytes(logo_url: Optional[str]) -> Optional[Tuple[bytes, str]]:
    """Fetch logo bytes safely (data URI or public HTTPS only, no redirects, 512KB cap)."""
    if not logo_url or not logo_url.strip():
        return None
    raw = logo_url.strip()

    if raw.startswith("data:image/"):
        m = re.match(r"^data:(image/(?:png|jpeg|jpg));base64,([A-Za-z0-9+/=\s]+)$", raw, re.IGNORECASE)
        if not m:
            return None
        mime = m.group(1).lower()
        try:
            data = base64.b64decode(m.group(2), validate=True)
            if len(data) <= _MAX_LOGO_BYTES:
                return data, mime
        except Exception:
            return None
        return None

    try:
        parsed = urlparse(raw)
        if parsed.scheme != "https" or not parsed.hostname:
            return None
        infos = socket.getaddrinfo(parsed.hostname, None)
        for info in infos:
            ip_str = info[4][0]
            if not ipaddress.ip_address(ip_str).is_global:
                return None

        async with httpx.AsyncClient(follow_redirects=False, timeout=5.0) as client:
            resp = await client.get(raw)
        if resp.status_code != 200 or len(resp.content) > _MAX_LOGO_BYTES:
            return None
        data = resp.content
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return data, "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return data, "image/jpeg"
    except Exception:
        return None
    return None


def build_html_report(
    *,
    title: str,
    tlp: TlpLevel,
    branding: ReportBrandingConfig,
    sections: List[str],
    payload: Dict[str, Any],
    remediation_items: Optional[List[Dict[str, Any]]] = None,
    logo_data: Optional[Tuple[bytes, str]] = None,
) -> str:
    bg, fg, notice = TLP_STYLES[tlp]
    esc = html.escape
    accent = branding.primary_color

    logo_html = ""
    if logo_data:
        b64 = base64.b64encode(logo_data[0]).decode("ascii")
        logo_html = f'<img src="data:{esc(logo_data[1])};base64,{b64}" alt="Logo" style="height:36px;object-fit:contain;" />'

    sec_html: List[str] = []
    results = payload.get("results") or payload

    if "executive_summary" in sections:
        target = payload.get("target") or (payload.get("case") or {}).get("title") or title
        sec_html.append(
            f"<section><h2>Executive Summary</h2>"
            f"<p><strong>Target / Subject:</strong> {esc(str(target))}</p>"
            f"<p><strong>Classification:</strong> {esc(tlp)} — {esc(notice)}</p></section>"
        )

    if "risk_breakdown" in sections and isinstance(results.get("risk"), dict):
        r = results["risk"]
        sec_html.append(
            f"<section><h2>Risk Assessment</h2>"
            f"<p>Score: <strong>{esc(str(r.get('score', 0)))}/100</strong> ({esc(str(r.get('label', 'Unknown')))})</p></section>"
        )

    if "breaches" in sections and results.get("breaches"):
        rows = "".join(
            f"<li><strong>{esc(str(b.get('name', 'Breach')))}</strong> "
            f"({esc(str(b.get('breach_date') or 'N/A'))})</li>"
            for b in (results.get("breaches") or [])[:30]
            if isinstance(b, dict)
        )
        sec_html.append(f"<section><h2>Data Breaches ({len(results.get('breaches') or [])})</h2><ul>{rows}</ul></section>")

    if "social_profiles" in sections and results.get("social_profiles"):
        rows = "".join(
            f"<li>{esc(str(sp.get('platform', 'Platform')))}: {esc(str(sp.get('username') or sp.get('url') or ''))}</li>"
            for sp in (results.get("social_profiles") or [])[:40]
            if isinstance(sp, dict)
        )
        sec_html.append(f"<section><h2>Social & Developer Profiles</h2><ul>{rows}</ul></section>")

    if "domain_infrastructure" in sections and isinstance(results.get("domain"), dict) and results["domain"].get("domain"):
        dom = results["domain"]
        sec_html.append(
            f"<section><h2>Domain & Infrastructure</h2>"
            f"<p><strong>Domain:</strong> {esc(str(dom.get('domain')))} · Registrar: {esc(str(dom.get('registrar') or 'N/A'))}</p></section>"
        )

    if "remediation_plan" in sections and remediation_items:
        rows = "".join(
            f"<li>[{esc(str(it.get('severity', 'medium')).upper())}] {esc(str(it.get('title', '')))} — <em>{esc(str(it.get('status', 'todo')))}</em></li>"
            for it in remediation_items
        )
        sec_html.append(f"<section><h2>Remediation Plan</h2><ul>{rows}</ul></section>")

    if "case_notes" in sections and payload.get("notes"):
        rows = "".join(
            f"<div class='note'><h4>{esc(str(n.get('title', 'Note')))}</h4><p>{esc(str(n.get('content', '')))}</p></div>"
            for n in payload["notes"]
        )
        sec_html.append(f"<section><h2>Analyst Case Notes</h2>{rows}</section>")

    body = "\n".join(sec_html) or "<section><p>No selected sections contained data.</p></section>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{esc(title)} — {esc(branding.org_name)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; color: #0f172a; margin: 0; padding: 0; background: #fff; }}
  .tlp-bar {{ background: {bg}; color: {fg}; text-align: center; font-weight: 700; font-size: 12px; padding: 8px 16px; letter-spacing: 0.08em; }}
  header {{ border-bottom: 3px solid {esc(accent)}; padding: 20px 32px; display: flex; align-items: center; justify-content: space-between; }}
  main {{ padding: 24px 32px; max-width: 900px; margin: 0 auto; }}
  h1 {{ margin: 0; font-size: 22px; color: {esc(accent)}; }}
  h2 {{ font-size: 15px; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; margin-top: 24px; color: {esc(accent)}; }}
  .note {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 14px; margin-bottom: 10px; }}
  footer {{ margin-top: 40px; padding: 14px 32px; font-size: 11px; color: #64748b; border-top: 1px solid #e2e8f0; text-align: center; }}
  @media print {{ .tlp-bar {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }} }}
</style>
</head>
<body>
  <div class="tlp-bar">{esc(tlp)} — {esc(notice)}</div>
  <header>
    <div>
      <div style="font-size:12px;color:#64748b;font-weight:600;">{esc(branding.org_name)}</div>
      <h1>{esc(title)}</h1>
    </div>
    {logo_html}
  </header>
  <main>{body}</main>
  <footer>{esc(branding.footer_text)}</footer>
  <div class="tlp-bar">{esc(tlp)}</div>
</body>
</html>"""


class _BrandedFPDF(FPDF):
    def __init__(self, org_name: str, tlp: TlpLevel, footer_text: str) -> None:
        super().__init__()
        self.org_name = _pdf_text(org_name)
        self.tlp = tlp
        self.footer_text = _pdf_text(footer_text)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 9)
        self.set_fill_color(241, 245, 249)
        self.set_text_color(15, 23, 42)
        self.cell(
            0, 7, f"{self.tlp}  |  {self.org_name}",
            new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True,
        )
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 8, f"{self.footer_text}  |  {self.tlp}  |  Page {self.page_no()}/{{nb}}", align="C")


def build_pdf_report(
    *,
    title: str,
    tlp: TlpLevel,
    branding: ReportBrandingConfig,
    sections: List[str],
    payload: Dict[str, Any],
    remediation_items: Optional[List[Dict[str, Any]]] = None,
    html_fallback_str: Optional[str] = None,
) -> bytes:
    if settings.enable_weasyprint and html_fallback_str:
        try:
            import weasyprint  # type: ignore

            return weasyprint.HTML(string=html_fallback_str).write_pdf()
        except Exception:
            pass

    pdf = _BrandedFPDF(branding.org_name, tlp, branding.footer_text)
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=18)

    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 10, _pdf_text(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    results = payload.get("results") or payload

    def _section_heading(label: str) -> None:
        pdf.ln(3)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(30, 41, 59)
        pdf.cell(0, 8, _pdf_text(label), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(51, 65, 85)

    def _write_line(text: str, h: int = 6) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, h, _pdf_text(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if "executive_summary" in sections:
        _section_heading("Executive Summary")
        target = payload.get("target") or (payload.get("case") or {}).get("title") or title
        _write_line(f"Target / Subject: {target}")
        _write_line(f"Classification: {tlp}")

    if "risk_breakdown" in sections and isinstance(results.get("risk"), dict):
        _section_heading("Risk Assessment")
        r = results["risk"]
        _write_line(f"Risk Score: {r.get('score', 0)}/100 ({r.get('label', 'Unknown')})")

    if "breaches" in sections and results.get("breaches"):
        _section_heading(f"Data Breaches ({len(results.get('breaches') or [])})")
        for b in (results.get("breaches") or [])[:25]:
            if isinstance(b, dict):
                _write_line(f"- {b.get('name', 'Breach')} ({b.get('breach_date') or 'N/A'})", h=5)

    if "social_profiles" in sections and results.get("social_profiles"):
        _section_heading("Social & Developer Profiles")
        for sp in (results.get("social_profiles") or [])[:30]:
            if isinstance(sp, dict):
                _write_line(f"- {sp.get('platform', 'Platform')}: {sp.get('username') or sp.get('url') or ''}", h=5)

    if "remediation_plan" in sections and remediation_items:
        _section_heading("Remediation Plan")
        for it in remediation_items:
            _write_line(f"- [{str(it.get('severity', 'medium')).upper()}] {it.get('title', '')} ({it.get('status', 'todo')})", h=5)

    if "case_notes" in sections and payload.get("notes"):
        _section_heading("Analyst Case Notes")
        for n in payload["notes"]:
            _write_line(f"* {n.get('title', 'Note')}: {n.get('content', '')[:400]}", h=5)

    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else str(out).encode("latin-1")


async def generate_custom_report(
    user_id: Optional[str], req: CustomReportRequest
) -> Tuple[bytes, str, str]:
    saved_branding = database.get_report_branding(user_id)
    branding = req.branding_override or ReportBrandingConfig(
        org_name=saved_branding.get("org_name", "NexusProbe Intelligence"),
        logo_url=saved_branding.get("logo_url"),
        primary_color=saved_branding.get("primary_color", "#0F172A"),
        default_tlp=saved_branding.get("default_tlp", "TLP:AMBER"),
        footer_text=saved_branding.get("footer_text", "Confidential — Generated by NexusProbe OSINT Platform"),
    )
    tlp: TlpLevel = req.tlp_level or branding.default_tlp

    remediation_items: Optional[List[Dict[str, Any]]] = None
    if req.search_id:
        rec = database.get_search(req.search_id)
        if not rec:
            raise ValueError("Search not found.")
        payload = redaction_service.redact_search_payload(rec, req.redaction_mode)
        title = f"OSINT Report: {(payload.get('results') or {}).get('target') or payload.get('email') or req.search_id[:8]}"
        if req.include_remediation:
            summary = remediation_service.get_self_audit(user_id, rec)
            remediation_items = [it.model_dump(mode="json") for it in summary.items]
        slug = f"search-{req.search_id[:8]}"
    else:
        dossier = await case_service.build_case_dossier(str(req.case_id), user_id)
        if not dossier:
            raise ValueError("Case not found.")
        payload = redaction_service.redact_case_payload(dossier, req.redaction_mode)
        title = f"Case Dossier: {(payload.get('case') or {}).get('title') or str(req.case_id)[:8]}"
        slug = f"case-{str(req.case_id)[:8]}"

    logo_data = await fetch_safe_logo_bytes(branding.logo_url)
    html_str = build_html_report(
        title=title,
        tlp=tlp,
        branding=branding,
        sections=req.sections,
        payload=payload,
        remediation_items=remediation_items,
        logo_data=logo_data,
    )

    if req.format == "html":
        return html_str.encode("utf-8"), "text/html; charset=utf-8", f"nexusprobe-{slug}.html"

    pdf_bytes = build_pdf_report(
        title=title,
        tlp=tlp,
        branding=branding,
        sections=req.sections,
        payload=payload,
        remediation_items=remediation_items,
        html_fallback_str=html_str,
    )
    return pdf_bytes, "application/pdf", f"nexusprobe-{slug}.pdf"

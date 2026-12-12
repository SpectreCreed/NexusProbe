"""
Server-Side Redaction & Share Token/Passphrase Service (Phase C).
Applies deterministic masking (none, partial, strict) over search results
and case dossiers before serializing public shareable reports.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, Optional, Tuple

from app.models import RedactionMode

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]{1,64})@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_IPV4_RE = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b")
_PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s\-\(\)]{6,}\d)(?!\w)")


def generate_share_token() -> Tuple[str, str]:
    """Return (raw_url_token, sha256_hex_hash)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_share_token(raw)


def hash_share_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def hash_passphrase(passphrase: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_passphrase(passphrase: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, dk_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        dk = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def mask_email(val: str, mode: RedactionMode) -> str:
    if mode == "none" or not val or "@" not in val:
        return val
    if mode == "strict":
        return "[REDACTED_EMAIL]"
    local, dom = val.split("@", 1)
    dom_parts = dom.split(".", 1)
    masked_local = (local[0] + "***") if local else "***"
    masked_dom = (dom_parts[0][0] + "***") if dom_parts[0] else "***"
    tld = f".{dom_parts[1]}" if len(dom_parts) > 1 else ""
    return f"{masked_local}@{masked_dom}{tld}"


def mask_phone(val: str, mode: RedactionMode) -> str:
    if mode == "none" or not val:
        return val
    if mode == "strict":
        return "[REDACTED_PHONE]"
    digits = re.sub(r"\D", "", val)
    tail = digits[-4:] if len(digits) >= 4 else "****"
    return f"***-***-{tail}"


def mask_ip(val: str, mode: RedactionMode) -> str:
    if mode == "none" or not val:
        return val
    if mode == "strict":
        return "[REDACTED_IP]"
    if ":" in val:
        parts = val.split(":")
        return ":".join(parts[:2] + ["****"])
    parts = val.split(".")
    if len(parts) == 4:
        return f"{parts[0]}.{parts[1]}.***.***"
    return "[MASKED_IP]"


def mask_free_text(text: str, mode: RedactionMode) -> str:
    if mode == "none" or not text:
        return text
    out = _EMAIL_RE.sub(lambda m: mask_email(m.group(0), mode), text)
    out = _IPV4_RE.sub(lambda m: mask_ip(m.group(0), mode), out)
    out = _PHONE_RE.sub(lambda m: mask_phone(m.group(0), mode), out)
    return out


def redact_search_payload(search_record: Dict[str, Any], mode: RedactionMode) -> Dict[str, Any]:
    """Return a deep-copied, redacted search record safe for public sharing."""
    rec = copy.deepcopy(search_record)
    rec.pop("user_id", None)
    rec.pop("requester_ip_hash", None)

    if mode == "none":
        return rec

    results = rec.get("results") or {}
    if isinstance(rec.get("email"), str):
        rec["email"] = (
            "[REDACTED TARGET]" if mode == "strict" else mask_email(rec["email"], mode)
        )

    if isinstance(results, dict):
        if isinstance(results.get("email"), str):
            results["email"] = (
                "[REDACTED TARGET]" if mode == "strict" else mask_email(results["email"], mode)
            )
        if isinstance(results.get("target"), str):
            t = results["target"]
            if mode == "strict":
                results["target"] = "[REDACTED TARGET]"
            elif "@" in t:
                results["target"] = mask_email(t, mode)
            else:
                results["target"] = mask_free_text(t, mode)

        # Breaches
        breaches = results.get("breaches") or []
        if mode == "strict":
            results["breaches"] = [
                {
                    "name": f"Breach #{i + 1} (Redacted)",
                    "breach_date": b.get("breach_date") if isinstance(b, dict) else None,
                    "data_classes": ["[REDACTED]"],
                }
                for i, b in enumerate(breaches)
            ]
        else:
            for b in breaches:
                if isinstance(b, dict) and isinstance(b.get("description"), str):
                    b["description"] = mask_free_text(b["description"], mode)

        # Domain WHOIS & IPs
        dom = results.get("domain")
        if isinstance(dom, dict):
            for k in ("registrant_name", "registrant_email", "registrant_phone", "registrant_address"):
                if dom.get(k):
                    dom[k] = "[REDACTED]" if mode == "strict" else mask_free_text(str(dom[k]), mode)
            if isinstance(dom.get("ip_addresses"), list):
                dom["ip_addresses"] = [mask_ip(str(ip), mode) for ip in dom["ip_addresses"]]

        # GitHub
        gh = results.get("github")
        if isinstance(gh, dict):
            if gh.get("email"):
                gh["email"] = mask_email(str(gh["email"]), mode)
            if isinstance(gh.get("commit_emails"), list):
                gh["commit_emails"] = [mask_email(str(e), mode) for e in gh["commit_emails"]]
            if mode == "strict":
                gh["username"] = "[REDACTED]"
                gh["profile_url"] = None

        # Social profiles
        if mode == "strict" and isinstance(results.get("social_profiles"), list):
            results["social_profiles"] = [
                {
                    "platform": sp.get("platform") if isinstance(sp, dict) else "Social",
                    "username": "[REDACTED]",
                    "url": None,
                    "bucket": sp.get("bucket") if isinstance(sp, dict) else "verified",
                }
                for sp in results["social_profiles"]
            ]

        # Phone
        ph = results.get("phone")
        if isinstance(ph, dict):
            for k in ("e164", "international", "national"):
                if ph.get(k):
                    ph[k] = mask_phone(str(ph[k]), mode)

        rec["results"] = results
    return rec


def redact_case_payload(case_dossier: Dict[str, Any], mode: RedactionMode) -> Dict[str, Any]:
    """Return a deep-copied, redacted Case Dossier safe for public sharing."""
    dossier = copy.deepcopy(case_dossier)
    if mode == "none":
        return dossier

    if isinstance(dossier.get("searches"), list):
        for s in dossier["searches"]:
            if isinstance(s, dict) and isinstance(s.get("target"), str):
                s["target"] = (
                    "[REDACTED TARGET]"
                    if mode == "strict"
                    else mask_free_text(s["target"], mode)
                )

    if isinstance(dossier.get("notes"), list):
        for n in dossier["notes"]:
            if isinstance(n, dict):
                n.pop("user_id", None)
                if mode == "strict":
                    n["content"] = "[REDACTED — STRICT MODE]"
                elif isinstance(n.get("content"), str):
                    n["content"] = mask_free_text(n["content"], mode)

    if mode == "strict" and isinstance(dossier.get("geo"), dict):
        for pt in dossier["geo"].get("points") or []:
            if isinstance(pt, dict):
                pt["label"] = f"{pt.get('country_code') or 'Region'} (Redacted)"
                pt["city"] = None

    return dossier

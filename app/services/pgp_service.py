"""
PGP Service — queries public OpenPGP keyservers by email to extract
verified User IDs (full names and alternate email addresses).
"""
from __future__ import annotations

import base64
import re
from urllib.parse import quote, unquote

import httpx

from app.models import PgpResult

_VKS_URL = "https://keys.openpgp.org/vks/v1/by-email/{email}"
_HKP_URL = "https://keyserver.ubuntu.com/pks/lookup"
_UID_RE = re.compile(r"^(?P<name>[^<(]+?)(?:\s*\([^)]*\))?\s*<(?P<email>[^>]+)>$")
_TIMEOUT = 8.0


def _decode_armored_uids(armored: str) -> list[str]:
    """Decode RFC 4880 ASCII-armored OpenPGP key and extract Tag 13 User ID packets."""
    lines = armored.splitlines()
    body_lines: list[str] = []
    in_body = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("-----BEGIN PGP PUBLIC KEY BLOCK-----"):
            in_body = False
            continue
        if stripped.startswith("-----END PGP PUBLIC KEY BLOCK-----"):
            break
        if not in_body:
            if stripped == "":
                in_body = True
            continue
        if stripped.startswith("="):
            # CRC24 checksum line ends the base64 payload
            break
        body_lines.append(stripped)

    if not body_lines:
        return []

    try:
        raw = base64.b64decode("".join(body_lines))
    except Exception:
        return []

    uids: list[str] = []
    idx = 0
    total = len(raw)
    while idx < total:
        header = raw[idx]
        idx += 1
        if not (header & 0x80):
            break

        if header & 0x40:
            # New packet format (RFC 4880 Section 4.2.2)
            tag = header & 0x3F
            if idx >= total:
                break
            first_len = raw[idx]
            idx += 1
            if first_len < 192:
                pkt_len = first_len
            elif first_len < 224:
                if idx >= total:
                    break
                pkt_len = ((first_len - 192) << 8) + raw[idx] + 192
                idx += 1
            elif first_len == 255:
                if idx + 4 > total:
                    break
                pkt_len = int.from_bytes(raw[idx : idx + 4], "big")
                idx += 4
            else:
                # Partial body lengths not expected for UID packets
                break
        else:
            # Old packet format (RFC 4880 Section 4.2.1)
            tag = (header >> 2) & 0x0F
            len_type = header & 0x03
            if len_type == 0:
                if idx >= total:
                    break
                pkt_len = raw[idx]
                idx += 1
            elif len_type == 1:
                if idx + 2 > total:
                    break
                pkt_len = int.from_bytes(raw[idx : idx + 2], "big")
                idx += 2
            elif len_type == 2:
                if idx + 4 > total:
                    break
                pkt_len = int.from_bytes(raw[idx : idx + 4], "big")
                idx += 4
            else:
                pkt_len = total - idx

        if idx + pkt_len > total:
            break
        payload = raw[idx : idx + pkt_len]
        idx += pkt_len

        if tag == 13:
            uid_text = payload.decode("utf-8", errors="replace").strip()
            if uid_text and uid_text not in uids:
                uids.append(uid_text)

    return uids


def _parse_uids(uids: list[str]) -> tuple[list[str], list[str]]:
    """Extract deduplicated names and emails from OpenPGP User ID strings."""
    names: list[str] = []
    emails: list[str] = []
    seen_names: set[str] = set()
    seen_emails: set[str] = set()

    for uid in uids:
        m = _UID_RE.match(uid.strip())
        if not m:
            continue
        name = m.group("name").strip()
        email = m.group("email").strip().lower()
        if name and name.lower() not in seen_names:
            seen_names.add(name.lower())
            names.append(name)
        if email and email not in seen_emails:
            seen_emails.add(email)
            emails.append(email)
    return names, emails


async def fetch_pgp_profile(email: str) -> PgpResult:
    """Query keys.openpgp.org (with Ubuntu HKP fallback) for public PGP UIDs."""
    email = email.strip().lower()
    if not email or "@" not in email:
        return PgpResult(found=False)

    encoded_email = quote(email, safe="")
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
            # 1. Primary: keys.openpgp.org VKS API
            vks_url = _VKS_URL.format(email=encoded_email)
            try:
                resp = await client.get(vks_url)
                if resp.status_code == 200 and "BEGIN PGP PUBLIC KEY BLOCK" in resp.text:
                    uids = _decode_armored_uids(resp.text)
                    names, emails = _parse_uids(uids)
                    if uids or names or emails:
                        return PgpResult(
                            found=True,
                            uids=uids,
                            names=names,
                            emails=emails,
                            key_url=vks_url,
                        )
            except Exception as exc:
                print(f"[PGP] keys.openpgp.org lookup failed for {email}: {exc}")

            # 2. Fallback: Ubuntu HKP machine-readable index
            try:
                hkp_resp = await client.get(
                    _HKP_URL,
                    params={"op": "index", "options": "mr", "search": email},
                )
                if hkp_resp.status_code == 200:
                    fingerprint: str | None = None
                    uids: list[str] = []
                    for line in hkp_resp.text.splitlines():
                        parts = line.split(":")
                        if line.startswith("pub:") and len(parts) > 1 and not fingerprint:
                            fingerprint = parts[1].strip() or None
                        elif line.startswith("uid:") and len(parts) > 1:
                            uid_val = unquote(parts[1]).strip()
                            if uid_val and uid_val not in uids:
                                uids.append(uid_val)
                    names, emails = _parse_uids(uids)
                    if uids or fingerprint:
                        return PgpResult(
                            found=True,
                            fingerprint=fingerprint,
                            uids=uids,
                            names=names,
                            emails=emails,
                            key_url=f"{_HKP_URL}?op=vindex&search={encoded_email}",
                        )
            except Exception as exc:
                print(f"[PGP] HKP fallback failed for {email}: {exc}")
    except Exception as exc:
        print(f"[PGP] Error for {email}: {exc}")

    return PgpResult(found=False)

"""
Opt-Out Suppression & Verification Service (Phase 4, 5 & Phase C).
Stores only keyed HMAC-SHA256 hashes (never plaintext PII) in Supabase `opt_outs`
and `optout_requests`, while honoring legacy SHA-256 hashes for backward compatibility.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import re
import secrets
import socket
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import uuid

import dns.resolver
import httpx
import phonenumbers

from app import database
from app.config import settings

_memory_optouts: set[str] = set()
_PHONE_RE = re.compile(r"^[\+\d][\d\s\-\(\)\.]{6,}$")
_ALLOWED_BIO_HOSTS = {
    "github.com",
    "gist.github.com",
    "gitlab.com",
    "keybase.io",
    "mastodon.social",
    "reddit.com",
    "www.reddit.com",
}


def normalize_optout_target(target: str, target_type: Optional[str] = None) -> str:
    cleaned = target.strip().lstrip("@")
    if target_type == "phone" or _PHONE_RE.match(cleaned):
        for region in (None, "US"):
            try:
                parsed = phonenumbers.parse(cleaned, region)
                if phonenumbers.is_valid_number(parsed):
                    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
            except Exception:
                continue
    return cleaned.lower()


def _legacy_sha256_hash(target: str, target_type: Optional[str] = None) -> str:
    norm = normalize_optout_target(target, target_type=target_type)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def hash_target(target: str, target_type: Optional[str] = None) -> str:
    """Compute keyed HMAC-SHA256 of normalized target."""
    norm = normalize_optout_target(target, target_type=target_type)
    pepper = settings.effective_optout_pepper.encode("utf-8")
    msg = f"{target_type or 'auto'}:{norm}".encode("utf-8")
    return hmac.new(pepper, msg, hashlib.sha256).hexdigest()


def hash_challenge_token(token: str) -> str:
    pepper = settings.effective_optout_pepper.encode("utf-8")
    return hmac.new(pepper, token.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def hash_ip(ip: str) -> str:
    pepper = settings.effective_optout_pepper.encode("utf-8")
    return hmac.new(pepper, ip.strip().encode("utf-8"), hashlib.sha256).hexdigest()


async def add_optout(
    target: str,
    reason: Optional[str] = None,
    *,
    target_type: Optional[str] = None,
    verification_method: Optional[str] = None,
    request_id: Optional[str] = None,
) -> str:
    target_hash = hash_target(target, target_type=target_type)
    _memory_optouts.add(target_hash)

    client = database.get_supabase()
    if client:
        try:
            row: Dict[str, Any] = {"target_hash": target_hash, "reason": reason}
            if verification_method:
                row["verification_method"] = verification_method
            if request_id:
                row["request_id"] = request_id
            client.table("opt_outs").upsert(row, on_conflict="target_hash").execute()
        except Exception as exc:
            print(f"[OptOut] Supabase insert failed (using memory store): {exc}")
    return target_hash


async def remove_optout(target: str, target_type: Optional[str] = None) -> str:
    target_hash = hash_target(target, target_type=target_type)
    legacy_hash = _legacy_sha256_hash(target, target_type=target_type)
    _memory_optouts.discard(target_hash)
    _memory_optouts.discard(legacy_hash)

    client = database.get_supabase()
    if client:
        try:
            client.table("opt_outs").delete().in_("target_hash", [target_hash, legacy_hash]).execute()
        except Exception as exc:
            print(f"[OptOut] Supabase delete failed: {exc}")
    return target_hash


async def is_opted_out(target: str, target_type: Optional[str] = None) -> bool:
    if not target or not target.strip():
        return False
    candidates = [
        hash_target(target, target_type=target_type),
        _legacy_sha256_hash(target, target_type=target_type),
    ]
    if target_type is None:
        # Also check explicit common types if called with auto
        for ttype in ("email", "domain", "username", "phone"):
            candidates.append(hash_target(target, target_type=ttype))

    if any(h in _memory_optouts for h in candidates):
        return True

    client = database.get_supabase()
    if client:
        try:
            resp = (
                client.table("opt_outs")
                .select("target_hash")
                .in_("target_hash", list(set(candidates)))
                .limit(1)
                .execute()
            )
            if resp.data:
                _memory_optouts.add(resp.data[0]["target_hash"])
                return True
        except Exception as exc:
            print(f"[OptOut] Supabase lookup failed: {exc}")
    return False


async def verify_turnstile_token(token: Optional[str], remote_ip: Optional[str]) -> bool:
    if not settings.turnstile_secret_key or not settings.turnstile_secret_key.strip():
        return True
    if not token:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={
                    "secret": settings.turnstile_secret_key.strip(),
                    "response": token,
                    **({"remoteip": remote_ip} if remote_ip else {}),
                },
            )
        return bool(resp.json().get("success"))
    except Exception:
        return False


def _send_otp_email_sync(recipient: str, code: str) -> None:
    if not settings.smtp_host or not settings.smtp_host.strip():
        print(f"[OptOut/Dev] Email OTP generated for verification (SMTP not configured).")
        return
    import smtplib
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["Subject"] = "NexusProbe Opt-Out Verification Code"
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient
    msg.set_content(
        f"Your NexusProbe opt-out verification code is: {code}\n"
        f"This code expires in {settings.optout_challenge_ttl_minutes} minutes."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def _resolve_txt_records(domain: str) -> List[str]:
    answers = dns.resolver.resolve(domain, "TXT", lifetime=5.0)
    out: List[str] = []
    for rdata in answers:
        out.append("".join(s.decode("utf-8", errors="ignore") for s in rdata.strings))
    return out


def _is_safe_public_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        if parsed.hostname.lower() not in _ALLOWED_BIO_HOSTS:
            return False
        infos = socket.getaddrinfo(parsed.hostname, None)
        for info in infos:
            ip_str = info[4][0]
            if not ipaddress.ip_address(ip_str).is_global:
                return False
        return True
    except Exception:
        return False


async def create_verification_challenge(
    *,
    target: str,
    target_type: str,
    verification_method: str,
    requester_ip: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a verification challenge without acting as an existence oracle."""
    if target_type == "email" and verification_method != "email_otp":
        raise ValueError("Email targets must use email_otp verification.")
    if target_type == "domain" and verification_method != "dns_txt":
        raise ValueError("Domain targets must use dns_txt verification.")
    if target_type == "username" and verification_method != "profile_bio":
        raise ValueError("Username targets must use profile_bio verification.")

    req_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(minutes=settings.optout_challenge_ttl_minutes)).isoformat()
    target_h = hash_target(target, target_type=target_type)
    ip_h = hash_ip(requester_ip) if requester_ip else None

    challenge_token_plain: Optional[str] = None
    if verification_method == "email_otp":
        otp = f"{secrets.randbelow(1_000_000):06d}"
        token_hash = hash_challenge_token(otp)
        await asyncio.to_thread(_send_otp_email_sync, normalize_optout_target(target, "email"), otp)
        instructions = (
            "If this email address is valid, a 6-digit verification code has been dispatched. "
            "Enter the code below to confirm ownership and suppress this identifier."
        )
        hint = None
    else:
        token_val = f"nexusprobe-verify={secrets.token_urlsafe(18)}"
        token_hash = hash_challenge_token(token_val)
        challenge_token_plain = token_val
        if verification_method == "dns_txt":
            dom = normalize_optout_target(target, "domain")
            instructions = f"Add a DNS TXT record on '{dom}' containing: {token_val}"
            hint = dom
        else:
            instructions = f"Add the token '{token_val}' to your public profile bio (GitHub, GitLab, Keybase, or Reddit) and submit the profile URL."
            hint = normalize_optout_target(target, "username")

    record = {
        "id": req_id,
        "target_hash": target_h,
        "target_type": target_type,
        "verification_method": verification_method,
        "challenge_token_hash": token_hash,
        "verification_hint": hint,
        "status": "pending",
        "attempts": 0,
        "max_attempts": 5,
        "requester_ip_hash": ip_h,
        "expires_at": expires_at,
        "verified_at": None,
        "created_at": now.isoformat(),
    }
    database.create_optout_request(record)

    return {
        "request_id": req_id,
        "status": "pending",
        "verification_method": verification_method,
        "instructions": instructions,
        "expires_at": expires_at,
        "challenge_token": challenge_token_plain,
    }


async def verify_challenge(
    *,
    request_id: str,
    code: Optional[str] = None,
    profile_url: Optional[str] = None,
) -> Dict[str, Any]:
    rec = database.get_optout_request(request_id)
    if not rec:
        raise ValueError("Verification request not found.")
    if rec.get("status") == "verified":
        return rec
    if rec.get("status") in ("expired", "failed"):
        raise ValueError("Verification request is no longer active.")

    now = datetime.now(timezone.utc)
    if str(rec.get("expires_at") or "") <= now.isoformat():
        database.update_optout_request(request_id, {"status": "expired"})
        raise ValueError("Verification request has expired.")

    attempts = int(rec.get("attempts", 0))
    max_attempts = int(rec.get("max_attempts", 5))
    if attempts >= max_attempts:
        database.update_optout_request(request_id, {"status": "failed"})
        raise ValueError("Maximum verification attempts exceeded.")

    method = rec["verification_method"]
    expected_hash = rec["challenge_token_hash"]
    matched = False

    if method == "email_otp":
        if not code:
            raise ValueError("Verification code is required.")
        matched = hmac.compare_digest(hash_challenge_token(code.strip()), expected_hash)
    elif method == "dns_txt":
        domain = rec.get("verification_hint") or ""
        try:
            txt_records = await asyncio.to_thread(_resolve_txt_records, domain)
            for txt in txt_records:
                for match in re.findall(r"nexusprobe-verify=[A-Za-z0-9_\-]+", txt):
                    if hmac.compare_digest(hash_challenge_token(match), expected_hash):
                        matched = True
                        break
                if matched:
                    break
        except Exception:
            matched = False
    elif method == "profile_bio":
        if not profile_url or not _is_safe_public_url(profile_url):
            raise ValueError("A valid HTTPS profile URL on a supported platform is required.")
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=False) as client:
                resp = await client.get(profile_url, headers={"User-Agent": "NexusProbe-Verifier/1.0"})
            if resp.status_code == 200:
                for match in re.findall(r"nexusprobe-verify=[A-Za-z0-9_\-]+", resp.text):
                    if hmac.compare_digest(hash_challenge_token(match), expected_hash):
                        matched = True
                        break
        except Exception:
            matched = False

    if not matched:
        next_attempts = attempts + 1
        new_status = "failed" if next_attempts >= max_attempts else "pending"
        database.update_optout_request(
            request_id,
            {"attempts": next_attempts, "status": new_status},
        )
        raise ValueError("Verification proof did not match.")

    now_iso = now.isoformat()
    updated = database.update_optout_request(
        request_id,
        {"status": "verified", "verified_at": now_iso},
    )
    target_hash = rec["target_hash"]
    _memory_optouts.add(target_hash)
    client = database.get_supabase()
    if client:
        try:
            client.table("opt_outs").upsert(
                {
                    "target_hash": target_hash,
                    "reason": "self_service_verified",
                    "verification_method": method,
                    "request_id": request_id,
                    "verified_at": now_iso,
                },
                on_conflict="target_hash",
            ).execute()
        except Exception as exc:
            print(f"[OptOut] Supabase verified insert failed: {exc}")

    return updated or rec

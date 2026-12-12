"""
Multi-Channel Alert Delivery Service with Strict SSRF Protection (Phase D).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import ipaddress
import json
import smtplib
from email.message import EmailMessage
import socket
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import uuid

import httpx

from app import database
from app.config import settings
from app.utils.crypto import (
    build_channel_aad,
    decrypt_secret,
    sign_webhook_payload,
)

_BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}


class SSRFBlockedError(ValueError):
    """Raised when an outbound alert URL targets an internal/private network."""


class AlertDeliveryError(Exception):
    """Raised when an alert channel fails delivery."""


def _is_blocked_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        cgnat = ipaddress.ip_network("100.64.0.0/10")
        if ip in cgnat:
            return True
    return False


def validate_outbound_url(url: str) -> str:
    """Validate URL scheme, host, and resolved DNS IPs against SSRF."""
    parsed = urlparse((url or "").strip())
    allowed_schemes = ("https", "http") if settings.alert_allow_http_in_dev else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
        raise SSRFBlockedError(f"URL scheme '{parsed.scheme}' is not allowed (HTTPS required).")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SSRFBlockedError("URL hostname is required.")
    if host in _BLOCKED_HOSTS or host.endswith((".localhost", ".local", ".internal")):
        raise SSRFBlockedError(f"Blocked internal hostname: {host}")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except Exception as exc:
        raise SSRFBlockedError(f"DNS resolution failed for {host}: {exc}") from exc

    if not infos:
        raise SSRFBlockedError(f"No DNS records resolved for {host}")

    for info in infos:
        ip_str = info[4][0]
        if _is_blocked_ip(ip_str):
            raise SSRFBlockedError(f"Blocked non-public IP address resolved for {host}.")
    return url.strip()


def _send_smtp_email(to_email: str, subject: str, body_text: str) -> None:
    if not settings.smtp_host or not settings.smtp_host.strip():
        raise AlertDeliveryError("SMTP is not configured on this server.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = to_email
    msg.set_content(body_text)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def _format_payload(
    channel_type: str,
    event_type: str,
    watchlist: Dict[str, Any],
    diff: Dict[str, Any],
) -> Dict[str, Any]:
    target = watchlist.get("target_value") or watchlist.get("email") or "target"
    delta = diff.get("risk_delta", 0)
    if channel_type == "slack":
        return {
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": f"NexusProbe Alert: {event_type}"}},
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*Target:* `{target}` ({watchlist.get('target_type', 'email')})\n*Risk Delta:* `{delta:+d}`",
                    },
                },
            ]
        }
    if channel_type == "discord":
        color = 0xEF4444 if delta > 0 else (0xF59E0B if event_type == "watchlist.diff" else 0x3B82F6)
        return {
            "embeds": [
                {
                    "title": f"NexusProbe Alert: {event_type}",
                    "description": f"Target: `{target}` | Risk Delta: `{delta:+d}`",
                    "color": color,
                }
            ]
        }
    return {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "watchlist_id": watchlist.get("id"),
        "target": target,
        "target_type": watchlist.get("target_type", "email"),
        "diff": diff,
    }


async def deliver_to_channel(
    user_id: str,
    channel: Dict[str, Any],
    watchlist: Dict[str, Any],
    diff: Dict[str, Any],
    *,
    event_type: str = "watchlist.diff",
) -> Dict[str, Any]:
    uid = database._effective_uid(user_id)
    ctype = channel["channel_type"]
    config = json.loads(
        decrypt_secret(channel["encrypted_config"], aad=build_channel_aad(uid, ctype))
    )
    signing_secret = None
    if channel.get("encrypted_signing_secret"):
        signing_secret = decrypt_secret(
            channel["encrypted_signing_secret"],
            aad=build_channel_aad(uid, ctype),
        )

    payload = _format_payload(ctype, event_type, watchlist, diff)
    delivery_id = str(uuid.uuid4())
    delivery = database.create_alert_delivery({
        "id": delivery_id,
        "user_id": uid,
        "channel_id": channel["id"],
        "watchlist_id": watchlist.get("id"),
        "event_type": event_type,
        "status": "pending",
        "attempts": 0,
        "http_status": None,
        "error_message": None,
        "payload_preview": payload,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "delivered_at": None,
    })

    if ctype == "email":
        try:
            target = watchlist.get("target_value") or "target"
            await asyncio.to_thread(
                _send_smtp_email,
                config["to_email"],
                f"[NexusProbe] {event_type}: {target}",
                json.dumps(payload, indent=2),
            )
            return database.update_alert_delivery(
                delivery_id,
                {
                    "status": "sent",
                    "attempts": 1,
                    "delivered_at": datetime.now(timezone.utc).isoformat(),
                },
            ) or delivery
        except Exception as exc:
            return database.update_alert_delivery(
                delivery_id,
                {"status": "failed", "attempts": 1, "error_message": str(exc)[:300]},
            ) or delivery

    target_url = config.get("url") or config.get("webhook_url") or ""
    body_bytes = json.dumps(payload).encode("utf-8")
    max_retries = max(1, settings.alert_max_retries)
    last_err = None
    last_status = None

    for attempt in range(1, max_retries + 1):
        try:
            validate_outbound_url(target_url)
            ts = str(int(time.time()))
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "NexusProbe-Alerts/1.0",
                "X-NexusProbe-Event": event_type,
                "X-NexusProbe-Timestamp": ts,
            }
            if signing_secret and ctype == "webhook":
                headers["X-NexusProbe-Signature"] = sign_webhook_payload(signing_secret, ts, body_bytes)

            async with httpx.AsyncClient(
                timeout=settings.alert_http_timeout_seconds,
                follow_redirects=False,
            ) as client:
                resp = await client.post(target_url, content=body_bytes, headers=headers)

            last_status = resp.status_code
            if 200 <= resp.status_code < 300:
                return database.update_alert_delivery(
                    delivery_id,
                    {
                        "status": "sent",
                        "attempts": attempt,
                        "http_status": resp.status_code,
                        "delivered_at": datetime.now(timezone.utc).isoformat(),
                    },
                ) or delivery
            if 300 <= resp.status_code < 400:
                last_err = f"Redirect blocked (HTTP {resp.status_code})"
                break
            last_err = f"HTTP {resp.status_code}"
            if 400 <= resp.status_code < 500 and resp.status_code != 429:
                break
        except SSRFBlockedError as exc:
            last_err = str(exc)
            break
        except Exception as exc:
            last_err = str(exc)

        if attempt < max_retries:
            await asyncio.sleep(min(4, 2 ** (attempt - 1)))

    return database.update_alert_delivery(
        delivery_id,
        {
            "status": "failed",
            "attempts": attempt,
            "http_status": last_status,
            "error_message": (last_err or "Delivery failed")[:300],
        },
    ) or delivery


async def dispatch_watchlist_alert(
    user_id: str,
    watchlist: Dict[str, Any],
    diff: Dict[str, Any],
    *,
    event_type: str = "watchlist.diff",
) -> List[Dict[str, Any]]:
    channels = database.list_alert_channels(user_id, active_only=True)
    results: List[Dict[str, Any]] = []
    for ch in channels:
        res = await deliver_to_channel(user_id, ch, watchlist, diff, event_type=event_type)
        results.append(res)
    return results


async def send_test_channel_ping(user_id: str, channel_id: str) -> Dict[str, Any]:
    ch = database.get_alert_channel(channel_id, user_id)
    if not ch:
        raise ValueError("Alert channel not found.")
    synthetic_wl = {"id": None, "target_value": "test@nexusprobe.local", "target_type": "email"}
    synthetic_diff = {"risk_delta": 0, "added_breaches": [], "added_profiles": []}
    delivery = await deliver_to_channel(
        user_id, ch, synthetic_wl, synthetic_diff, event_type="channel.test"
    )
    database.update_alert_channel(
        channel_id,
        user_id,
        {
            "last_tested_at": datetime.now(timezone.utc).isoformat(),
            "last_test_status": delivery.get("status"),
        },
    )
    return delivery

"""
Opt-Out Suppression Service (Phase 4 & Phase 5 phone E.164 normalization).
Stores only SHA-256 hashes of opted-out targets (never plaintext PII)
in Supabase `opt_outs` (when configured) with an in-memory fallback set.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional

import phonenumbers

from app import database

_memory_optouts: set[str] = set()
_PHONE_RE = re.compile(r"^[\+\d][\d\s\-\(\)\.]{6,}$")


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


def hash_target(target: str, target_type: Optional[str] = None) -> str:
    norm = normalize_optout_target(target, target_type=target_type)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


async def add_optout(target: str, reason: Optional[str] = None) -> str:
    target_hash = hash_target(target)
    _memory_optouts.add(target_hash)

    client = database.get_supabase()
    if client:
        try:
            client.table("opt_outs").upsert(
                {"target_hash": target_hash, "reason": reason},
                on_conflict="target_hash",
            ).execute()
        except Exception as exc:
            print(f"[OptOut] Supabase insert failed (using memory store): {exc}")
    return target_hash


async def remove_optout(target: str) -> str:
    target_hash = hash_target(target)
    _memory_optouts.discard(target_hash)

    client = database.get_supabase()
    if client:
        try:
            client.table("opt_outs").delete().eq("target_hash", target_hash).execute()
        except Exception as exc:
            print(f"[OptOut] Supabase delete failed: {exc}")
    return target_hash


async def is_opted_out(target: str) -> bool:
    if not target or not target.strip():
        return False
    target_hash = hash_target(target)
    if target_hash in _memory_optouts:
        return True

    client = database.get_supabase()
    if client:
        try:
            resp = (
                client.table("opt_outs")
                .select("target_hash")
                .eq("target_hash", target_hash)
                .limit(1)
                .execute()
            )
            if resp.data:
                _memory_optouts.add(target_hash)
                return True
        except Exception:
            pass
    return False

"""
Smart Handle Candidate Generator.
Derives ranked username candidates from an email address (and optional Wave 1 display name)
while suppressing generic role addresses (admin@, info@, support@, etc.).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

ROLE_LOCAL_PARTS = {
    "admin", "administrator", "billing", "careers", "contact", "dev", "developer",
    "enquiry", "enquiries", "feedback", "hello", "help", "hr", "info", "jobs",
    "mail", "marketing", "media", "news", "no-reply", "noreply", "office", "ops",
    "postmaster", "press", "privacy", "root", "sales", "security", "service",
    "support", "sysadmin", "team", "test", "user", "webmaster",
}

_VALID_HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,38}$")


@dataclass(frozen=True)
class HandleCandidate:
    handle: str
    weight: float
    source: str


def is_role_address(email: str) -> bool:
    """Return True if the email local part is a generic role/team mailbox."""
    local = email.strip().lower().partition("@")[0].split("+", 1)[0]
    return local in ROLE_LOCAL_PARTS


def generate_handle_candidates(
    email: str,
    *,
    display_name: Optional[str] = None,
    max_candidates: int = 5,
) -> List[HandleCandidate]:
    """
    Generate ranked username candidates from an email address and optional display name.
    Prioritizes dot-stripped variants (critical for Gmail dot-insensitivity and
    platforms that disallow dots in handles) alongside the exact local part.
    """
    if not email or "@" not in email:
        return []

    local_part = email.strip().lower().partition("@")[0]
    base_local = local_part.split("+", 1)[0].strip()
    if len(base_local) < 3 or base_local in ROLE_LOCAL_PARTS:
        return []

    candidates: dict[str, HandleCandidate] = {}

    def _add(handle: str, weight: float, source: str) -> None:
        h = handle.strip().lower()
        if len(h) < 3 or h in ROLE_LOCAL_PARTS or not _VALID_HANDLE_RE.match(h):
            return
        existing = candidates.get(h)
        if existing is None or weight > existing.weight:
            candidates[h] = HandleCandidate(handle=h, weight=weight, source=source)

    # 1. Dot-stripped variant (e.g. chinmay.cb98 -> chinmaycb98)
    if "." in base_local:
        dot_stripped = base_local.replace(".", "")
        if len(dot_stripped) >= 4:
            _add(dot_stripped, 0.65, "email.dot_stripped")

    # 2. Exact local part (e.g. chinmay.cb98)
    if len(base_local) >= 4:
        _add(base_local, 0.60, "email.local_part")

    # 3. Separator swaps (dots/underscores/hyphens)
    if "." in base_local or "_" in base_local or "-" in base_local:
        _add(base_local.replace(".", "_").replace("-", "_"), 0.45, "email.sep_underscore")
        _add(base_local.replace(".", "-").replace("_", "-"), 0.40, "email.sep_hyphen")

    # 4. Display-name derived handles (only when Wave 1 recovered a multi-word name)
    if display_name:
        tokens = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in display_name.split()]
        tokens = [t for t in tokens if len(t) >= 2]
        if len(tokens) >= 2:
            first, last = tokens[0], tokens[-1]
            _add(f"{first}{last}", 0.50, "name.firstlast")
            _add(f"{first}_{last}", 0.42, "name.first_last")

    ranked = sorted(candidates.values(), key=lambda c: c.weight, reverse=True)
    return ranked[:max_candidates]

"""
Risk scoring service — computes an overall exposure score (0-100) from OSINT results.
"""
from __future__ import annotations
from typing import Dict, List, Optional
from app.models import RiskScore, BreachEntry, AccountEntry, DorkResult


def calculate_risk(
    breaches: List[BreachEntry],
    accounts: List[AccountEntry],
    has_gravatar: bool,
    has_domain_intel: bool,
    dorks: Optional[List[DorkResult]] = None,
) -> RiskScore:
    """
    Compute a 0-100 risk score from collected OSINT signals.

    Scoring breakdown:
    - Breaches:  up to 45 points (9 pts per breach, capped at 5)
    - Sensitive breaches: +5 bonus points each (capped at +10)
    - Accounts:  up to 25 points (2 pts per found account, capped at 25)
    - Gravatar / public profile: 5 points
    - Domain intel exposure: 5 points
    - Web mentions (dorks): up to 10 points (2 pts per mention, capped at 10)
    """
    breakdown: Dict[str, int] = {}

    # Breach score
    breach_score = min(len(breaches) * 9, 45)
    breakdown["breaches"] = breach_score

    # Sensitive breach bonus
    sensitive = sum(1 for b in breaches if b.is_sensitive)
    sensitive_score = min(sensitive * 5, 10)
    breakdown["sensitive_breaches"] = sensitive_score

    # Account score
    found_accounts = [a for a in accounts if a.exists]
    account_score = min(len(found_accounts) * 2, 25)
    breakdown["accounts"] = account_score

    # Gravatar / public profile
    gravatar_score = 5 if has_gravatar else 0
    breakdown["public_profile"] = gravatar_score

    # Domain intel
    domain_score = 5 if has_domain_intel else 0
    breakdown["domain_intel"] = domain_score

    # Public web mentions (dorks)
    dork_score = min(len(dorks or []) * 2, 10)
    breakdown["web_mentions"] = dork_score

    total = breach_score + sensitive_score + account_score + gravatar_score + domain_score + dork_score
    total = max(0, min(total, 100))

    # Label and color (aligned with frontend thresholds: <25, 25-49, 50-74, >=75)
    if total < 25:
        label, color = "Low", "emerald"
    elif total < 50:
        label, color = "Medium", "amber"
    elif total < 75:
        label, color = "High", "orange"
    else:
        label, color = "Critical", "red"

    return RiskScore(score=total, label=label, color=color, breakdown=breakdown)

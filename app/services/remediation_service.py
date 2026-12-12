"""
Self-Audit / "Protect My Footprint" Remediation Engine (Phase C).
Deterministic rule engine translating OsintResults into prioritized
remediation items and computing an Exposure Reduction Score.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app import database
from app.models import RemediationItem, RemediationSummary


def _evaluate_rules(results: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []

    # 1. Data Breaches
    breaches = results.get("breaches") or []
    if breaches:
        has_pw = any(
            "pass" in str(dc).lower()
            for b in breaches if isinstance(b, dict)
            for dc in (b.get("data_classes") or [])
        )
        items.append({
            "rule_key": "breach_rotation",
            "category": "breach",
            "severity": "critical" if has_pw else "high",
            "title": f"Rotate credentials across {len(breaches)} breached service(s)",
            "description": (
                "Your identifier appeared in public data breaches"
                + (" including password/credential exposures." if has_pw else ".")
            ),
            "action_url": "https://haveibeenpwned.com/",
            "steps": [
                "Change passwords immediately on any affected service where you still have an account.",
                "Never reuse passwords; generate unique 16+ character credentials in a password manager.",
                "Enable hardware-key or TOTP app-based Multi-Factor Authentication (MFA).",
            ],
            "impact_points": 30 if has_pw else 25,
            "source_module": "xposedornot",
        })

    # 2. GitHub Email Exposure
    gh = results.get("github") or {}
    if isinstance(gh, dict) and gh.get("found") and (gh.get("email") or gh.get("commit_emails")):
        items.append({
            "rule_key": "github_email_privacy",
            "category": "github",
            "severity": "high",
            "title": "Hide personal email on GitHub profile & git commits",
            "description": "Your GitHub profile or public commit metadata exposes a personal email address.",
            "action_url": "https://github.com/settings/emails",
            "steps": [
                "Open GitHub Settings -> Emails and enable 'Keep my email addresses private'.",
                "Enable 'Block command line pushes that expose my email'.",
                "Set your local git config user.email to your GitHub noreply address.",
            ],
            "impact_points": 15,
            "source_module": "github",
        })

    # 3. Gravatar Profile
    grav = results.get("gravatar") or {}
    if isinstance(grav, dict) and grav.get("found"):
        items.append({
            "rule_key": "gravatar_exposure",
            "category": "gravatar",
            "severity": "medium",
            "title": "Remove or unlink public Gravatar profile",
            "description": "An MD5/SHA256 hash of your email resolves to a public Gravatar profile or avatar.",
            "action_url": "https://gravatar.com/profile",
            "steps": [
                "Sign in to Gravatar and disable or delete the public profile associated with this email.",
                "Avoid reusing the same profile photo across pseudonymous and real-name accounts.",
            ],
            "impact_points": 10,
            "source_module": "gravatar",
        })

    # 4. WHOIS Registrant Exposure
    dom = results.get("domain") or {}
    if isinstance(dom, dict) and dom.get("domain"):
        reg_text = " ".join(
            str(dom.get(k) or "") for k in ("registrant_name", "registrant_email", "registrar")
        ).lower()
        if (dom.get("registrant_name") or dom.get("registrant_email")) and "redacted" not in reg_text and "privacy" not in reg_text:
            items.append({
                "rule_key": "whois_privacy",
                "category": "whois",
                "severity": "high",
                "title": f"Enable WHOIS / RDAP privacy on {dom['domain']}",
                "description": "Domain registration records appear to expose unredacted registrant contact details.",
                "action_url": None,
                "steps": [
                    "Enable WHOIS/RDAP privacy protection in your domain registrar dashboard.",
                    "Replace personal administrative emails with a role-based alias.",
                ],
                "impact_points": 20,
                "source_module": "domain_service",
            })

        # 5. DNS SPF / DMARC
        spf = dom.get("spf_record") or dom.get("spf")
        dmarc = dom.get("dmarc_record") or dom.get("dmarc")
        if not spf or not dmarc:
            items.append({
                "rule_key": "dns_email_auth",
                "category": "dns",
                "severity": "medium",
                "title": f"Harden SPF/DMARC email authentication for {dom['domain']}",
                "description": "Missing SPF or DMARC records make the domain easier to spoof in phishing attacks.",
                "action_url": "https://dmarc.org/overview/",
                "steps": [
                    "Publish a valid TXT SPF record authorizing only legitimate mail senders.",
                    "Add a _dmarc TXT record starting with p=quarantine and progressing to p=reject.",
                ],
                "impact_points": 12,
                "source_module": "domain_service",
            })

    # 6. Social Footprint
    socials = [
        sp for sp in (results.get("social_profiles") or [])
        if isinstance(sp, dict) and sp.get("bucket") != "possible"
    ]
    if len(socials) >= 3:
        items.append({
            "rule_key": "social_footprint_audit",
            "category": "social",
            "severity": "medium",
            "title": f"Audit privacy settings on {len(socials)} discovered social profiles",
            "description": "Multiple public accounts share linked handles, making cross-platform correlation trivial.",
            "action_url": None,
            "steps": [
                "Delete or deactivate unused legacy accounts.",
                "Disable search-engine indexing and public email/phone discoverability on active accounts.",
                "Use distinct usernames for sensitive vs. public-facing communities.",
            ],
            "impact_points": 15,
            "source_module": "social_service",
        })

    # 7. PGP Keyserver Metadata
    pgp = results.get("pgp") or {}
    if isinstance(pgp, dict) and pgp.get("found"):
        items.append({
            "rule_key": "pgp_keyserver_uid",
            "category": "pgp",
            "severity": "low",
            "title": "Review public PGP keyserver UIDs",
            "description": "Public HKP keyservers permanently index email addresses and names embedded in PGP UIDs.",
            "action_url": "https://keys.openpgp.org/",
            "steps": [
                "Revoke outdated keys and publish a revocation certificate.",
                "Request UID removal on keys.openpgp.org if your email was uploaded without consent.",
            ],
            "impact_points": 8,
            "source_module": "pgp_service",
        })

    # 8. Opt-Out Hygiene
    if items:
        items.append({
            "rule_key": "optout_suppression",
            "category": "broker",
            "severity": "low",
            "title": "Suppress your identifier from NexusProbe & data brokers",
            "description": "Use verified opt-out suppression to prevent future lookups of your personal identifier.",
            "action_url": "/opt-out",
            "steps": [
                "Submit a verified opt-out request on the NexusProbe /opt-out portal.",
                "Request removal from major people-search and data-broker aggregators.",
            ],
            "impact_points": 5,
            "source_module": "optout",
        })

    return items


def build_remediation_summary(
    search_id: str, target: str, raw_items: List[Dict[str, Any]]
) -> RemediationSummary:
    items = [RemediationItem(**{k: v for k, v in it.items() if k in RemediationItem.model_fields}) for it in raw_items]
    active_items = [it for it in items if it.status != "dismissed"]
    total_points = sum(it.impact_points for it in active_items)
    reclaimed_points = sum(it.impact_points for it in active_items if it.status == "done")
    completed_count = sum(1 for it in active_items if it.status == "done")

    score = 100 if total_points == 0 else int(round((reclaimed_points / total_points) * 100))

    sev_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    remaining = [it for it in active_items if it.status in ("todo", "in_progress")]
    if not remaining:
        rem_risk = "low"
    else:
        top_sev = max(remaining, key=lambda it: sev_rank[it.severity]).severity
        rem_risk = top_sev

    return RemediationSummary(
        search_id=search_id,
        target=target,
        exposure_reduction_score=score,
        reclaimed_points=reclaimed_points,
        total_points=total_points,
        completed_count=completed_count,
        total_count=len(active_items),
        remaining_risk_level=rem_risk,  # type: ignore[arg-type]
        items=items,
    )


def generate_self_audit(
    user_id: Optional[str], search_record: Dict[str, Any]
) -> RemediationSummary:
    search_id = str(search_record["id"])
    results = search_record.get("results") or {}
    target = str(results.get("target") or search_record.get("email") or search_id)
    rules = _evaluate_rules(results)
    saved = database.upsert_remediation_items(user_id, search_id, rules)
    return build_remediation_summary(search_id, target, saved)


def get_self_audit(
    user_id: Optional[str], search_record: Dict[str, Any]
) -> RemediationSummary:
    search_id = str(search_record["id"])
    existing = database.list_remediation_items(user_id, search_id)
    if not existing:
        return generate_self_audit(user_id, search_record)
    results = search_record.get("results") or {}
    target = str(results.get("target") or search_record.get("email") or search_id)
    return build_remediation_summary(search_id, target, existing)

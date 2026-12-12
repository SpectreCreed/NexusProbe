"""
Entity Resolution & Identity Graph Builder (Phase 4).

Scores every discovered SocialProfile from 0.0 to 1.0 using:
  - Verified cross-links (Gravatar accounts, Keybase proofs, GitHub twitter/blog, Hunter/PDL/Apollo)
  - Perceptual avatar hashing (imagehash.phash)
  - Fuzzy display_name & bio/location similarity (rapidfuzz with difflib fallback)
  - Handle corroboration vs short/common-handle penalty

Builds an IdentityGraph (nodes + edges) connecting Seed -> Pivots -> Social/Professional/Academic/Corporate/Domain.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
from io import BytesIO
import re
from typing import Optional

import httpx

from app.config import settings
from app.models import (
    ConfidenceLevel,
    Evidence,
    GraphEdge,
    GraphNode,
    IdentityGraph,
    OsintResults,
    SearchType,
    SocialProfile,
    UnifiedIdentity,
)
from app.services.cache import get_cache, make_cache_key

try:
    import imagehash
    from PIL import Image

    IMAGEHASH_AVAILABLE = True
except Exception:
    imagehash = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    IMAGEHASH_AVAILABLE = False

try:
    from rapidfuzz import fuzz as _rapidfuzz

    def _fuzzy_ratio(a: str, b: str) -> int:
        return int(_rapidfuzz.token_sort_ratio(a, b))
except Exception:
    def _fuzzy_ratio(a: str, b: str) -> int:
        return int(difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() * 100)


_COMMON_HANDLES = {
    "admin", "administrator", "alex", "alice", "andrew", "anna", "anon", "anonymous",
    "ben", "bob", "brian", "chris", "contact", "dan", "daniel", "dave", "david",
    "demo", "dev", "developer", "emma", "eric", "frank", "george", "guest", "help",
    "info", "jack", "james", "jane", "jason", "jennifer", "jessica", "joe", "john",
    "jon", "josh", "justin", "kate", "kevin", "laura", "lisa", "luke", "mail",
    "mark", "martin", "mary", "matt", "matthew", "max", "michael", "mike", "nick",
    "no-reply", "noreply", "paul", "peter", "rachel", "richard", "rob", "robert",
    "root", "ryan", "sales", "sam", "sarah", "scott", "sean", "security", "steve",
    "steven", "support", "sysadmin", "test", "thomas", "tim", "tom", "tony", "user",
    "webmaster", "william",
}

_STOPWORDS = {
    "this", "that", "with", "from", "have", "they", "been", "were", "what", "when",
    "where", "which", "about", "there", "their", "would", "could", "should", "into",
    "http", "https", "www", "com", "org", "net",
}

_CONF_SCORE = {
    ConfidenceLevel.HIGH: 0.9,
    ConfidenceLevel.MEDIUM: 0.6,
    ConfidenceLevel.LOW: 0.3,
}


_PLACEHOLDER_AVATAR_MARKERS = (
    "d=mp",
    "d=identicon",
    "d=mm",
    "mystery-person",
    "default_profile",
    "snoovatar_default",
    "avatar_default",
    "identicons/",
)


def _is_placeholder_avatar_url(url: Optional[str]) -> bool:
    if not url:
        return True
    low = url.lower()
    return any(m in low for m in _PLACEHOLDER_AVATAR_MARKERS)


def _norm_url(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _tokenize_keywords(text: Optional[str]) -> set[str]:
    if not text:
        return set()
    tokens = re.findall(r"[a-z0-9]{4,}", text.lower())
    return {t for t in tokens if t not in _STOPWORDS}


async def _fetch_phash(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    url: str,
) -> Optional[str]:
    if not IMAGEHASH_AVAILABLE or not url or not url.startswith(("http://", "https://")):
        return None
    cache = get_cache()
    key = make_cache_key("avatar_phash", url)
    cached = await cache.get(key)
    if isinstance(cached, str):
        return cached

    async with sem:
        try:
            resp = await client.get(url)
            if resp.status_code != 200 or len(resp.content) > 2 * 1024 * 1024:
                return None
            img = Image.open(BytesIO(resp.content))
            h_hex = str(imagehash.phash(img))
            await cache.set(key, h_hex)
            return h_hex
        except Exception:
            return None


def _phash_distance(hex_a: str, hex_b: str) -> int:
    if not IMAGEHASH_AVAILABLE or imagehash is None:
        return 999
    try:
        return int(imagehash.hex_to_hash(hex_a) - imagehash.hex_to_hash(hex_b))
    except Exception:
        return 999


async def resolve_entities(
    results: OsintResults,
    query: str,
    search_type: SearchType,
) -> OsintResults:
    """Score SocialProfiles with multi-signal corroboration and build IdentityGraph."""
    verified_urls: set[str] = set()
    verified_handles: set[tuple[str, str]] = set()
    known_names: list[str] = []
    known_keywords: set[str] = set()
    seed_avatar_urls: list[str] = []

    if search_type == SearchType.NAME and query.strip():
        known_names.append(query.strip())

    # Collect Gravatar ground-truth
    if results.gravatar and results.gravatar.found:
        if results.gravatar.has_custom_avatar and results.gravatar.avatar_url:
            seed_avatar_urls.append(results.gravatar.avatar_url)
        if results.gravatar.display_name:
            known_names.append(results.gravatar.display_name)
        known_keywords |= _tokenize_keywords(results.gravatar.about_me)
        known_keywords |= _tokenize_keywords(results.gravatar.location)
        for acc in results.gravatar.accounts:
            if acc.url:
                verified_urls.add(_norm_url(acc.url))
            if acc.username:
                verified_handles.add((acc.shortname.strip().lower(), acc.username.strip().lower()))

    # Collect GitHub ground-truth
    if results.github and results.github.found:
        if results.github.avatar_url:
            seed_avatar_urls.append(results.github.avatar_url)
        if results.github.name:
            known_names.append(results.github.name)
        if results.github.username:
            verified_handles.add(("github", results.github.username.strip().lower()))
        if results.github.twitter_username:
            tw = results.github.twitter_username.strip().lower()
            verified_handles.add(("twitter", tw))
            verified_handles.add(("x", tw))
        if results.github.blog:
            verified_urls.add(_norm_url(results.github.blog))
        known_keywords |= _tokenize_keywords(results.github.bio)
        known_keywords |= _tokenize_keywords(results.github.company)
        known_keywords |= _tokenize_keywords(results.github.location)

    # Collect Keybase ground-truth
    if results.keybase and results.keybase.found:
        if results.keybase.avatar_url:
            seed_avatar_urls.append(results.keybase.avatar_url)
        if results.keybase.full_name:
            known_names.append(results.keybase.full_name)
        known_keywords |= _tokenize_keywords(results.keybase.bio)
        for proof in results.keybase.proofs:
            verified_handles.add((proof.proof_type.strip().lower(), proof.nametag.strip().lower()))
            if proof.service_url:
                verified_urls.add(_norm_url(proof.service_url))

    # Collect PGP & Professional ground-truth
    if results.pgp and results.pgp.found:
        known_names.extend(results.pgp.names)
    if results.professional:
        if results.professional.full_name:
            known_names.append(results.professional.full_name)
        if results.professional.linkedin_url:
            verified_urls.add(_norm_url(results.professional.linkedin_url))
        for su in results.professional.social_urls:
            verified_urls.add(_norm_url(su))
        known_keywords |= _tokenize_keywords(results.professional.current_company)
        known_keywords |= _tokenize_keywords(results.professional.location)

    # Known username pivots
    known_usernames = {
        p.value.strip().lower()
        for p in results.pivots
        if p.pivot_type == "username"
    }
    if search_type == SearchType.USERNAME:
        known_usernames.add(query.strip().lstrip("@").lower())

    # Deduplicate names
    known_names = list(dict.fromkeys(n.strip() for n in known_names if n and len(n.strip()) >= 2))

    # Compute avatar pHashes concurrently
    seed_phashes: list[str] = []
    candidate_phashes: dict[str, str] = {}
    if settings.avatar_match_enabled and IMAGEHASH_AVAILABLE and seed_avatar_urls:
        clean_seeds = [u for u in seed_avatar_urls if not _is_placeholder_avatar_url(u)]
        cand_urls = list(
            dict.fromkeys(
                sp.avatar_url
                for sp in results.social_profiles
                if sp.avatar_url and not _is_placeholder_avatar_url(sp.avatar_url)
            )
        )
        all_urls = list(dict.fromkeys([*clean_seeds, *cand_urls]))
        if all_urls:
            sem = asyncio.Semaphore(8)
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as client:
                hashes = await asyncio.gather(
                    *(_fetch_phash(client, sem, u) for u in all_urls),
                    return_exceptions=True,
                )
            url_to_hash: dict[str, str] = {}
            for u, h in zip(all_urls, hashes):
                if isinstance(h, str) and h:
                    url_to_hash[u] = h
            seed_phashes = [url_to_hash[u] for u in clean_seeds if u in url_to_hash]
            candidate_phashes = {u: url_to_hash[u] for u in cand_urls if u in url_to_hash}

    # Score each SocialProfile
    for sp in results.social_profiles:
        score = 0.0
        reasons: list[str] = []
        has_corroboration = False

        # 1. Verified cross-link (+0.95)
        if _norm_url(sp.url) in verified_urls or (
            sp.platform.strip().lower(),
            sp.username.strip().lower(),
        ) in verified_handles:
            score += 0.95
            reasons.append("Verified cross-link from seed profile")
            has_corroboration = True

        # 2. Perceptual avatar match (+0.35)
        if sp.avatar_url and sp.avatar_url in candidate_phashes and seed_phashes:
            c_hash = candidate_phashes[sp.avatar_url]
            min_dist = min(_phash_distance(c_hash, s_hash) for s_hash in seed_phashes)
            if min_dist <= 10:
                score += 0.35
                reasons.append(f"Avatar perceptual hash match (distance={min_dist})")
                has_corroboration = True

        # 3. Text similarity (+0.25 max)
        text_bonus = 0.0
        if sp.display_name and known_names:
            best_name_ratio = max(_fuzzy_ratio(sp.display_name, kn) for kn in known_names)
            if best_name_ratio >= 80:
                text_bonus += 0.15
                has_corroboration = True
        cand_kw = _tokenize_keywords(sp.bio) | _tokenize_keywords(sp.location)
        if known_keywords and len(cand_kw & known_keywords) >= 2:
            text_bonus += 0.10
            has_corroboration = True
        if text_bonus > 0:
            # Give full 0.25 if name matched strongly and no bio keywords existed, or combined
            if text_bonus == 0.15 and sp.display_name and known_names:
                text_bonus = 0.25
            score += min(0.25, text_bonus)
            reasons.append("Display name/bio matches seed identity")

        # 4. Exact handle match baseline (+0.30)
        uname_low = sp.username.strip().lower()
        if uname_low in known_usernames:
            score += 0.30
            reasons.append("Exact handle match")

        if sp.metadata.get("existence_confirmed") and uname_low in known_usernames:
            score += 0.20
            reasons.append("Public profile URL confirmed")

        # 5. Short / common handle penalty (-0.30)
        if not has_corroboration and (len(uname_low) < 5 or uname_low in _COMMON_HANDLES):
            score -= 0.30
            reasons.append("Short or common handle without corroborating evidence")

        clamped = round(max(0.0, min(1.0, score)), 2)
        sp.confidence_score = clamped
        sp.match_reasons = reasons
        if clamped >= 0.85:
            sp.verification_tier = "VERIFIED"
        elif clamped >= 0.65:
            sp.verification_tier = "HIGH"
        elif clamped >= 0.40:
            sp.verification_tier = "MEDIUM"
        else:
            sp.verification_tier = "UNVERIFIED"

        sp.evidence = [
            Evidence(
                source_module=sp.source,
                source_url=sp.url,
                signal_type=r,
                confidence=clamped,
            )
            for r in reasons
        ]

        if clamped >= 0.75:
            sp.bucket = "verified"
            sp.confidence = ConfidenceLevel.HIGH
        elif clamped >= 0.40:
            sp.bucket = "likely"
            sp.confidence = ConfidenceLevel.MEDIUM
        else:
            sp.bucket = "possible"
            sp.confidence = ConfidenceLevel.LOW

    results.social_profiles.sort(key=lambda p: p.confidence_score, reverse=True)
    results.identity_graph = _build_identity_graph(results, query, search_type)
    results.unified_identity = _build_unified_identity(results)
    return results


def _build_unified_identity(results: OsintResults) -> UnifiedIdentity:
    """Synthesize a single canonical identity view with source attribution."""
    sources: dict[str, list[str]] = {}

    def _add_source(field: str, src: str) -> None:
        lst = sources.setdefault(field, [])
        if src not in lst:
            lst.append(src)

    display_name: Optional[str] = None
    location: Optional[str] = None
    bio: Optional[str] = None
    company: Optional[str] = None

    if results.gravatar and results.gravatar.found:
        if results.gravatar.display_name:
            display_name = display_name or results.gravatar.display_name
            _add_source("display_name", "Gravatar")
        if results.gravatar.location:
            location = location or results.gravatar.location
            _add_source("location", "Gravatar")
        if results.gravatar.about_me:
            bio = bio or results.gravatar.about_me
            _add_source("bio", "Gravatar")

    if results.github and results.github.found:
        if results.github.name:
            display_name = display_name or results.github.name
            _add_source("display_name", "GitHub")
        if results.github.location:
            location = location or results.github.location
            _add_source("location", "GitHub")
        if results.github.bio:
            bio = bio or results.github.bio
            _add_source("bio", "GitHub")
        if results.github.company:
            company = company or results.github.company
            _add_source("company", "GitHub")

    if results.professional:
        if results.professional.full_name:
            display_name = display_name or results.professional.full_name
            _add_source("display_name", results.professional.provider)
        if results.professional.location:
            location = location or results.professional.location
            _add_source("location", results.professional.provider)
        if results.professional.current_company:
            company = company or results.professional.current_company
            _add_source("company", results.professional.provider)

    for sp in results.social_profiles:
        if sp.confidence_score >= 0.40:
            if sp.display_name and not display_name:
                display_name = sp.display_name
            if sp.display_name:
                _add_source("display_name", sp.platform)
            if sp.location:
                location = location or sp.location
                _add_source("location", sp.platform)
            if sp.bio and not bio:
                bio = sp.bio
            if sp.bio:
                _add_source("bio", sp.platform)

    verified_handles = list(
        dict.fromkeys(
            p.value
            for p in results.pivots
            if p.pivot_type == "username" and p.confidence == ConfidenceLevel.HIGH
        )
    )
    emails = list(
        dict.fromkeys(
            [e for e in [results.email] if e]
            + [p.value for p in results.pivots if p.pivot_type == "email"]
        )
    )
    domains = list(
        dict.fromkeys(
            p.value for p in results.pivots if p.pivot_type == "domain"
        )
    )

    return UnifiedIdentity(
        display_name=display_name,
        primary_avatar=results.primary_avatar,
        location=location,
        bio=bio,
        company=company,
        verified_handles=verified_handles,
        emails=emails,
        domains=domains,
        sources=sources,
    )


def _build_identity_graph(
    results: OsintResults,
    query: str,
    search_type: SearchType,
) -> IdentityGraph:
    nodes: dict[str, GraphNode] = {}
    edges: dict[str, GraphEdge] = {}

    def _add_node(node: GraphNode) -> None:
        if node.id not in nodes:
            nodes[node.id] = node

    def _add_edge(src: str, dst: str, rel: str, conf: float) -> None:
        eid = f"edge:{src}->{dst}"
        if eid not in edges:
            edges[eid] = GraphEdge(
                id=eid,
                source=src,
                target=dst,
                relationship=rel,
                confidence=round(conf, 2),
            )

    seed_hash = hashlib.sha256(query.strip().lower().encode()).hexdigest()[:8]
    seed_id = f"seed:{seed_hash}"
    seed_avatar = results.primary_avatar or (
        results.real_photos[0].get("url") if results.real_photos else None
    )
    _add_node(
        GraphNode(
            id=seed_id,
            label=results.target or query,
            node_type="seed",
            confidence=1.0,
            avatar_url=seed_avatar,
            metadata={"target_type": search_type.value},
        )
    )

    pivot_node_by_val: dict[str, str] = {}
    for pv in results.pivots:
        if pv.pivot_type == "social_url":
            continue
        pid = f"pivot:{pv.pivot_type}:{pv.value.lower()}"
        pivot_node_by_val[pv.value.lower()] = pid
        _add_node(
            GraphNode(
                id=pid,
                label=pv.value,
                node_type="pivot",
                confidence=_CONF_SCORE.get(pv.confidence, 0.5),
                metadata={"pivot_type": pv.pivot_type, "source": pv.source, "deep_scanned": pv.deep_scanned},
            )
        )
        _add_edge(seed_id, pid, pv.source, _CONF_SCORE.get(pv.confidence, 0.5))

    for sp in results.social_profiles:
        sid = f"social:{sp.platform.lower()}:{sp.username.lower()}"
        _add_node(
            GraphNode(
                id=sid,
                label=f"{sp.platform} (@{sp.username})",
                node_type="social",
                confidence=sp.confidence_score,
                url=sp.url,
                avatar_url=sp.avatar_url,
                metadata={
                    "bucket": sp.bucket,
                    "match_reasons": sp.match_reasons,
                    "display_name": sp.display_name,
                },
            )
        )
        parent = pivot_node_by_val.get(sp.username.lower(), seed_id)
        _add_edge(parent, sid, sp.bucket, sp.confidence_score)

    if results.professional:
        prof = results.professional
        prof_id = f"prof:{hashlib.sha256((prof.linkedin_url or prof.full_name or 'prof').encode()).hexdigest()[:8]}"
        _add_node(
            GraphNode(
                id=prof_id,
                label=prof.full_name or prof.headline or "Professional Profile",
                node_type="professional",
                confidence=_CONF_SCORE.get(prof.confidence, 0.6),
                url=prof.linkedin_url,
                metadata={"company": prof.current_company, "role": prof.current_role, "provider": prof.provider},
            )
        )
        _add_edge(seed_id, prof_id, "employment", _CONF_SCORE.get(prof.confidence, 0.6))

    if results.public_records:
        for ap in results.public_records.academic_profiles:
            aid = f"acad:{ap.openalex_id.rsplit('/', 1)[-1]}"
            _add_node(
                GraphNode(
                    id=aid,
                    label=f"{ap.display_name} ({ap.works_count} works)",
                    node_type="academic",
                    confidence=_CONF_SCORE.get(ap.confidence, 0.5),
                    url=ap.profile_url,
                    metadata={"h_index": ap.h_index, "cited_by": ap.cited_by_count},
                )
            )
            _add_edge(seed_id, aid, "author", _CONF_SCORE.get(ap.confidence, 0.5))

        for cr in results.public_records.corporate_records[:5]:
            cid = f"corp:{hashlib.sha256(cr.company_name.lower().encode()).hexdigest()[:8]}"
            _add_node(
                GraphNode(
                    id=cid,
                    label=cr.company_name,
                    node_type="corporate",
                    confidence=_CONF_SCORE.get(cr.confidence, 0.3),
                    url=cr.source_url,
                    metadata={"position": cr.position, "jurisdiction": cr.jurisdiction_code},
                )
            )
            _add_edge(seed_id, cid, cr.position or "officer", _CONF_SCORE.get(cr.confidence, 0.3))

    if results.domain and results.domain.domain:
        did = f"domain:{results.domain.domain.lower()}"
        _add_node(
            GraphNode(
                id=did,
                label=results.domain.domain,
                node_type="domain",
                confidence=1.0,
                metadata={"registrar": results.domain.registrar},
            )
        )
        _add_edge(seed_id, did, "domain", 1.0)

    return IdentityGraph(nodes=list(nodes.values()), edges=list(edges.values()))

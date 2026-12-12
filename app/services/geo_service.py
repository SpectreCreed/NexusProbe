"""
Geo & Infrastructure Extraction Service (Phase B).
Combines a built-in offline gazetteer, PII-stripped location normalization,
Supabase/in-memory geocode_cache, optional local MaxMind GeoLite2, and
strictly throttled Nominatim fallback.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app import database
from app.config import settings
from app.models import GeoArc, GeoPoint

_JUNK_LOCATIONS = {
    "remote", "earth", "internet", "localhost", "mars", "n/a", "na", "none",
    "unknown", "worldwide", "global", "anywhere", "everywhere", "home", "the cloud",
}

_STREET_PREFIX_RE = re.compile(r"^\s*\d{1,6}[a-zA-Z]?\s+(?=[A-Za-z])")
_UNIT_RE = re.compile(
    r"\b(?:apt|apartment|suite|ste|unit|floor|fl|bldg|building|po\s*box)\s*[#:\-\w]*",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\S+@\S+\.\S+")

# Compact offline gazetteer (city/region -> (lat, lon, country_code, display_name))
OFFLINE_CITY_COORDS: Dict[str, Tuple[float, float, str, str]] = {
    "san francisco": (37.7749, -122.4194, "US", "San Francisco, US"),
    "new york": (40.7128, -74.0060, "US", "New York, US"),
    "seattle": (47.6062, -122.3321, "US", "Seattle, US"),
    "austin": (30.2672, -97.7431, "US", "Austin, US"),
    "boston": (42.3601, -71.0589, "US", "Boston, US"),
    "los angeles": (34.0522, -118.2437, "US", "Los Angeles, US"),
    "chicago": (41.8781, -87.6298, "US", "Chicago, US"),
    "washington": (38.9072, -77.0369, "US", "Washington, DC, US"),
    "london": (51.5074, -0.1278, "GB", "London, UK"),
    "berlin": (52.5200, 13.4050, "DE", "Berlin, Germany"),
    "munich": (48.1351, 11.5820, "DE", "Munich, Germany"),
    "paris": (48.8566, 2.3522, "FR", "Paris, France"),
    "amsterdam": (52.3676, 4.9041, "NL", "Amsterdam, Netherlands"),
    "zurich": (47.3769, 8.5417, "CH", "Zurich, Switzerland"),
    "tokyo": (35.6762, 139.6503, "JP", "Tokyo, Japan"),
    "singapore": (1.3521, 103.8198, "SG", "Singapore"),
    "sydney": (-33.8688, 151.2093, "AU", "Sydney, Australia"),
    "toronto": (43.6532, -79.3832, "CA", "Toronto, Canada"),
    "vancouver": (49.2827, -123.1207, "CA", "Vancouver, Canada"),
    "bengaluru": (12.9716, 77.5946, "IN", "Bengaluru, India"),
    "bangalore": (12.9716, 77.5946, "IN", "Bengaluru, India"),
    "mumbai": (19.0760, 72.8777, "IN", "Mumbai, India"),
    "delhi": (28.6139, 77.2090, "IN", "New Delhi, India"),
    "dubai": (25.2048, 55.2708, "AE", "Dubai, UAE"),
    "dublin": (53.3498, -6.2603, "IE", "Dublin, Ireland"),
    "stockholm": (59.3293, 18.0686, "SE", "Stockholm, Sweden"),
    "seoul": (37.5665, 126.9780, "KR", "Seoul, South Korea"),
    "sao paulo": (-23.5505, -46.6333, "BR", "São Paulo, Brazil"),
    "tel aviv": (32.0853, 34.7818, "IL", "Tel Aviv, Israel"),
}

OFFLINE_COUNTRY_COORDS: Dict[str, Tuple[float, float, str, str]] = {
    "us": (39.8283, -98.5795, "US", "United States"),
    "usa": (39.8283, -98.5795, "US", "United States"),
    "united states": (39.8283, -98.5795, "US", "United States"),
    "uk": (55.3781, -3.4360, "GB", "United Kingdom"),
    "gb": (55.3781, -3.4360, "GB", "United Kingdom"),
    "united kingdom": (55.3781, -3.4360, "GB", "United Kingdom"),
    "de": (51.1657, 10.4515, "DE", "Germany"),
    "germany": (51.1657, 10.4515, "DE", "Germany"),
    "fr": (46.2276, 2.2137, "FR", "France"),
    "france": (46.2276, 2.2137, "FR", "France"),
    "ca": (56.1304, -106.3468, "CA", "Canada"),
    "canada": (56.1304, -106.3468, "CA", "Canada"),
    "in": (20.5937, 78.9629, "IN", "India"),
    "india": (20.5937, 78.9629, "IN", "India"),
    "au": (-25.2744, 133.7751, "AU", "Australia"),
    "australia": (-25.2744, 133.7751, "AU", "Australia"),
    "jp": (36.2048, 138.2529, "JP", "Japan"),
    "japan": (36.2048, 138.2529, "JP", "Japan"),
    "nl": (52.1326, 5.2913, "NL", "Netherlands"),
    "netherlands": (52.1326, 5.2913, "NL", "Netherlands"),
    "ch": (46.8182, 8.2275, "CH", "Switzerland"),
    "switzerland": (46.8182, 8.2275, "CH", "Switzerland"),
    "sg": (1.3521, 103.8198, "SG", "Singapore"),
    "br": (-14.2350, -51.9253, "BR", "Brazil"),
    "brazil": (-14.2350, -51.9253, "BR", "Brazil"),
    "ie": (53.4129, -8.2439, "IE", "Ireland"),
    "se": (60.1282, 18.6435, "SE", "Sweden"),
    "il": (31.0461, 34.8516, "IL", "Israel"),
    "kr": (35.9078, 127.7669, "KR", "South Korea"),
    "ae": (23.4241, 53.8478, "AE", "United Arab Emirates"),
}

PHONE_COUNTRY_PREFIXES: List[Tuple[str, str]] = [
    ("+1", "US"), ("+44", "GB"), ("+49", "DE"), ("+33", "FR"),
    ("+91", "IN"), ("+81", "JP"), ("+61", "AU"), ("+65", "SG"),
    ("+31", "NL"), ("+41", "CH"), ("+46", "SE"), ("+353", "IE"),
    ("+82", "KR"), ("+55", "BR"), ("+971", "AE"), ("+972", "IL"),
]

_nominatim_lock = asyncio.Lock()
_last_nominatim_ts = 0.0


def sanitize_location_query(raw: Optional[str]) -> Optional[str]:
    """Strip street numbers, unit/suite tokens, and emails before any lookup."""
    if not raw:
        return None
    cleaned = _EMAIL_RE.sub("", str(raw)).strip()
    cleaned = _UNIT_RE.sub("", cleaned)
    cleaned = _STREET_PREFIX_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;-")
    if len(cleaned) < 2 or cleaned.lower() in _JUNK_LOCATIONS:
        return None
    return cleaned[:100]


def _match_offline_gazetteer(cleaned: str) -> Optional[Tuple[float, float, str, str, str]]:
    low = cleaned.lower()
    for city_key, coords in OFFLINE_CITY_COORDS.items():
        if city_key in low:
            return (*coords, "city")
    for token in [t.strip() for t in re.split(r"[,/|]", low) if t.strip()]:
        if token in OFFLINE_COUNTRY_COORDS:
            return (*OFFLINE_COUNTRY_COORDS[token], "country")
    if low in OFFLINE_COUNTRY_COORDS:
        return (*OFFLINE_COUNTRY_COORDS[low], "country")
    return None


async def resolve_location(
    raw: Optional[str],
    *,
    allow_network: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    cleaned = sanitize_location_query(raw)
    if not cleaned:
        return None

    query_key = cleaned.lower()
    cached = database.get_geocode_cache(query_key)
    if cached:
        return cached

    offline = _match_offline_gazetteer(cleaned)
    if offline:
        lat, lon, cc, display, precision = offline
        entry = {
            "query_key": query_key,
            "display_name": display,
            "latitude": lat,
            "longitude": lon,
            "country_code": cc,
            "precision": precision,
            "provider": "offline",
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        }
        return database.set_geocode_cache(entry)

    use_net = settings.enable_nominatim_geocode if allow_network is None else allow_network
    if not use_net:
        return None

    global _last_nominatim_ts
    async with _nominatim_lock:
        elapsed = time.monotonic() - _last_nominatim_ts
        if elapsed < 1.1:
            await asyncio.sleep(1.1 - elapsed)
        _last_nominatim_ts = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": cleaned, "format": "json", "limit": 1},
                    headers={"User-Agent": "NexusProbe-OSINT/1.0"},
                )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and data:
                    hit = data[0]
                    entry = {
                        "query_key": query_key,
                        "display_name": str(hit.get("display_name") or cleaned)[:140],
                        "latitude": float(hit["lat"]),
                        "longitude": float(hit["lon"]),
                        "country_code": None,
                        "precision": "city",
                        "provider": "nominatim",
                        "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
                    }
                    return database.set_geocode_cache(entry)
        except Exception:
            return None
    return None


def _resolve_ip_local(ip_str: str) -> Optional[Dict[str, Any]]:
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        if not ip_obj.is_global:
            return None
    except ValueError:
        return None

    mmdb = settings.geoip_mmdb_path
    if mmdb and os.path.exists(mmdb):
        try:
            import geoip2.database

            with geoip2.database.Reader(mmdb) as reader:
                res = reader.city(ip_str)
                if res.location.latitude is not None and res.location.longitude is not None:
                    return {
                        "display_name": f"{res.city.name or ''}, {res.country.iso_code or ''}".strip(", "),
                        "latitude": float(res.location.latitude),
                        "longitude": float(res.location.longitude),
                        "country_code": res.country.iso_code,
                        "city": res.city.name,
                        "precision": "city" if res.city.name else "country",
                    }
        except Exception:
            pass
    return None


def _point_id(search_id: str, category: str, label: str, lat: float, lon: float) -> str:
    return hashlib.sha1(
        f"{search_id}:{category}:{label}:{lat:.3f}:{lon:.3f}".encode("utf-8")
    ).hexdigest()[:16]


async def extract_search_geo(search_record: Dict[str, Any]) -> Dict[str, Any]:
    """Extract GeoPoints and GeoArcs from a single search record."""
    search_id = str(search_record.get("id") or "")
    results = search_record.get("results") or {}
    points: List[Dict[str, Any]] = []
    arcs: List[Dict[str, Any]] = []
    live_lookups = 0

    async def _add_location(
        raw_loc: Optional[str],
        *,
        label: str,
        category: str,
        source_module: str,
        confidence: float = 0.7,
        entity_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        nonlocal live_lookups
        allow_net = settings.enable_nominatim_geocode and live_lookups < 8
        geo = await resolve_location(raw_loc, allow_network=allow_net)
        if not geo:
            return None
        if geo.get("provider") == "nominatim":
            live_lookups += 1
        pid = _point_id(search_id, category, label, geo["latitude"], geo["longitude"])
        pt = GeoPoint(
            id=pid,
            label=label,
            category=category,  # type: ignore[arg-type]
            latitude=geo["latitude"],
            longitude=geo["longitude"],
            country_code=geo.get("country_code"),
            city=geo.get("display_name"),
            precision=geo.get("precision", "city"),
            confidence=confidence,
            source_module=source_module,
            entity_id=entity_id,
            search_id=search_id,
        ).model_dump(mode="json")
        points.append(pt)
        return pt

    # 1. GitHub profile location
    gh = results.get("github") or {}
    profile_pt = None
    if isinstance(gh, dict) and gh.get("found") and gh.get("location"):
        profile_pt = await _add_location(
            gh.get("location"),
            label=f"GitHub: @{gh.get('username') or 'user'}",
            category="profile_location",
            source_module="github",
            confidence=0.75,
        )

    # 2. Domain / WHOIS / IP infrastructure
    domain = results.get("domain") or {}
    infra_pts: List[Dict[str, Any]] = []
    if isinstance(domain, dict) and domain.get("domain"):
        dom_name = domain["domain"]
        reg_country = domain.get("registrant_country") or domain.get("country")
        if reg_country:
            reg_pt = await _add_location(
                reg_country,
                label=f"Registrant: {dom_name}",
                category="domain_registrant",
                source_module="domain_service",
                confidence=0.65,
            )
            if reg_pt:
                infra_pts.append(reg_pt)

        for ip_addr in (domain.get("ip_addresses") or [])[:5]:
            local_geo = _resolve_ip_local(str(ip_addr))
            if local_geo:
                pid = _point_id(search_id, "ip_infra", str(ip_addr), local_geo["latitude"], local_geo["longitude"])
                pt = GeoPoint(
                    id=pid,
                    label=f"IP: {ip_addr} ({dom_name})",
                    category="ip_infra",
                    latitude=local_geo["latitude"],
                    longitude=local_geo["longitude"],
                    country_code=local_geo.get("country_code"),
                    city=local_geo.get("city") or local_geo.get("display_name"),
                    precision=local_geo.get("precision", "city"),
                    confidence=0.8,
                    source_module="domain_service",
                    search_id=search_id,
                ).model_dump(mode="json")
                points.append(pt)
                infra_pts.append(pt)

    # 3. Phone region
    phone = results.get("phone") or {}
    if isinstance(phone, dict) and (phone.get("country") or phone.get("country_code") or phone.get("e164")):
        loc_hint = phone.get("country") or phone.get("country_code")
        if not loc_hint and phone.get("e164"):
            e164 = str(phone["e164"])
            for prefix, cc in PHONE_COUNTRY_PREFIXES:
                if e164.startswith(prefix):
                    loc_hint = cc
                    break
        if loc_hint:
            await _add_location(
                loc_hint,
                label=f"Phone Region: {phone.get('e164') or loc_hint}",
                category="phone_region",
                source_module="phone_service",
                confidence=0.7,
            )

    # 4. Corporate / SEC addresses
    pr = results.get("public_records") or {}
    if isinstance(pr, dict):
        for cr in (pr.get("corporate_records") or [])[:5]:
            if isinstance(cr, dict):
                addr = cr.get("registered_address") or cr.get("jurisdiction")
                if addr:
                    await _add_location(
                        addr,
                        label=f"Corp: {cr.get('company_name') or 'Company'}",
                        category="corporate_hq",
                        source_module="opencorporates",
                        confidence=0.75,
                    )

    if profile_pt and infra_pts:
        for ip_pt in infra_pts[:3]:
            if ip_pt["id"] != profile_pt["id"]:
                arcs.append(
                    GeoArc(
                        id=f"arc_{profile_pt['id']}_{ip_pt['id']}",
                        source_point_id=profile_pt["id"],
                        target_point_id=ip_pt["id"],
                        relationship="associated_infra",
                        confidence=0.6,
                    ).model_dump(mode="json")
                )

    # Deduplicate points by id
    unique_pts = {p["id"]: p for p in points}
    pts_list = list(unique_pts.values())
    return {"points": pts_list, "arcs": arcs, "stats": summarize_geo(pts_list)}


def summarize_geo(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    countries = sorted({p["country_code"] for p in points if p.get("country_code")})
    by_cat: Dict[str, int] = {}
    for p in points:
        by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
    return {
        "total_points": len(points),
        "countries": countries,
        "by_category": by_cat,
    }


async def merge_case_geo(search_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    merged_pts: Dict[str, Dict[str, Any]] = {}
    merged_arcs: Dict[str, Dict[str, Any]] = {}
    for rec in search_records:
        sid = str(rec.get("id") or "")
        geo = await extract_search_geo(rec)
        for pt in geo["points"]:
            key = f"{pt['category']}:{round(pt['latitude'], 2)}:{round(pt['longitude'], 2)}:{pt['label'].lower()}"
            existing = merged_pts.get(key)
            if existing:
                existing["confidence"] = min(0.99, round(max(existing["confidence"], pt["confidence"]) + 0.05, 2))
                sids = set(existing.get("metadata", {}).get("search_ids", []))
                sids.add(sid)
                existing.setdefault("metadata", {})["search_ids"] = sorted(sids)
            else:
                pt.setdefault("metadata", {})["search_ids"] = [sid]
                merged_pts[key] = pt
        for arc in geo["arcs"]:
            merged_arcs[arc["id"]] = arc
    pts_list = list(merged_pts.values())
    return {
        "points": pts_list,
        "arcs": list(merged_arcs.values()),
        "stats": summarize_geo(pts_list),
    }

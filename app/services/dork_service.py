"""
Dork Service — upgraded SERP search engine with Brave Search API & Serper.dev
support and automatic fallback to Mojeek HTML scraping.
Supports email, full_name (LinkedIn /in/ + web mentions), and username queries.
"""
from __future__ import annotations

import asyncio
import re
from typing import List, Optional
from urllib.parse import quote_plus

import httpx

from app.config import settings
from app.models import DorkResult, PhoneResult
from app.services.cache import cached_call

_MOJEEK_URL = "https://www.mojeek.com/search?q={query}"
_BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
_SERPAPI_URL = "https://serpapi.com/search.json"
_SERPER_URL = "https://google.serper.dev/search"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_FREEMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
}

_HREF_RE = re.compile(r'href="([^"]+)"')
_TITLE_RE = re.compile(r"<h2>(.*?)</h2>", re.DOTALL)
_SNIPPET_RE = re.compile(r'<p class="s">(.*?)</p>', re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_tags(raw: str) -> str:
    text = _TAG_RE.sub("", raw)
    text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&#8216;", "'")
    text = text.replace("&#8217;", "'").replace("&#8220;", '"').replace("&#8221;", '"')
    return text.strip()


def _parse_mojeek_results(html: str, query: str, source: str) -> List[DorkResult]:
    results: List[DorkResult] = []
    chunks = html.split('<li class="r')
    for chunk in chunks[1:]:
        href_match = _HREF_RE.search(chunk)
        if not href_match:
            continue
        url = href_match.group(1)
        if url.startswith("/") or "mojeek.com" in url:
            continue

        title_match = _TITLE_RE.search(chunk)
        title = _strip_tags(title_match.group(1)) if title_match else "Search Result"
        snippet_match = _SNIPPET_RE.search(chunk)
        snippet = _strip_tags(snippet_match.group(1)) if snippet_match else None

        results.append(
            DorkResult(
                query=query,
                title=title,
                url=url,
                snippet=snippet,
                source=source,
            )
        )
    return results[:5]


async def _search_brave(
    client: httpx.AsyncClient,
    query: str,
    source: str,
) -> Optional[List[DorkResult]]:
    api_key = settings.brave_search_api_key
    if not api_key:
        return None
    try:
        resp = await client.get(
            _BRAVE_URL,
            params={"q": query, "count": 5},
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": api_key.strip(),
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            print(f"[Dork/Brave] HTTP {resp.status_code} for '{query}'")
            return None
        items = ((resp.json() or {}).get("web") or {}).get("results") or []
        return [
            DorkResult(
                query=query,
                title=item.get("title") or "Search Result",
                url=item["url"],
                snippet=item.get("description"),
                source=source,
            )
            for item in items[:5]
            if item.get("url")
        ]
    except Exception as exc:
        print(f"[Dork/Brave] Error for '{query}': {exc}")
        return None


async def _search_serpapi(
    client: httpx.AsyncClient,
    query: str,
    source: str,
    api_key: Optional[str] = None,
) -> Optional[List[DorkResult]]:
    key = (api_key or settings.serpapi_api_key or "").strip()
    if not key:
        return None
    try:
        resp = await client.get(
            _SERPAPI_URL,
            params={"engine": "google", "q": query, "num": 5, "api_key": key},
            timeout=15.0,
        )
        if resp.status_code != 200:
            print(f"[Dork/SerpAPI] HTTP {resp.status_code} for '{query}'")
            return None
        organic = (resp.json() or {}).get("organic_results") or []
        return [
            DorkResult(
                query=query,
                title=item.get("title") or "Search Result",
                url=item["link"],
                snippet=item.get("snippet"),
                source=source,
            )
            for item in organic[:5]
            if item.get("link")
        ]
    except Exception as exc:
        print(f"[Dork/SerpAPI] Error for '{query}': {exc}")
        return None


async def _search_serper(
    client: httpx.AsyncClient,
    query: str,
    source: str,
) -> Optional[List[DorkResult]]:
    api_key = settings.serper_api_key
    if not api_key:
        return None
    key = api_key.strip()
    # SerpAPI keys are 64-char hex strings; route directly to SerpAPI if placed in SERPER_API_KEY
    if len(key) == 64:
        return await _search_serpapi(client, query, source, api_key=key)
    try:
        resp = await client.post(
            _SERPER_URL,
            json={"q": query, "num": 5},
            headers={
                "X-API-KEY": key,
                "Content-Type": "application/json",
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            print(f"[Dork/Serper] HTTP {resp.status_code} for '{query}'")
            return None
        organic = (resp.json() or {}).get("organic") or []
        return [
            DorkResult(
                query=query,
                title=item.get("title") or "Search Result",
                url=item["link"],
                snippet=item.get("snippet"),
                source=source,
            )
            for item in organic[:5]
            if item.get("link")
        ]
    except Exception as exc:
        print(f"[Dork/Serper] Error for '{query}': {exc}")
        return None


async def _search_mojeek(
    client: httpx.AsyncClient,
    query: str,
    source: str,
) -> List[DorkResult]:
    url = _MOJEEK_URL.format(query=quote_plus(query))
    try:
        resp = await client.get(url, headers=_HEADERS, timeout=12.0, follow_redirects=True)
        if resp.status_code == 200:
            return _parse_mojeek_results(resp.text, query, source)
    except Exception as exc:
        print(f"[Dork/Mojeek] Error for '{query}': {exc}")
    return []


async def _run_single_query(
    client: httpx.AsyncClient,
    query: str,
    source: str,
) -> List[DorkResult]:
    """Execute a dork query with priority: Brave -> SerpAPI -> Serper -> Mojeek fallback."""
    if settings.brave_search_api_key:
        brave_res = await _search_brave(client, query, source)
        if brave_res is not None:
            return brave_res

    if settings.serpapi_api_key:
        serpapi_res = await _search_serpapi(client, query, source)
        if serpapi_res is not None:
            return serpapi_res

    if settings.serper_api_key:
        serper_res = await _search_serper(client, query, source)
        if serper_res is not None:
            return serper_res

    return await _search_mojeek(client, query, source)


def generate_phone_dorks(phone: PhoneResult) -> list[tuple[str, str]]:
    """Build multi-format phone dorks (E.164, national, digits-only)."""
    variants: list[str] = []
    if phone.e164:
        variants.append(phone.e164)
    if phone.national and phone.national not in variants:
        variants.append(phone.national)
    digits = "".join(ch for ch in (phone.e164 or phone.raw) if ch.isdigit())
    if len(digits) >= 7 and digits not in variants:
        variants.append(digits)
    if not variants:
        return []
    or_expr = " OR ".join(f'"{v}"' for v in variants[:3])
    return [
        (or_expr, "general"),
        (f"({or_expr}) (site:linkedin.com OR site:facebook.com)", "social"),
        (f"({or_expr}) (filetype:pdf OR filetype:xlsx)", "documents"),
        (f"({or_expr}) (site:pastebin.com OR site:github.com)", "pastebin"),
    ]


def generate_domain_dorks(domain: str) -> list[tuple[str, str]]:
    """Build domain-first OSINT dorks (subdomains, docs, GitHub, admin surfaces)."""
    d = domain.strip().lower()
    if not d:
        return []
    return [
        (f"site:*.{d} -www", "subdomains"),
        (f"site:{d} (filetype:pdf OR filetype:docx)", "documents"),
        (f'"{d}" site:github.com', "github"),
        (f"site:{d} (inurl:admin OR inurl:login)", "surface"),
    ]


def _build_queries(
    email: Optional[str] = None,
    full_name: Optional[str] = None,
    username: Optional[str] = None,
    domain: Optional[str] = None,
    phone: Optional[PhoneResult] = None,
    domain_scan: bool = False,
) -> list[tuple[str, str]]:
    """Build up to 7 targeted dork queries from available pivots."""
    queries: list[tuple[str, str]] = []
    seen_q: set[str] = set()

    def _add(q: str, src: str) -> None:
        if q not in seen_q and len(queries) < 7:
            seen_q.add(q)
            queries.append((q, src))

    if phone is not None:
        for q, src in generate_phone_dorks(phone):
            _add(q, src)

    if domain_scan and domain:
        for q, src in generate_domain_dorks(domain):
            _add(q, src)

    if email:
        _add(f'"{email}"', "general")
        _add(f'site:linkedin.com "{email}"', "linkedin")
        _add(f'site:pastebin.com "{email}"', "pastebin")

    if full_name:
        _add(f'site:linkedin.com/in/ "{full_name}"', "linkedin")
        if domain and domain.lower() not in _FREEMAIL_DOMAINS:
            _add(f'"{full_name}" "{domain}"', "general")
        _add(f'"{full_name}" (github OR twitter OR medium OR substack)', "social")

    if username:
        _add(
            f'"{username}" (site:x.com OR site:twitter.com OR site:instagram.com OR site:linkedin.com/in/)',
            "social",
        )

    if email and len(queries) < 7:
        _add(f'site:github.com "{email}"', "github")
        _add(f'site:reddit.com "{email}"', "reddit")

    return queries


async def fetch_dork_results(
    email: Optional[str] = None,
    full_name: Optional[str] = None,
    username: Optional[str] = None,
    domain: Optional[str] = None,
    phone: Optional[PhoneResult] = None,
    domain_scan: bool = False,
) -> List[DorkResult]:
    """
    Run targeted SERP dork queries for any combination of email, full_name,
    username, domain, and phone. Deduplicates results by URL and caches hits.
    """
    queries = _build_queries(
        email=email,
        full_name=full_name,
        username=username,
        domain=domain,
        phone=phone,
        domain_scan=domain_scan,
    )
    if not queries:
        return []

    cache_target = "|".join(q for q, _ in queries)

    async def _execute() -> List[DorkResult]:
        all_results: List[DorkResult] = []
        seen_urls: set[str] = set()
        using_paid_api = bool(
            settings.brave_search_api_key or settings.serpapi_api_key or settings.serper_api_key
        )

        async with httpx.AsyncClient() as client:
            for query, source in queries:
                results = await _run_single_query(client, query, source)
                for r in results:
                    if r.url not in seen_urls:
                        seen_urls.add(r.url)
                        all_results.append(r)
                await asyncio.sleep(0.15 if using_paid_api else 0.5)
        return all_results

    return await cached_call(
        "dork",
        cache_target,
        _execute,
        serialize=lambda items: [i.model_dump(mode="json") for i in items],
        deserialize=lambda raw: [DorkResult.model_validate(i) for i in raw],
        should_cache=lambda items: len(items) > 0,
    )

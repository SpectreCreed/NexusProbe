from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Supabase
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_service_role_key: str = ""


    # App
    app_secret_key: str = "change-me-in-production"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # GitHub (optional - raises rate limit from 60 to 5000 req/hr)
    github_token: Optional[str] = None
    github_access_token: Optional[str] = None
    gh_token: Optional[str] = None

    # SERP APIs (optional - priority: Brave -> SerpAPI -> Serper -> Mojeek fallback)
    brave_search_api_key: Optional[str] = None
    serpapi_api_key: Optional[str] = None
    serper_api_key: Optional[str] = None
    osint_http_timeout: float = 8.0

    # Proxy (optional for scraping)
    http_proxy: Optional[str] = None

    # Maigret & SSE Streaming (Phase 2)
    maigret_enabled: bool = True
    maigret_top_sites: int = 150
    maigret_batch_size: int = 50
    maigret_timeout: int = 15
    maigret_excluded_tags: List[str] = ["nsfw", "dating"]
    maigret_max_auto_handles: int = 2
    sse_heartbeat_seconds: int = 15
    sse_channel_ttl_seconds: int = 600

    # Professional enrichment waterfall (Phase 3)
    enrichment_waterfall: str = "serp_linkedin,hunter,pdl,apollo"
    hunter_api_key: Optional[str] = None
    pdl_api_key: Optional[str] = None
    apollo_api_key: Optional[str] = None
    apollo_reveal_personal_emails: bool = False

    # Public records & archives (Phase 3)
    opencorporates_api_token: Optional[str] = None
    sec_edgar_user_agent: str = "NexusProbe/1.0 (osint-research@localhost)"
    openalex_mailto: Optional[str] = None
    public_records_timeout_s: float = 15.0
    wayback_timeout_s: float = 25.0

    # Caching, Rate Limiting & Entity Resolution (Phase 4)
    redis_url: Optional[str] = None
    cache_ttl_seconds: int = 86400
    rate_limit_per_minute: int = 20
    avatar_match_enabled: bool = True

    # Frontend consolidation & legacy Jinja2 flag (Phase A)
    enable_legacy_templates: bool = True
    frontend_url: str = "http://localhost:3000"

    # Geo & Spatio-Temporal Viz (Phase B)
    enable_nominatim_geocode: bool = True
    geoip_mmdb_path: Optional[str] = None

    # Privacy, Compliance, Share Links & Report Builder (Phase C)
    optout_pepper: str = ""
    optout_challenge_ttl_minutes: int = 30
    turnstile_secret_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "no-reply@nexusprobe.local"
    public_app_url: str = "http://localhost:3000"
    enable_weasyprint: bool = False

    @property
    def effective_optout_pepper(self) -> str:
        return self.optout_pepper.strip() or self.app_secret_key

    # Phase D: Vault, Watchlists, Alerts & Developer Platform
    nexus_vault_key: Optional[str] = None
    watchlist_max_per_user: int = 25
    watchlist_max_consecutive_failures: int = 5
    watchlist_jitter_max_seconds: int = 900
    watchlist_cron_batch_size: int = 25
    watchlist_concurrency: int = 3
    alert_max_retries: int = 3
    alert_http_timeout_seconds: float = 10.0
    alert_allow_http_in_dev: bool = False
    smtp_use_tls: bool = True
    api_key_max_per_user: int = 10
    api_key_env_prefix: str = "nxp_live_"
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None

    # CORS (comma-separated origins)
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


    @property
    def has_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)



    @property
    def github_auth_token(self) -> Optional[str]:
        """Return the first configured GitHub token env var."""
        for token in (self.github_token, self.github_access_token, self.gh_token):
            if token and token.strip():
                return token.strip()
        return None

    @property
    def has_github(self) -> bool:
        return bool(self.github_auth_token)

    @property
    def enrichment_provider_order(self) -> List[str]:
        return [p.strip().lower() for p in self.enrichment_waterfall.split(",") if p.strip()]


settings = Settings()

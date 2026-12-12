from __future__ import annotations
from enum import Enum
import re
from typing import Optional, List, Any, Dict, Literal
from pydantic import BaseModel, EmailStr, Field, model_validator
from datetime import datetime


class SearchType(str, Enum):
    EMAIL = "email"
    USERNAME = "username"
    NAME = "name"
    DOMAIN = "domain"
    PHONE = "phone"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
_PHONE_CANDIDATE_RE = re.compile(r"^[\+\d][\d\s\-\(\)\.]{6,}$")


class SearchCreate(BaseModel):
    email: Optional[EmailStr] = None
    query: Optional[str] = None
    target_type: Optional[SearchType] = None
    force_refresh: bool = False

    @model_validator(mode="after")
    def _normalize_target(self) -> "SearchCreate":
        if self.email and not self.query:
            self.query = str(self.email).strip().lower()
            self.target_type = SearchType.EMAIL
            return self

        raw = (self.query or "").strip()
        if not raw:
            raise ValueError("Search query or email is required.")

        if self.target_type is None:
            if _EMAIL_RE.match(raw):
                self.target_type = SearchType.EMAIL
            elif _PHONE_CANDIDATE_RE.match(raw):
                self.target_type = SearchType.PHONE
            elif raw.startswith("@") or " " not in raw:
                self.target_type = SearchType.USERNAME
            else:
                self.target_type = SearchType.NAME

        if self.target_type == SearchType.EMAIL:
            normalized = raw.lower()
            if not _EMAIL_RE.match(normalized):
                raise ValueError(f"'{raw}' is not a valid email address.")
            self.query = normalized
            self.email = normalized
        elif self.target_type == SearchType.USERNAME:
            cleaned = raw.lstrip("@").strip()
            if len(cleaned) < 2 or " " in cleaned:
                raise ValueError("Username must be at least 2 characters without spaces.")
            self.query = cleaned
        elif self.target_type == SearchType.PHONE:
            if not _PHONE_CANDIDATE_RE.match(raw):
                raise ValueError(f"'{raw}' is not a valid phone number.")
            self.query = raw
        elif self.target_type == SearchType.DOMAIN:
            cleaned_dom = raw.lower().removeprefix("https://").removeprefix("http://").split("/", 1)[0].strip()
            if "." not in cleaned_dom or " " in cleaned_dom:
                raise ValueError(f"'{raw}' is not a valid domain.")
            self.query = cleaned_dom
        else:
            if len(raw) < 2:
                raise ValueError("Search query must be at least 2 characters.")
            self.query = raw
        return self


class BreachEntry(BaseModel):
    name: str
    domain: Optional[str] = None
    breach_date: Optional[str] = None
    added_date: Optional[str] = None
    pwn_count: Optional[int] = None
    description: Optional[str] = None
    data_classes: Optional[List[str]] = []
    is_verified: bool = False
    is_sensitive: bool = False


class AccountEntry(BaseModel):
    service: str
    exists: bool
    url: Optional[str] = None
    category: Optional[str] = "other"
    # Rich fields — populated by enrichment services where available
    username: Optional[str] = None
    display_name: Optional[str] = None
    avatar_url: Optional[str] = None
    followers: Optional[int] = None
    following: Optional[int] = None
    location: Optional[str] = None
    bio: Optional[str] = None
    joined_at: Optional[str] = None
    confidence: Optional[ConfidenceLevel] = None
    extra: Optional[Dict[str, Any]] = Field(default_factory=dict)


class DomainContact(BaseModel):
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    confidence: Optional[int] = None
    linkedin: Optional[str] = None


class PhoneResult(BaseModel):
    raw: str
    e164: Optional[str] = None
    national: Optional[str] = None
    country_code: Optional[int] = None
    region: Optional[str] = None
    carrier: Optional[str] = None
    line_type: Optional[str] = None
    timezones: List[str] = Field(default_factory=list)
    valid: bool = False


class DomainResult(BaseModel):
    domain: str
    registrar: Optional[str] = None
    creation_date: Optional[str] = None
    expiration_date: Optional[str] = None
    mx_records: Optional[List[str]] = []
    spf_record: Optional[str] = None
    dmarc_record: Optional[str] = None
    nameservers: Optional[List[str]] = []
    subdomains: Optional[List[str]] = []  # Phase 2: crt.sh subdomain enumeration
    organization: Optional[str] = None
    email_pattern: Optional[str] = None
    contacts: List[DomainContact] = Field(default_factory=list)


class GravatarAccount(BaseModel):
    shortname: str
    domain: Optional[str] = None
    username: Optional[str] = None
    url: Optional[str] = None
    verified: bool = True


class GravatarResult(BaseModel):
    found: bool = False
    avatar_url: Optional[str] = None
    display_name: Optional[str] = None
    profile_url: Optional[str] = None
    has_custom_avatar: bool = False  # True only if a real (non-default) photo exists
    preferred_username: Optional[str] = None
    about_me: Optional[str] = None
    location: Optional[str] = None
    urls: List[Dict[str, str]] = Field(default_factory=list)
    accounts: List[GravatarAccount] = Field(default_factory=list)


class GitHubProfile(BaseModel):
    """GitHub user profile fetched via GitHub API."""
    found: bool = False
    username: Optional[str] = None
    name: Optional[str] = None
    avatar_url: Optional[str] = None
    html_url: Optional[str] = None
    bio: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    blog: Optional[str] = None
    twitter_username: Optional[str] = None
    followers: Optional[int] = None
    following: Optional[int] = None
    public_repos: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    top_repos: Optional[List[Dict[str, Any]]] = Field(default_factory=list)
    commit_emails: List[str] = Field(default_factory=list)
    commit_names: List[str] = Field(default_factory=list)


class PgpResult(BaseModel):
    found: bool = False
    fingerprint: Optional[str] = None
    uids: List[str] = Field(default_factory=list)
    names: List[str] = Field(default_factory=list)
    emails: List[str] = Field(default_factory=list)
    key_url: Optional[str] = None


class KeybaseProof(BaseModel):
    proof_type: str
    nametag: str
    service_url: Optional[str] = None
    state: Optional[int] = None


class KeybaseResult(BaseModel):
    found: bool = False
    username: Optional[str] = None
    full_name: Optional[str] = None
    bio: Optional[str] = None
    location: Optional[str] = None
    avatar_url: Optional[str] = None
    profile_url: Optional[str] = None
    proofs: List[KeybaseProof] = Field(default_factory=list)


class DiscoveredPivot(BaseModel):
    pivot_type: Literal["username", "name", "email", "domain", "social_url"]
    value: str
    source: str
    confidence: ConfidenceLevel
    deep_scanned: bool = False


class SocialProfile(BaseModel):
    platform: str
    username: str
    url: str
    display_name: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    followers: Optional[int] = None
    location: Optional[str] = None
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM
    source_pivot: Optional[str] = None
    source: str = "social_service"
    tags: List[str] = Field(default_factory=list)
    extracted_fields: Dict[str, str] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    confidence_score: float = 0.0
    match_reasons: List[str] = Field(default_factory=list)
    bucket: Literal["verified", "likely", "possible"] = "possible"
    verification_tier: Optional[Literal["VERIFIED", "HIGH", "MEDIUM", "UNVERIFIED"]] = None
    evidence: List["Evidence"] = Field(default_factory=list)


class Evidence(BaseModel):
    source_module: str
    source_url: Optional[str] = None
    signal_type: str
    confidence: float = 0.5
    observed_at: Optional[str] = None


class ModuleStatus(BaseModel):
    module: str
    wave: int
    state: Literal["ok", "partial", "rate_limited", "timeout", "error", "skipped"] = "ok"
    items_found: int = 0
    duration_ms: int = 0
    detail: Optional[str] = None


class UnifiedIdentity(BaseModel):
    display_name: Optional[str] = None
    primary_avatar: Optional[str] = None
    location: Optional[str] = None
    bio: Optional[str] = None
    company: Optional[str] = None
    verified_handles: List[str] = Field(default_factory=list)
    emails: List[str] = Field(default_factory=list)
    domains: List[str] = Field(default_factory=list)
    sources: Dict[str, List[str]] = Field(default_factory=dict)


class GraphNode(BaseModel):
    id: str
    label: str
    node_type: Literal[
        "seed",
        "pivot",
        "social",
        "professional",
        "academic",
        "corporate",
        "domain",
    ]
    confidence: float = 1.0
    url: Optional[str] = None
    avatar_url: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relationship: str
    confidence: float = 1.0


class IdentityGraph(BaseModel):
    nodes: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)


class OptOutRequest(BaseModel):
    target: str = Field(..., min_length=2, max_length=320)
    reason: Optional[str] = Field(default=None, max_length=256)


class OptOutResponse(BaseModel):
    status: Literal["opted_out", "removed"]
    target_hash: str


SearchStage = Literal[
    "wave1_started",
    "pivots_extracted",
    "wave2_started",
    "maigret_started",
    "deep_scan_started",
    "deep_scan_completed",
    "completed",
    "failed",
]


class PivotDeepScanRequest(BaseModel):
    handle: str
    include_maigret: bool = True
    top_sites: Optional[int] = None


class PivotDeepScanResponse(BaseModel):
    search_id: str
    handle: str
    status: str
    stream_from_seq: int


class GoogleReview(BaseModel):
    location: str
    rating: Optional[int] = None
    date: Optional[str] = None
    comment: Optional[str] = None


class GoogleEcosystem(BaseModel):
    found: bool = False
    user_id: Optional[str] = None
    avatar_url: Optional[str] = None
    local_guide: bool = False
    active_apps: List[str] = []
    maps_reviews: List[GoogleReview] = []


class ExperienceEntry(BaseModel):
    company: str
    role: Optional[str] = None
    date_range: Optional[str] = None
    description: Optional[str] = None


class EducationEntry(BaseModel):
    school: str
    degree: Optional[str] = None
    field_of_study: Optional[str] = None
    start_year: Optional[str] = None
    end_year: Optional[str] = None


class ProfessionalProfile(BaseModel):
    full_name: Optional[str] = None
    headline: Optional[str] = None
    summary: Optional[str] = None
    current_company: Optional[str] = None
    current_company_domain: Optional[str] = None
    current_role: Optional[str] = None
    location: Optional[str] = None
    linkedin_url: Optional[str] = None
    work_history: List[ExperienceEntry] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    social_urls: List[str] = Field(default_factory=list)
    provider: str
    confidence: ConfidenceLevel = ConfidenceLevel.LOW


class WaybackSnapshot(BaseModel):
    original_url: str
    archive_url: str
    timestamp: str
    category: Optional[str] = None


class WaybackResult(BaseModel):
    target_url: str
    snapshot_count: int = 0
    first_capture: Optional[str] = None
    last_capture: Optional[str] = None
    notable_urls: List[WaybackSnapshot] = Field(default_factory=list)


class CorporateRecord(BaseModel):
    officer_name: str
    company_name: str
    position: Optional[str] = None
    jurisdiction_code: Optional[str] = None
    company_number: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    inactive: Optional[bool] = None
    source_url: Optional[str] = None
    confidence: ConfidenceLevel = ConfidenceLevel.LOW


class SecFilingRecord(BaseModel):
    form_type: str
    filed_date: Optional[str] = None
    entity_name: str
    cik: Optional[str] = None
    accession_number: Optional[str] = None
    filing_url: Optional[str] = None
    matched_name: str


class AcademicWork(BaseModel):
    title: str
    publication_year: Optional[int] = None
    cited_by_count: int = 0
    doi: Optional[str] = None
    url: Optional[str] = None


class AcademicProfile(BaseModel):
    openalex_id: str
    display_name: str
    orcid: Optional[str] = None
    works_count: int = 0
    cited_by_count: int = 0
    h_index: Optional[int] = None
    affiliations: List[str] = Field(default_factory=list)
    top_works: List[AcademicWork] = Field(default_factory=list)
    profile_url: str
    confidence: ConfidenceLevel = ConfidenceLevel.LOW


class PublicRecordsResult(BaseModel):
    wayback: List[WaybackResult] = Field(default_factory=list)
    corporate_records: List[CorporateRecord] = Field(default_factory=list)
    sec_filings: List[SecFilingRecord] = Field(default_factory=list)
    academic_profiles: List[AcademicProfile] = Field(default_factory=list)
    notices: List[str] = Field(default_factory=list)


class Experience(BaseModel):
    found: bool = False
    entries: List[ExperienceEntry] = []


class RiskScore(BaseModel):
    score: int  # 0-100
    label: str  # Low / Medium / High / Critical
    color: str  # CSS color class
    breakdown: Dict[str, int] = {}


class DorkResult(BaseModel):
    """Phase 2: A single result from a Google/DuckDuckGo dork query."""
    query: str
    title: str
    url: str
    snippet: Optional[str] = None
    source: Optional[str] = None  # e.g. "linkedin", "github", "pastebin", "general"


class OsintResults(BaseModel):
    email: str = ""
    target: str = ""
    target_type: SearchType = SearchType.EMAIL
    gravatar: Optional[GravatarResult] = None
    github: Optional[GitHubProfile] = None       # GitHub API enrichment
    google_data: Optional[GoogleEcosystem] = None
    pgp: Optional[PgpResult] = None
    keybase: Optional[KeybaseResult] = None
    pivots: List[DiscoveredPivot] = Field(default_factory=list)
    social_profiles: List[SocialProfile] = Field(default_factory=list)
    professional: Optional[ProfessionalProfile] = None
    public_records: Optional[PublicRecordsResult] = None
    identity_graph: Optional[IdentityGraph] = None
    phone: Optional[PhoneResult] = None
    experience: Optional[Experience] = None
    breaches: Optional[List[BreachEntry]] = []
    breach_count: int = 0
    accounts: Optional[List[AccountEntry]] = []
    account_count: int = 0
    domain: Optional[DomainResult] = None
    risk: Optional[RiskScore] = None
    dorks: Optional[List[DorkResult]] = []       # Phase 2: web mention results
    errors: Dict[str, str] = {}
    # real_photos: only genuine person photos (Gravatar custom, GitHub, Google avatars)
    real_photos: List[Dict[str, str]] = []
    # photos: all platform images including favicons (for account cards)
    photos: List[Dict[str, str]] = []
    profiles: List[Dict[str, Any]] = []
    primary_avatar: Optional[str] = None
    module_statuses: List[ModuleStatus] = Field(default_factory=list)
    unified_identity: Optional[UnifiedIdentity] = None



class SearchRecord(BaseModel):
    id: str
    email: str
    status: str  # pending | processing | completed | failed
    results: Optional[Dict[str, Any]] = {}
    error_message: Optional[str] = None
    created_at: Optional[datetime] = None


class BatchRecord(BaseModel):
    """Phase 2: Tracks a bulk CSV email scan batch."""
    id: str
    search_ids: List[str]
    emails: List[str]
    status: str  # pending | processing | completed
    created_at: Optional[datetime] = None


class ScanDiffResult(BaseModel):
    base_search_id: str
    compare_search_id: str
    target: str
    risk_score_before: int = 0
    risk_score_after: int = 0
    risk_delta: int = 0
    added_profiles: List[Dict[str, Any]] = Field(default_factory=list)
    removed_profiles: List[Dict[str, Any]] = Field(default_factory=list)
    added_breaches: List[Dict[str, Any]] = Field(default_factory=list)
    removed_breaches: List[Dict[str, Any]] = Field(default_factory=list)
    added_pivots: List[Dict[str, Any]] = Field(default_factory=list)
    added_accounts: List[Dict[str, Any]] = Field(default_factory=list)
    added_public_records: List[Dict[str, Any]] = Field(default_factory=list)


class BulkTargetInput(BaseModel):
    target: str
    target_type: Optional[str] = "auto"


class BulkCreateRequest(BaseModel):
    targets: List[BulkTargetInput]
    force_refresh: bool = False


class BulkItemStatus(BaseModel):
    target: str
    target_type: str
    status: Literal["queued", "running", "completed", "failed"] = "queued"
    search_id: Optional[str] = None
    risk_score: Optional[int] = None
    verified_profiles_count: int = 0
    breaches_count: int = 0
    error: Optional[str] = None


class BulkBatchResponse(BaseModel):
    batch_id: str
    status: Literal["queued", "processing", "completed", "failed"] = "queued"
    total: int = 0
    completed: int = 0
    failed: int = 0
    created_at: Optional[str] = None
    items: List[BulkItemStatus] = Field(default_factory=list)


class ModuleProgressEvent(BaseModel):
    """Phase A: Per-module live progress telemetry streamed over SSE."""
    search_id: str
    module: str
    status: Literal["queued", "running", "completed", "error", "rate_limited", "skipped"]
    duration_ms: Optional[int] = None
    findings_count: int = 0
    error_code: Optional[str] = None


# ---------------------------------------------------------------------------
# Phase B: Cases, Notes, Graph Pivots, Timeline & Geo Models
# ---------------------------------------------------------------------------

CaseStatus = Literal["open", "in_progress", "closed", "archived"]
CasePriority = Literal["low", "medium", "high", "critical"]


class CaseCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    status: CaseStatus = "open"
    priority: CasePriority = "medium"
    tags: List[str] = Field(default_factory=list)


class CaseUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    status: Optional[CaseStatus] = None
    priority: Optional[CasePriority] = None
    tags: Optional[List[str]] = None


class CaseAttachSearchRequest(BaseModel):
    search_id: str
    notes: str = ""


class CaseNoteCreate(BaseModel):
    title: str = Field("Analyst Note", max_length=200)
    content: str = Field("", max_length=50000)
    pinned: bool = False


class CaseNoteUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    content: Optional[str] = Field(None, max_length=50000)
    pinned: Optional[bool] = None


class CaseNote(BaseModel):
    id: str
    case_id: str
    user_id: Optional[str] = None
    title: str
    content: str
    pinned: bool = False
    created_at: str
    updated_at: str


class CaseSummary(BaseModel):
    id: str
    title: str
    description: str = ""
    status: CaseStatus = "open"
    priority: CasePriority = "medium"
    tags: List[str] = Field(default_factory=list)
    search_count: int = 0
    note_count: int = 0
    created_at: str
    updated_at: str


class GraphPivotRequest(BaseModel):
    node_id: str
    node_type: Literal[
        "email", "username", "domain", "ip", "phone", "person", "organization", "wallet", "account",
        "seed", "pivot", "social", "professional", "academic", "corporate",
    ]
    value: str = Field(..., min_length=1, max_length=320)
    depth: int = Field(1, ge=1, le=2)


class GraphPivotResponse(BaseModel):
    job_id: str
    search_id: str
    node_id: str
    pivot_type: str
    pivot_value: str
    depth: int
    status: str


TimelineCategory = Literal[
    "domain", "breach", "code", "archive", "academic", "corporate", "filing", "social", "other"
]
TimelineSeverity = Literal["info", "low", "medium", "high", "critical"]


class TimelineEvent(BaseModel):
    id: str
    timestamp: str
    date_display: str
    date_precision: Literal["year", "month", "day", "exact"]
    title: str
    description: str = ""
    category: TimelineCategory
    severity: TimelineSeverity = "info"
    source_module: str
    source_url: Optional[str] = None
    entity_label: Optional[str] = None
    search_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GeoPoint(BaseModel):
    id: str
    label: str
    category: Literal[
        "ip_infra", "domain_registrant", "profile_location", "phone_region", "corporate_hq", "other"
    ]
    latitude: float
    longitude: float
    country_code: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    precision: Literal["country", "region", "city", "exact"] = "city"
    confidence: float = 0.7
    source_module: str
    entity_id: Optional[str] = None
    search_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GeoArc(BaseModel):
    id: str
    source_point_id: str
    target_point_id: str
    relationship: str
    confidence: float = 0.6


# ---------------------------------------------------------------------------
# Phase C: Opt-Out Challenges, Self-Audit Remediation, Shares & Branding
# ---------------------------------------------------------------------------

class OptOutRequestCreate(BaseModel):
    target: str = Field(..., min_length=2, max_length=320)
    target_type: Literal["email", "domain", "username", "phone", "ip"] = "email"
    verification_method: Literal["email_otp", "dns_txt", "profile_bio"] = "email_otp"
    profile_url: Optional[str] = None
    turnstile_token: Optional[str] = None


class OptOutRequestResponse(BaseModel):
    request_id: str
    status: str
    verification_method: str
    instructions: str
    expires_at: str
    challenge_token: Optional[str] = None


class OptOutVerifyRequest(BaseModel):
    request_id: str
    code: Optional[str] = None
    profile_url: Optional[str] = None


class OptOutStatusResponse(BaseModel):
    request_id: str
    status: str
    verified_at: Optional[str] = None
    expires_at: Optional[str] = None


RemediationCategory = Literal[
    "breach", "github", "gravatar", "whois", "social", "pgp", "dns", "broker"
]
RemediationStatus = Literal["todo", "in_progress", "done", "dismissed"]


class RemediationItem(BaseModel):
    id: str
    search_id: str
    rule_key: str
    category: RemediationCategory
    severity: Literal["critical", "high", "medium", "low"]
    title: str
    description: str
    action_url: Optional[str] = None
    steps: List[str] = Field(default_factory=list)
    impact_points: int = 10
    status: RemediationStatus = "todo"
    source_module: Optional[str] = None
    completed_at: Optional[str] = None


class RemediationSummary(BaseModel):
    search_id: str
    target: str
    exposure_reduction_score: int = 0
    reclaimed_points: int = 0
    total_points: int = 0
    completed_count: int = 0
    total_count: int = 0
    remaining_risk_level: Literal["low", "medium", "high", "critical"] = "low"
    items: List[RemediationItem] = Field(default_factory=list)


class RemediationStatusPatch(BaseModel):
    status: RemediationStatus


RedactionMode = Literal["none", "partial", "strict"]
TlpLevel = Literal["TLP:CLEAR", "TLP:GREEN", "TLP:AMBER", "TLP:RED"]


class ShareLinkCreate(BaseModel):
    resource_type: Literal["search", "case"]
    resource_id: str
    title: Optional[str] = Field(None, max_length=200)
    redaction_mode: RedactionMode = "partial"
    passphrase: Optional[str] = Field(None, min_length=3, max_length=128)
    max_views: Optional[int] = Field(default=None, ge=1, le=1000)
    expires_in_hours: int = Field(default=72, ge=1, le=2160)


class ShareLinkMetadata(BaseModel):
    id: str
    resource_type: Literal["search", "case"]
    resource_id: str
    title: Optional[str] = None
    redaction_mode: RedactionMode
    has_passphrase: bool = False
    max_views: Optional[int] = None
    view_count: int = 0
    expires_at: str
    revoked_at: Optional[str] = None
    last_accessed_at: Optional[str] = None
    created_at: str
    is_active: bool = True


class ShareLinkCreatedResponse(BaseModel):
    share: ShareLinkMetadata
    token: str
    share_url: str


class PublicShareAccessRequest(BaseModel):
    passphrase: Optional[str] = None


class ReportBrandingConfig(BaseModel):
    org_name: str = Field("NexusProbe Intelligence", min_length=1, max_length=120)
    logo_url: Optional[str] = Field(None, max_length=100000)
    primary_color: str = Field("#0F172A", pattern=r"^#[0-9A-Fa-f]{6}$")
    default_tlp: TlpLevel = "TLP:AMBER"
    footer_text: str = Field(
        "Confidential — Generated by NexusProbe OSINT Platform",
        max_length=240,
    )


class CustomReportRequest(BaseModel):
    search_id: Optional[str] = None
    case_id: Optional[str] = None
    format: Literal["html", "pdf"] = "pdf"
    tlp_level: Optional[TlpLevel] = None
    redaction_mode: RedactionMode = "none"
    sections: List[str] = Field(
        default_factory=lambda: [
            "executive_summary",
            "risk_breakdown",
            "breaches",
            "social_profiles",
            "domain_infrastructure",
            "geo_intelligence",
            "remediation_plan",
            "case_notes",
        ]
    )
    include_remediation: bool = True
    branding_override: Optional[ReportBrandingConfig] = None

    @model_validator(mode="after")
    def _validate_target_ref(self) -> "CustomReportRequest":
        if bool(self.search_id) == bool(self.case_id):
            raise ValueError("Provide exactly one of search_id or case_id.")
        return self


# ---------------------------------------------------------------------------
# Phase D: Watchlists, Alert Channels, Deliveries, API Keys & BYOK
# ---------------------------------------------------------------------------

WatchlistTargetType = Literal["email", "username", "domain", "ip", "phone", "name"]
WatchlistCadence = Literal["daily", "weekly", "monthly"]
AlertThreshold = Literal["any_change", "meaningful", "risk_increase"]
AlertChannelType = Literal["email", "webhook", "slack", "discord"]
ByokProvider = Literal[
    "github", "hunter", "apollo", "pdl", "serpapi", "openai", "anthropic", "openrouter"
]


class WatchlistCreateRequest(BaseModel):
    target_value: str = Field(..., min_length=2, max_length=320)
    target_type: WatchlistTargetType = "email"
    case_id: Optional[str] = None
    cadence: WatchlistCadence = "weekly"
    alert_on: AlertThreshold = "meaningful"
    last_search_id: Optional[str] = None


class WatchlistUpdateRequest(BaseModel):
    cadence: Optional[WatchlistCadence] = None
    alert_on: Optional[AlertThreshold] = None
    is_active: Optional[bool] = None
    case_id: Optional[str] = None


class AlertChannelCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    channel_type: AlertChannelType
    config: Dict[str, Any]
    signing_secret: Optional[str] = None
    is_active: bool = True

    @model_validator(mode="after")
    def _validate_config(self) -> "AlertChannelCreateRequest":
        c = self.config or {}
        if self.channel_type == "email" and not str(c.get("to_email") or "").strip():
            raise ValueError("Email channel requires config.to_email.")
        if self.channel_type == "webhook" and not str(c.get("url") or "").strip():
            raise ValueError("Webhook channel requires config.url.")
        if self.channel_type in ("slack", "discord") and not str(c.get("webhook_url") or "").strip():
            raise ValueError(f"{self.channel_type} channel requires config.webhook_url.")
        return self


class AlertChannelUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    config: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None
    rotate_signing_secret: bool = False


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scopes: List[str] = Field(default_factory=lambda: ["scans:read", "scans:write", "watchlists:read"])
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)


class ByokUpsertRequest(BaseModel):
    api_key: str = Field(..., min_length=8, max_length=512)
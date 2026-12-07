"""
Base types and Protocol for pluggable Professional / LinkedIn enrichment providers.
"""
from __future__ import annotations

from typing import Any, Optional, Protocol

from pydantic import BaseModel, Field

from app.models import ProfessionalProfile, SearchType


class EnrichmentContext(BaseModel):
    target: str
    target_type: SearchType
    email: Optional[str] = None
    full_name: Optional[str] = None
    domain: Optional[str] = None
    company_hint: Optional[str] = None
    location_hint: Optional[str] = None
    linkedin_urls: list[str] = Field(default_factory=list)
    dorks: list[dict[str, Any]] = Field(default_factory=list)


class EnrichmentProvider(Protocol):
    name: str

    def is_configured(self) -> bool:
        ...

    async def enrich(self, ctx: EnrichmentContext) -> Optional[ProfessionalProfile]:
        ...


__all__ = ["EnrichmentContext", "EnrichmentProvider", "ProfessionalProfile"]

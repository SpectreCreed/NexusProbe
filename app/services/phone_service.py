"""
Phone Intelligence Service (Phase 5).
Parses and enriches phone numbers offline via Google's `phonenumbers` library
(E.164, national format, country code, region, carrier, line type, timezones).
"""
from __future__ import annotations

import phonenumbers
from phonenumbers import carrier as pn_carrier
from phonenumbers import geocoder as pn_geocoder
from phonenumbers import timezone as pn_timezone

from app.models import PhoneResult
from app.services.cache import cached_call

_LINE_TYPE_MAP = {
    phonenumbers.PhoneNumberType.MOBILE: "MOBILE",
    phonenumbers.PhoneNumberType.FIXED_LINE: "FIXED_LINE",
    phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "FIXED_LINE_OR_MOBILE",
    phonenumbers.PhoneNumberType.TOLL_FREE: "TOLL_FREE",
    phonenumbers.PhoneNumberType.PREMIUM_RATE: "PREMIUM_RATE",
    phonenumbers.PhoneNumberType.SHARED_COST: "SHARED_COST",
    phonenumbers.PhoneNumberType.VOIP: "VOIP",
    phonenumbers.PhoneNumberType.PERSONAL_NUMBER: "PERSONAL_NUMBER",
    phonenumbers.PhoneNumberType.PAGER: "PAGER",
    phonenumbers.PhoneNumberType.UAN: "UAN",
    phonenumbers.PhoneNumberType.VOICEMAIL: "VOICEMAIL",
    phonenumbers.PhoneNumberType.UNKNOWN: "UNKNOWN",
}


async def analyze_phone(raw_number: str, default_region: str = "US") -> PhoneResult:
    cleaned = raw_number.strip()
    if not cleaned:
        return PhoneResult(raw=raw_number, valid=False)

    async def _compute() -> PhoneResult:
        parsed = None
        for reg in (None, default_region) if cleaned.startswith("+") else (default_region, None):
            try:
                candidate = phonenumbers.parse(cleaned, reg)
                if phonenumbers.is_valid_number(candidate):
                    parsed = candidate
                    break
                if parsed is None:
                    parsed = candidate
            except Exception:
                continue

        if parsed is None:
            return PhoneResult(raw=cleaned, valid=False)

        valid = phonenumbers.is_valid_number(parsed)
        e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164) if valid else None
        national = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL) if valid else None
        region = pn_geocoder.description_for_number(parsed, "en") or None
        carr = pn_carrier.name_for_number(parsed, "en") or None
        tzs = list(pn_timezone.time_zones_for_number(parsed) or [])
        ltype = _LINE_TYPE_MAP.get(phonenumbers.number_type(parsed), "UNKNOWN")

        return PhoneResult(
            raw=cleaned,
            e164=e164,
            national=national,
            country_code=parsed.country_code,
            region=region,
            carrier=carr,
            line_type=ltype,
            timezones=tzs,
            valid=valid,
        )

    return await cached_call(
        "phone",
        cleaned,
        _compute,
        serialize=lambda r: r.model_dump(mode="json"),
        deserialize=lambda raw: PhoneResult.model_validate(raw),
        should_cache=lambda r: r.valid,
    )

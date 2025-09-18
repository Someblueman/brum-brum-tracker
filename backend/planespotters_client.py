"""Planespotters API client with local caching."""

from __future__ import annotations

import logging
import time
from typing import Dict, Optional, Any

from backend.api_pool import get_global_pool

logger = logging.getLogger(__name__)

PLANESPOTTERS_API_BASE = "https://api.planespotters.net/pub"
USER_AGENT = "BrumBrumTracker/1.0"
REQUEST_TIMEOUT = 10

_aircraft_details_cache: Dict[str, Optional[Dict[str, Any]]] = {}
_cache_timestamps: Dict[str, float] = {}
CACHE_TTL_SECONDS = 86400


def _normalize_icao(icao24: str) -> str:
    return (icao24 or "").strip().upper()


def fetch_aircraft_details(icao24: str) -> Optional[Dict[str, Any]]:
    """Fetch aircraft details from Planespotters REST API."""
    normalized = _normalize_icao(icao24)
    if not normalized:
        return None

    cached = _aircraft_details_cache.get(normalized)
    if cached is not None:
        age = time.time() - _cache_timestamps.get(normalized, 0)
        if age < CACHE_TTL_SECONDS:
            logger.debug("Using cached Planespotters payload for %s", normalized)
            return cached

    try:
        pool = get_global_pool()
        api_url = f"{PLANESPOTTERS_API_BASE}/aircraft/hex/{normalized}"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        response = pool.get(api_url, headers=headers, timeout=REQUEST_TIMEOUT)
    except Exception as exc:  # pragma: no cover - network failure path
        logger.error("Planespotters fetch failed for %s: %s", normalized, exc)
        return None

    if response.status_code == 200:
        payload = response.json()
        details = {
            "icao24": normalized,
            "registration": payload.get("registration"),
            "aircraft_type": payload.get("aircraft_type"),
            "aircraft_type_text": payload.get("aircraft_type_text"),
            "model": payload.get("model"),
            "manufacturer": payload.get("manufacturer"),
            "serial_number": payload.get("serial_number"),
            "airline_name": payload.get("airline_name"),
            "airline_iata": payload.get("airline_iata"),
            "airline_icao": payload.get("airline_icao"),
            "country": payload.get("country"),
            "built": payload.get("built"),
            "engines": payload.get("engines"),
            "age": payload.get("age"),
        }
        _aircraft_details_cache[normalized] = details
        _cache_timestamps[normalized] = time.time()
        return details

    if response.status_code == 404:
        logger.info("Planespotters has no data for %s", normalized)
        _aircraft_details_cache[normalized] = None
        _cache_timestamps[normalized] = time.time()
        return None

    logger.warning("Planespotters returned %s for %s", response.status_code, normalized)
    return None


def get_aircraft_type_string(icao24: str) -> Optional[str]:
    """Return human friendly aircraft type string."""
    details = fetch_aircraft_details(icao24)
    if not details:
        return None

    parts = []
    manufacturer = details.get("manufacturer")
    model = details.get("model")
    type_text = details.get("aircraft_type_text")
    fallback_type = details.get("aircraft_type")

    if manufacturer:
        parts.append(manufacturer)
    if model:
        parts.append(model)
    elif type_text:
        parts.append(type_text)
    elif fallback_type:
        parts.append(fallback_type)

    return " ".join(parts) if parts else None


def get_airline_info(icao24: str) -> Optional[Dict[str, str]]:
    """Extract airline metadata for an aircraft."""
    details = fetch_aircraft_details(icao24)
    if not details:
        return None

    info = {}
    if details.get("airline_name"):
        info["name"] = details["airline_name"]
    if details.get("airline_iata"):
        info["iata"] = details["airline_iata"]
    if details.get("airline_icao"):
        info["icao"] = details["airline_icao"]
    return info or None


def get_aircraft_type_fallback(icao24: str, current_type: Optional[str] = None) -> str:
    """Return the current type or fetch from Planespotters when unknown."""
    if current_type and current_type != "Unknown Aircraft":
        return current_type

    fallback = get_aircraft_type_string(icao24)
    return fallback or (current_type or "Unknown Aircraft")


def clear_cache() -> None:
    """Reset in-memory API cache."""
    _aircraft_details_cache.clear()
    _cache_timestamps.clear()


__all__ = [
    "PLANESPOTTERS_API_BASE",
    "USER_AGENT",
    "REQUEST_TIMEOUT",
    "CACHE_TTL_SECONDS",
    "_aircraft_details_cache",
    "_cache_timestamps",
    "fetch_aircraft_details",
    "get_aircraft_type_string",
    "get_airline_info",
    "get_aircraft_type_fallback",
    "clear_cache",
]

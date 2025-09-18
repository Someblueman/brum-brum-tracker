"""Resolve aircraft types using layered data sources."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from backend.db import (
    AircraftDatabase,
    get_aircraft_from_cache,
    save_aircraft_to_cache,
)
from backend.planespotters_client import get_aircraft_type_string
from backend.utils.aircraft_database import fetch_aircraft_details_from_hexdb

logger = logging.getLogger(__name__)

GENERIC_AIRCRAFT_TYPES = {
    "Unknown Aircraft",
    "Aircraft",
    "Boeing Aircraft",
    "Airbus Aircraft",
    "CRJ Jet",
    "Unknown Model",
    "Prop Plane",
    "Small Plane",
    "Private Jet",
    "Regional Jet",
}


def should_log_as_unidentified(aircraft_type: Optional[str]) -> bool:
    """Return True when the resolved type is too generic."""
    if not aircraft_type:
        return True

    if aircraft_type in GENERIC_AIRCRAFT_TYPES:
        return True

    generic_endings = ("Aircraft", "Plane", "Jet", "Model")
    parts = aircraft_type.split()
    if len(parts) <= 2 and aircraft_type.endswith(generic_endings):
        return True

    return False


def simplify_aircraft_type(manufacturer: str, type_name: str) -> Optional[str]:
    """Convert technical aircraft names to friendlier variants."""
    manufacturer = (manufacturer or "").strip()
    type_name = (type_name or "").strip()

    mappings = {
        "737": "Boeing 737",
        "747": "Boeing 747 Jumbo Jet",
        "757": "Boeing 757",
        "767": "Boeing 767",
        "777": "Boeing 777",
        "787": "Boeing 787 Dreamliner",
        "A319": "Airbus A319",
        "A320": "Airbus A320",
        "A321": "Airbus A321",
        "A330": "Airbus A330",
        "A340": "Airbus A340",
        "A350": "Airbus A350",
        "A380": "Airbus A380 Super Jumbo",
        "E170": "Embraer E170",
        "E175": "Embraer E175",
        "E190": "Embraer E190",
        "E195": "Embraer E195",
        "ERJ": "Embraer Regional Jet",
        "CRJ": "Bombardier CRJ",
        "Q400": "Bombardier Dash 8",
        "DHC-8": "Bombardier Dash 8",
        "ATR 42": "ATR 42 Propeller",
        "ATR 72": "ATR 72 Propeller",
        "Citation": "Cessna Citation Jet",
        "Learjet": "Learjet",
        "Gulfstream": "Gulfstream Private Jet",
        "Cessna": "Cessna Small Plane",
        "Beechcraft": "Beechcraft Small Plane",
    }

    full_type = f"{manufacturer} {type_name}".upper()
    for key, friendly in mappings.items():
        if key.upper() in full_type:
            return friendly

    upper_manufacturer = manufacturer.upper()
    if "BOEING" in upper_manufacturer:
        return f"Boeing {type_name}" if type_name else "Boeing Aircraft"
    if "AIRBUS" in upper_manufacturer:
        return f"Airbus {type_name}" if type_name else "Airbus Aircraft"
    if "CESSNA" in upper_manufacturer:
        return "Cessna Small Plane"
    if "PIPER" in upper_manufacturer:
        return "Piper Small Plane"
    if "BEECH" in upper_manufacturer:
        return "Beechcraft Small Plane"

    if manufacturer and type_name:
        return f"{manufacturer} {type_name}"
    if manufacturer:
        return f"{manufacturer} Aircraft"
    if type_name:
        return type_name
    return None


def resolve_aircraft_type(icao24: str, additional_data: Optional[Dict[str, Any]] = None) -> str:
    """Resolve an aircraft type using cache, hexdb and Planespotters fallbacks."""
    normalized = (icao24 or "").strip().lower()
    logger.debug("Resolving aircraft type for %s", normalized)

    db = AircraftDatabase()
    log_data: Dict[str, Any] = {
        "icao24": normalized,
        "data_source": "none",
        "raw_type": "",
        "simplified_type": "",
        "manufacturer": "",
        "type_name": "",
    }

    if additional_data:
        log_data.update(
            {
                "callsign": additional_data.get("callsign", ""),
                "registration": additional_data.get("registration", ""),
                "operator": additional_data.get("operator", ""),
            }
        )

    cached = get_aircraft_from_cache(normalized)
    cached_type = (cached or {}).get("type") or (cached or {}).get("aircraft_type")
    if cached_type and "placeholder" not in cached_type.lower() and cached_type != "Unknown Aircraft":
        logger.debug("Found aircraft type for %s in cache: %s", normalized, cached_type)
        return cached_type

    try:
        aircraft_details = fetch_aircraft_details_from_hexdb(normalized)
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.error("Hexdb lookup failed for %s: %s", normalized, exc)
        aircraft_details = None

    if aircraft_details and "Manufacturer" in aircraft_details:
        manufacturer = aircraft_details.get("Manufacturer", "")
        type_name = aircraft_details.get("Type", "")
        simplified = simplify_aircraft_type(manufacturer, type_name)
        if simplified:
            logger.info("Hexdb resolved %s as %s", normalized, simplified)
            log_data.update(
                {
                    "data_source": "hexdb",
                    "raw_type": f"{manufacturer} {type_name}".strip(),
                    "simplified_type": simplified,
                    "manufacturer": manufacturer,
                    "type_name": type_name,
                    "raw_api_response": json.dumps(aircraft_details),
                }
            )
            if should_log_as_unidentified(simplified):
                db.log_unidentified_aircraft(log_data)
            save_aircraft_to_cache({"icao24": normalized, "type": simplified, "aircraft_type": simplified, "image_url": cached.get("image_url", "") if cached else ""})
            return simplified

    try:
        planespotters_type = get_aircraft_type_string(normalized)
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.error("Planespotters lookup failed for %s: %s", normalized, exc)
        planespotters_type = None

    if planespotters_type:
        parts = planespotters_type.split(" ", 1)
        if len(parts) >= 2:
            simplified = simplify_aircraft_type(parts[0], parts[1])
        else:
            simplified = simplify_aircraft_type("", planespotters_type)
        final_type = simplified or planespotters_type
        log_data.update(
            {
                "data_source": "planespotters",
                "raw_type": planespotters_type,
                "simplified_type": final_type,
                "manufacturer": parts[0] if len(parts) >= 2 else "",
                "type_name": parts[1] if len(parts) >= 2 else planespotters_type,
            }
        )
        if should_log_as_unidentified(final_type):
            db.log_unidentified_aircraft(log_data)
        save_aircraft_to_cache({"icao24": normalized, "type": final_type, "aircraft_type": final_type, "image_url": cached.get("image_url", "") if cached else ""})
        return final_type

    logger.info("Unable to resolve aircraft type for %s", normalized)
    return "Unknown Aircraft"


def get_aircraft_info_with_fallbacks(icao24: str) -> Dict[str, Any]:
    """Return the best info available for an aircraft including type and cached metadata."""
    normalized = (icao24 or "").strip().lower()
    cached = get_aircraft_from_cache(normalized)
    aircraft_type = resolve_aircraft_type(normalized)
    return {
        "icao24": normalized,
        "type": aircraft_type,
        "image_url": cached.get("image_url", "") if cached else "",
        "last_updated": cached.get("last_updated") if cached else None,
    }


__all__ = [
    "should_log_as_unidentified",
    "simplify_aircraft_type",
    "resolve_aircraft_type",
    "get_aircraft_info_with_fallbacks",
]

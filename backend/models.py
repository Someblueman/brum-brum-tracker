"""Data models shared across backend services."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class VisibilityStatus(Enum):
    """Represents whether an aircraft is viewable from home location."""

    VISIBLE = "visible"
    TOO_FAR = "too_far"
    TOO_LOW = "too_low"
    NO_ALTITUDE = "no_altitude"


@dataclass(slots=True)
class AircraftData:
    """Snapshot of an aircraft enriched with geometry metadata."""

    icao24: str
    distance: float = 0.0
    bearing: float = 0.0
    altitude: Optional[float] = None
    callsign: str = ""
    origin_country: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    velocity: Optional[float] = None
    true_track: Optional[float] = None
    elevation_angle: float = 0.0
    visibility: VisibilityStatus = VisibilityStatus.VISIBLE

    def __post_init__(self) -> None:
        if self.latitude is None:
            self.latitude = 0.0
        if self.longitude is None:
            self.longitude = 0.0
        if self.callsign is None:
            self.callsign = ""
        if isinstance(self.callsign, bytes):
            self.callsign = self.callsign.decode(errors="ignore")

    @property
    def baro_altitude(self) -> Optional[float]:  # pragma: no cover - simple alias
        return self.altitude

    @property
    def altitude_ft(self) -> Optional[float]:  # pragma: no cover - simple conversion
        if self.altitude is None:
            return None
        return round(self.altitude * 3.28084, 1)

    @property
    def speed_kmh(self) -> Optional[float]:  # pragma: no cover - simple conversion
        if self.velocity is None:
            return None
        return round(self.velocity * 3.6, 1)

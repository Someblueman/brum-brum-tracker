"""High-level aircraft service helpers used by tests and legacy integrations."""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence

from backend.models import AircraftData, VisibilityStatus
from backend.utils.geometry import (
    bearing_between,
    elevation_angle,
    haversine_distance,
)


class AircraftService:
    """Utility class for deriving display-ready aircraft telemetry."""

    def __init__(self, default_min_elevation: float = 15.0, default_max_distance: float = 80.0) -> None:
        self.default_min_elevation = default_min_elevation
        self.default_max_distance = default_max_distance

    @staticmethod
    def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Great circle distance in kilometres between two geo points."""
        return haversine_distance(lat1, lon1, lat2, lon2)

    @staticmethod
    def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Bearing from origin to destination in degrees."""
        return bearing_between(lat1, lon1, lat2, lon2)

    @staticmethod
    def calculate_elevation_angle(distance_km: float, altitude_m: Optional[float]) -> float:
        """Elevation angle between the observer and aircraft."""
        altitude = altitude_m or 0.0
        return elevation_angle(distance_km, altitude)

    def is_aircraft_visible(
        self,
        distance_km: float,
        altitude_m: Optional[float],
        *,
        min_elevation: Optional[float] = None,
        max_distance: Optional[float] = None,
    ) -> VisibilityStatus:
        """Classify aircraft visibility using distance and elevation thresholds."""
        if altitude_m is None:
            return VisibilityStatus.NO_ALTITUDE

        limit_distance = self.default_max_distance if max_distance is None else max_distance
        if limit_distance is not None and distance_km > limit_distance:
            return VisibilityStatus.TOO_FAR

        limit_elevation = self.default_min_elevation if min_elevation is None else min_elevation
        angle = self.calculate_elevation_angle(distance_km, altitude_m)
        if limit_elevation is not None and angle < limit_elevation:
            return VisibilityStatus.TOO_LOW

        return VisibilityStatus.VISIBLE

    def process_aircraft_states(
        self,
        states: Iterable[Sequence[object]],
        home_lat: float,
        home_lon: float,
        *,
        min_elevation: Optional[float] = None,
        max_distance: Optional[float] = None,
    ) -> List[AircraftData]:
        """Convert raw OpenSky state vectors into richer `AircraftData` records."""
        processed: List[AircraftData] = []
        for state in states:
            try:
                icao24 = (state[0] or "").strip().lower()
                callsign = (state[1] or "").strip()
                origin_country = (state[2] or "Unknown").strip()
                longitude = state[5]
                latitude = state[6]
                baro_altitude = state[7]
                velocity = state[9]
                true_track = state[10]
            except (IndexError, AttributeError, TypeError):
                continue

            if latitude is None or longitude is None:
                continue

            distance = self.calculate_distance(home_lat, home_lon, latitude, longitude)
            bearing = self.calculate_bearing(home_lat, home_lon, latitude, longitude)
            elevation = self.calculate_elevation_angle(distance, baro_altitude)
            visibility = self.is_aircraft_visible(
                distance,
                baro_altitude,
                min_elevation=min_elevation,
                max_distance=max_distance,
            )

            processed.append(
                AircraftData(
                    icao24=icao24,
                    callsign=callsign,
                    origin_country=origin_country,
                    latitude=latitude,
                    longitude=longitude,
                    altitude=baro_altitude,
                    velocity=velocity,
                    true_track=true_track,
                    distance=distance,
                    bearing=bearing,
                    elevation_angle=elevation,
                    visibility=visibility,
                )
            )

        return processed

    def get_aircraft_in_range(
        self,
        aircraft: Iterable[AircraftData],
        *,
        max_distance: Optional[float] = None,
    ) -> List[AircraftData]:
        """Filter aircraft by distance threshold."""
        limit = self.default_max_distance if max_distance is None else max_distance
        if limit is None:
            return list(aircraft)
        return [plane for plane in aircraft if plane.distance <= limit]

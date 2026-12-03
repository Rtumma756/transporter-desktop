"""Geography helpers for Transporter Desktop.

Pure math, no device access — every function here is unit-tested.
Coordinates are decimal degrees (WGS-84); distances are metres.
"""

from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_008.8

# Speed presets (metres per second).
SPEEDS_MPS = {
    "walk": 1.4,    # ~5 km/h
    "bike": 4.2,    # ~15 km/h
    "drive": 11.1,  # ~40 km/h
    "fly": 83.3,    # ~300 km/h — for long jumps, not a real drive
}


def validate_lat(lat: float) -> float:
    """Return lat as a float or raise ValueError."""
    try:
        lat = float(lat)
    except (TypeError, ValueError):
        raise ValueError("Latitude must be a number")
    if not -90.0 <= lat <= 90.0:
        raise ValueError("Latitude must be between -90 and 90")
    return lat


def validate_lon(lon: float) -> float:
    """Return lon as a float or raise ValueError."""
    try:
        lon = float(lon)
    except (TypeError, ValueError):
        raise ValueError("Longitude must be a number")
    if not -180.0 <= lon <= 180.0:
        raise ValueError("Longitude must be between -180 and 180")
    return lon


def validate_point(lat, lon) -> tuple[float, float]:
    """Validate a (lat, lon) pair and return it as floats."""
    return validate_lat(lat), validate_lon(lon)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two points."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial bearing in degrees (0 = north, clockwise) from point 1 to 2."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    x = math.sin(dlmb) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def destination_point(lat: float, lon: float, bearing: float, distance_m: float) -> tuple[float, float]:
    """Point `distance_m` metres from (lat, lon) along `bearing` degrees."""
    d = distance_m / EARTH_RADIUS_M
    br = math.radians(bearing)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(
        math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(br)
    )
    l2 = l1 + math.atan2(
        math.sin(br) * math.sin(d) * math.cos(p1),
        math.cos(d) - math.sin(p1) * math.sin(p2),
    )
    return math.degrees(p2), ((math.degrees(l2) + 540.0) % 360.0) - 180.0


def interpolate(lat1: float, lon1: float, lat2: float, lon2: float, fraction: float) -> tuple[float, float]:
    """Point `fraction` (0..1) of the way from point 1 to point 2."""
    fraction = max(0.0, min(1.0, fraction))
    return lat1 + (lat2 - lat1) * fraction, lon1 + (lon2 - lon1) * fraction


def step_along_route(
    points: list[tuple[float, float]],
    speed_mps: float,
    step_s: float = 1.0,
) -> list[tuple[float, float, float]]:
    """Walk `points` at `speed_mps`, one step every `step_s` seconds.

    Returns a list of (lat, lon, elapsed_seconds). The first entry is the
    start point at t=0; the last entry is the final point. Used by the
    movement engine to feed the phone one position per tick.
    """
    if len(points) < 2:
        raise ValueError("A route needs at least 2 points")
    if speed_mps <= 0:
        raise ValueError("Speed must be above 0")
    if step_s <= 0:
        raise ValueError("Step must be above 0")

    out: list[tuple[float, float, float]] = [(points[0][0], points[0][1], 0.0)]
    elapsed = 0.0
    step_m = speed_mps * step_s
    for (la1, lo1), (la2, lo2) in zip(points, points[1:]):
        leg_m = haversine_m(la1, lo1, la2, lo2)
        if leg_m == 0:
            continue
        n_steps = max(1, int(math.ceil(leg_m / step_m)))
        for i in range(1, n_steps + 1):
            frac = i / n_steps
            lat, lon = interpolate(la1, lo1, la2, lo2, frac)
            elapsed += step_s
            out.append((lat, lon, elapsed))
    return out


def total_route_m(points: list[tuple[float, float]]) -> float:
    """Total length of a route in metres."""
    return sum(
        haversine_m(la1, lo1, la2, lo2)
        for (la1, lo1), (la2, lo2) in zip(points, points[1:])
    )

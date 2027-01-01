"""Haversine distance in miles."""

from math import asin, cos, degrees, radians, sin, sqrt

EARTH_RADIUS_MI = 3958.8


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1, rlat2, rlon2 = map(radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = sin(dlat / 2) ** 2 + cos(rlat1) * cos(rlat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * asin(sqrt(a))


def bbox_for_radius(
    lat: float, lon: float, radius_miles: float
) -> list[tuple[float, float, float, float]]:
    """Boxes (lat_lo, lat_hi, lon_lo, lon_hi) that cover every point within radius_miles.

    A superset only: callers still run haversine_miles on the rows. Longitude
    wraps at +/-180 return two boxes; a circle that reaches a pole returns one
    box spanning all longitudes. Coordinates are expected in [-180, 180].
    """
    # Tiny margin so float rounding never drops a point exactly on the edge.
    angle = (max(radius_miles, 0.0) * 1.001 + 0.01) / EARTH_RADIUS_MI
    dlat = degrees(angle)
    lat_lo, lat_hi = lat - dlat, lat + dlat
    if lat_lo <= -90 or lat_hi >= 90:
        return [(max(lat_lo, -90.0), min(lat_hi, 90.0), -180.0, 180.0)]
    ratio = sin(angle) / cos(radians(lat))
    if ratio >= 1:
        return [(lat_lo, lat_hi, -180.0, 180.0)]
    dlon = degrees(asin(ratio))
    lon_lo, lon_hi = lon - dlon, lon + dlon
    if lon_lo < -180:
        return [(lat_lo, lat_hi, lon_lo + 360, 180.0), (lat_lo, lat_hi, -180.0, lon_hi)]
    if lon_hi > 180:
        return [(lat_lo, lat_hi, lon_lo, 180.0), (lat_lo, lat_hi, -180.0, lon_hi - 360)]
    return [(lat_lo, lat_hi, lon_lo, lon_hi)]

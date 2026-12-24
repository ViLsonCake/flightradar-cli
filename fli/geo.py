"""Geography helpers: zones, bounding boxes and distances. No network access here."""

import difflib
import math
import re
from dataclasses import dataclass

EARTH_RADIUS_KM = 6371.0
KM_PER_DEG_LAT = 111.32

_COORDS = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[,;\s]\s*([+-]?\d+(?:\.\d+)?)\s*$")


@dataclass(frozen=True)
class Bounds:
    north: float
    south: float
    west: float
    east: float

    def to_fr24(self) -> str:
        """FR24's bounds parameter: top latitude, bottom latitude, left longitude, right longitude."""
        return f"{self.north:.4f},{self.south:.4f},{self.west:.4f},{self.east:.4f}"


def parse_bounds(text: str) -> Bounds:
    """Parse 'N,S,W,E' (degrees) into Bounds."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Bounds must be 'north,south,west,east', got '{text}'.")
    try:
        north, south, west, east = (float(p) for p in parts)
    except ValueError:
        raise ValueError(f"Bounds must be four numbers, got '{text}'.") from None
    if not (-90 <= south < north <= 90):
        raise ValueError("Bounds need -90 <= south < north <= 90.")
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise ValueError("Bound longitudes must be within -180..180.")
    return Bounds(north, south, west, east)


def parse_point(text: str) -> tuple[float, float] | None:
    """Return (lat, lon) for '51.47,-0.45', or None when the text is not a coordinate pair."""
    match = _COORDS.match(text)
    if not match:
        return None
    lat, lon = float(match.group(1)), float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Coordinates out of range: '{text}'.")
    return lat, lon


def bounds_around(lat: float, lon: float, radius_km: float) -> Bounds:
    """Smallest lat/lon box containing the circle of `radius_km` around a point."""
    dlat = radius_km / KM_PER_DEG_LAT
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    dlon = min(radius_km / (KM_PER_DEG_LAT * cos_lat), 180.0)
    return Bounds(
        north=min(lat + dlat, 90.0),
        south=max(lat - dlat, -90.0),
        west=max(lon - dlon, -180.0),
        east=min(lon + dlon, 180.0),
    )


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle (haversine) distance."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def flatten_zones(zones: dict, prefix: str = "") -> dict[str, dict]:
    """{'europe': {..., 'subzones': {'uk': {...}}}} -> {'europe': {...}, 'europe.uk': {...}}."""
    flat: dict[str, dict] = {}
    for name, zone in zones.items():
        if not isinstance(zone, dict) or "tl_y" not in zone:
            continue
        path = f"{prefix}{name}"
        flat[path] = zone
        flat.update(flatten_zones(zone.get("subzones", {}), prefix=f"{path}."))
    return flat


def zone_bounds(zone: dict) -> Bounds:
    return Bounds(north=zone["tl_y"], south=zone["br_y"], west=zone["tl_x"], east=zone["br_x"])


def resolve_zone(name: str, zones: dict) -> tuple[str, Bounds]:
    """Find a zone by full dotted path ('europe.uk.london') or by unique leaf name ('london')."""
    flat = flatten_zones(zones)
    key = name.strip().lower()
    if key in flat:
        return key, zone_bounds(flat[key])

    leaf_matches = [path for path in flat if path.rsplit(".", 1)[-1] == key]
    if len(leaf_matches) == 1:
        return leaf_matches[0], zone_bounds(flat[leaf_matches[0]])
    if len(leaf_matches) > 1:
        raise ValueError(f"Zone '{name}' is ambiguous: {', '.join(leaf_matches)}.")

    suggestions = difflib.get_close_matches(key, list(flat), n=3, cutoff=0.5)
    hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
    raise ValueError(f"Unknown zone '{name}'.{hint} Run 'fli zones' to list them.")

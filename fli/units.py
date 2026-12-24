"""Unit conversion, parsing of user-supplied values, and human formatting.

Internally every value stays in Flightradar24's own units: feet, knots, feet per
minute, and kilometres for distances we compute. Conversion happens only at the
edges: when parsing a filter value and when rendering a table or CSV cell.
"""

import re
from enum import Enum

FT_TO_M = 0.3048
KT_TO_KMH = 1.852
FPM_TO_MS = 0.00508
KM_PER_NM = 1.852
KM_PER_MI = 1.609344
MPH_TO_KT = 0.868976


class Units(str, Enum):
    AVIATION = "aviation"
    METRIC = "metric"


_VALUE = re.compile(r"^\s*([+-]?\d+(?:[.,]\d+)?)\s*([a-z/]*)\s*$", re.IGNORECASE)


def _split(text: str, what: str) -> tuple[float, str]:
    match = _VALUE.match(text.replace("_", ""))
    if not match:
        raise ValueError(f"Cannot read {what} '{text}'.")
    number, unit = match.groups()
    return float(number.replace(",", ".")), unit.lower()


def parse_altitude(text: str, units: Units) -> float:
    """Return feet. Accepts FL350, 35000ft, 10000m, or a bare number in `units`."""
    stripped = text.strip().upper()
    if stripped.startswith("FL"):
        try:
            return float(stripped[2:]) * 100
        except ValueError:
            raise ValueError(f"Cannot read flight level '{text}'.") from None
    value, unit = _split(text, "altitude")
    if unit in ("ft", "feet", "'"):
        return value
    if unit in ("m", "meter", "meters", "metre", "metres"):
        return value / FT_TO_M
    if unit == "":
        return value if units is Units.AVIATION else value / FT_TO_M
    raise ValueError(f"Unknown altitude unit '{unit}' in '{text}'. Use FL, ft or m.")


def parse_speed(text: str, units: Units) -> float:
    """Return knots. Accepts 450kt, 800kmh, 500mph, or a bare number in `units`."""
    value, unit = _split(text, "speed")
    if unit in ("kt", "kts", "kn", "knot", "knots"):
        return value
    if unit in ("kmh", "km/h", "kph"):
        return value / KT_TO_KMH
    if unit == "mph":
        return value * MPH_TO_KT
    if unit == "":
        return value if units is Units.AVIATION else value / KT_TO_KMH
    raise ValueError(f"Unknown speed unit '{unit}' in '{text}'. Use kt, kmh or mph.")


def parse_distance(text: str, units: Units) -> float:
    """Return kilometres. Accepts 50km, 30nm, 20mi, or a bare number (nm in aviation, km in metric)."""
    value, unit = _split(text, "distance")
    if value <= 0:
        raise ValueError(f"Distance must be positive, got '{text}'.")
    if unit == "km":
        return value
    if unit in ("nm", "nmi"):
        return value * KM_PER_NM
    if unit in ("mi", "sm"):
        return value * KM_PER_MI
    if unit == "m":
        return value / 1000
    if unit == "":
        return value * KM_PER_NM if units is Units.AVIATION else value
    raise ValueError(f"Unknown distance unit '{unit}' in '{text}'. Use km, nm or mi.")


# --- conversion to the display unit -------------------------------------------------

def altitude(ft: float, units: Units) -> float:
    return ft if units is Units.AVIATION else ft * FT_TO_M


def speed(kt: float, units: Units) -> float:
    return kt if units is Units.AVIATION else kt * KT_TO_KMH


def vspeed(fpm: float, units: Units) -> float:
    return fpm if units is Units.AVIATION else fpm * FPM_TO_MS


def distance(km: float, units: Units) -> float:
    return km / KM_PER_NM if units is Units.AVIATION else km


def unit_label(kind: str, units: Units) -> str:
    aviation = units is Units.AVIATION
    return {
        "altitude": "ft" if aviation else "m",
        "speed": "kt" if aviation else "km/h",
        "vspeed": "fpm" if aviation else "m/s",
        "distance": "nm" if aviation else "km",
    }[kind]

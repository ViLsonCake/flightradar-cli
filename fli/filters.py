"""Filtering for live flights and airport boards.

`FlightQuery` holds what can be sent to FR24 (it shrinks the response and keeps
us under the feed's result cap). `FlightFilter` and `BoardFilter` run locally on
the parsed models, for everything FR24 cannot filter on.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from fnmatch import fnmatchcase
from typing import Any

from fli import lookups
from fli.geo import Bounds
from fli.models import BoardEntry, LiveFlight

_GLOB_CHARS = frozenset("*?[")
MAX_EXPANDED_TYPES = 200  # FR24 takes 100+ comma-separated codes in one request


def split_values(values: Iterable[str] | None) -> list[str]:
    """['BAW,DLH', 'afr'] -> ['BAW', 'DLH', 'AFR'], order kept, duplicates dropped."""
    out: list[str] = []
    for value in values or ():
        for part in value.split(","):
            part = part.strip().upper()
            if part and part not in out:
                out.append(part)
    return out


def is_glob(value: str) -> bool:
    return any(ch in _GLOB_CHARS for ch in value)


def expand_types(types: list[str]) -> list[str]:
    """Turn type globs into concrete ICAO codes from the bundled table ('B74*' -> B741, B742, ...).

    FR24 filters types server-side only by exact code, and an unfiltered feed is
    capped, so filtering a glob locally would miss flights. Globs that match
    nothing, or too many codes for one request, are kept for the local filter.
    """
    if not any(is_glob(t) for t in types):
        return types
    expanded: list[str] = []
    for t in types:
        if not is_glob(t):
            expanded.append(t)
            continue
        matches = [code for code in lookups.aircraft_types() if fnmatchcase(code, t)]
        if not matches or len(expanded) + len(matches) > MAX_EXPANDED_TYPES:
            return types
        expanded.extend(matches)
    return list(dict.fromkeys(expanded))


def aircraft_codes(families: Iterable[str] | None = None, codes: Iterable[str] | None = None, *,
                   wide_body: bool = False, narrow_body: bool = False) -> list[str]:
    """Combine --type (family names), --code (ICAO codes or globs), --wide-body and
    --narrow-body into one list of type codes. A flight matching any of them passes.

    Raises ValueError for an unknown family name.
    """
    out: list[str] = []
    for value in families or ():
        for name in value.split(","):
            if name.strip():
                out.extend(lookups.find_family(name.strip()).codes)
    if wide_body:
        out.extend(lookups.category_codes(lookups.WIDE_BODY))
    if narrow_body:
        out.extend(lookups.category_codes(lookups.NARROW_BODY))
    out.extend(expand_types(split_values(codes)))
    return list(dict.fromkeys(out))


def _matches_any(value: str | None, patterns: Sequence[str], *, normalize: Callable[[str], str] = str.upper) -> bool:
    if value is None:
        return False
    candidate = normalize(value)
    return any(fnmatchcase(candidate, normalize(p)) for p in patterns)


def _reg_normal(reg: str) -> str:
    return reg.upper().replace("-", "")


# --- live flights -------------------------------------------------------------------

@dataclass
class FlightQuery:
    airlines: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    registrations: list[str] = field(default_factory=list)
    bounds: Bounds | None = None
    on_ground: bool = False
    airborne: bool = False
    vehicles: bool = False
    gliders: bool = False

    def get_flights_kwargs(self) -> dict[str, Any]:
        """Arguments for FlightRadar24API.get_flights(). Globs are left to the client-side filter."""
        kwargs: dict[str, Any] = {}
        if self.airlines:
            kwargs["airline"] = ",".join(self.airlines)
        if self.types and not any(is_glob(t) for t in self.types):
            kwargs["aircraft_type"] = ",".join(self.types)
        if self.registrations and not any(is_glob(r) for r in self.registrations):
            kwargs["registration"] = ",".join(self.registrations)
        if self.bounds is not None:
            kwargs["bounds"] = self.bounds.to_fr24()
        return kwargs

    def tracker_config(self) -> dict[str, str]:
        """Options for set_flight_tracker_config(); FR24 expects '0'/'1' strings."""
        return {
            "gnd": "0" if self.airborne else "1",
            "air": "0" if self.on_ground else "1",
            "vehicles": "1" if self.vehicles else "0",
            "gliders": "1" if self.gliders else "0",
        }


@dataclass
class FlightFilter:
    types: list[str] = field(default_factory=list)
    registrations: list[str] = field(default_factory=list)
    callsigns: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    squawks: list[str] = field(default_factory=list)
    origins: list[str] = field(default_factory=list)
    destinations: list[str] = field(default_factory=list)
    min_altitude: float | None = None  # ft
    max_altitude: float | None = None  # ft
    min_speed: float | None = None     # kt
    max_speed: float | None = None     # kt
    max_distance_km: float | None = None
    on_ground: bool | None = None      # True: only on ground, False: only airborne

    def matches(self, f: LiveFlight) -> bool:
        checks = (
            not self.types or _matches_any(f.aircraft_code, self.types),
            not self.registrations or _matches_any(f.registration, self.registrations, normalize=_reg_normal),
            not self.callsigns or _matches_any(f.callsign, self.callsigns),
            not self.numbers or _matches_any(f.flight, self.numbers),
            not self.squawks or (f.squawk is not None and f.squawk in self.squawks),
            not self.origins or (f.origin or "").upper() in self.origins,
            not self.destinations or (f.destination or "").upper() in self.destinations,
            _in_range(f.altitude, self.min_altitude, self.max_altitude),
            _in_range(f.ground_speed, self.min_speed, self.max_speed),
            self.max_distance_km is None or (f.distance_km is not None and f.distance_km <= self.max_distance_km),
            self.on_ground is None or f.on_ground == self.on_ground,
        )
        return all(checks)


def _in_range(value: float | None, low: float | None, high: float | None) -> bool:
    if low is None and high is None:
        return True
    if value is None:
        return False
    return (low is None or value >= low) and (high is None or value <= high)


class SortKey(str, Enum):
    ALTITUDE = "altitude"
    SPEED = "speed"
    VSPEED = "vspeed"
    DISTANCE = "distance"
    CALLSIGN = "callsign"
    FLIGHT = "flight"
    REGISTRATION = "registration"
    TYPE = "type"
    AIRLINE = "airline"
    ORIGIN = "origin"
    DESTINATION = "destination"


_SORT_FIELDS = {
    SortKey.ALTITUDE: "altitude",
    SortKey.SPEED: "ground_speed",
    SortKey.VSPEED: "vertical_speed",
    SortKey.DISTANCE: "distance_km",
    SortKey.CALLSIGN: "callsign",
    SortKey.FLIGHT: "flight",
    SortKey.REGISTRATION: "registration",
    SortKey.TYPE: "aircraft_code",
    SortKey.AIRLINE: "airline_icao",
    SortKey.ORIGIN: "origin",
    SortKey.DESTINATION: "destination",
}


def sort_rows(rows: list[Any], key: SortKey, reverse: bool = False) -> list[Any]:
    """Sort by a field; rows missing the value always go last."""
    attr = _SORT_FIELDS[key]
    present = [r for r in rows if getattr(r, attr) is not None]
    missing = [r for r in rows if getattr(r, attr) is None]
    present.sort(key=lambda r: getattr(r, attr), reverse=reverse)
    return present + missing


# --- airport boards -----------------------------------------------------------------

@dataclass
class BoardFilter:
    types: list[str] = field(default_factory=list)
    airlines: list[str] = field(default_factory=list)
    origins: list[str] = field(default_factory=list)
    destinations: list[str] = field(default_factory=list)
    registrations: list[str] = field(default_factory=list)
    statuses: list[str] = field(default_factory=list)
    live_only: bool = False

    @property
    def active(self) -> bool:
        return bool(self.types or self.airlines or self.origins or self.destinations or self.registrations
                    or self.statuses or self.live_only)

    def matches(self, e: BoardEntry) -> bool:
        checks = (
            not self.types or _matches_any(e.aircraft_code, self.types),
            not self.airlines or any(_airline_matches(e, a) for a in self.airlines),
            not self.origins or any(c in (e.origin_iata, e.origin_icao) for c in self.origins),
            not self.destinations or any(c in (e.destination_iata, e.destination_icao) for c in self.destinations),
            not self.registrations or _matches_any(e.registration, self.registrations, normalize=_reg_normal),
            not self.statuses or any(_status_matches(e, s) for s in self.statuses),
            not self.live_only or e.live,
        )
        return all(checks)


def _airline_matches(e: BoardEntry, wanted: str) -> bool:
    wanted = wanted.upper()
    if wanted in ((e.airline_icao or "").upper(), (e.airline_iata or "").upper()):
        return True
    name = (e.airline or "").upper()
    return fnmatchcase(name, wanted) if is_glob(wanted) else bool(name) and wanted in name


def _status_matches(e: BoardEntry, wanted: str) -> bool:
    wanted = wanted.lower()
    # FR24 spells it "canceled"; accept the British spelling too.
    variants = {wanted, wanted.replace("cancelled", "canceled")}
    haystack = f"{e.status or ''} {e.status_kind or ''}".lower()
    return any(v in haystack for v in variants)

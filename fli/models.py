"""Result models: plain dataclasses built from FR24 payloads.

Each model normalises FR24's quirks (the "N/A" sentinel, empty strings, 0/1
flags) into None/bool, keeps FR24's units (ft, kt, fpm, Unix time), and declares
the columns `output.emit()` can show: COLUMNS (specs) and DEFAULT (shown when
the user passes no --columns). Every dataclass field is also selectable.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar

from rich.markup import escape

from fli import lookups
from fli.output import Column, Kind, fmt_time, format_value
from fli.units import Units

_MISSING = ("N/A", "", None)


def clean(value: Any) -> Any:
    return None if value in _MISSING else value


def dig(data: Any, *path: str) -> Any:
    """Nested dict access that tolerates None and non-dict values anywhere on the path."""
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return clean(data)


def _int(value: Any) -> int | None:
    value = clean(value)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _upper(value: Any) -> str | None:
    value = clean(value)
    return str(value).upper() if value is not None else None


def utc_offset_text(seconds: int | None) -> str | None:
    if not isinstance(seconds, (int, float)):
        return None
    sign = "+" if seconds >= 0 else "-"
    minutes = abs(int(seconds)) // 60
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def local_datetime(ts: int | None, offset: int | None, abbr: str | None = None) -> str | None:
    if not isinstance(ts, (int, float)) or ts <= 0:
        return None
    moment = datetime.fromtimestamp(ts, timezone(timedelta(seconds=offset or 0)))
    return f"{moment:%a %d %b %H:%M} {abbr or utc_offset_text(offset) or 'UTC'}"


_STATUS_COLORS = {"green": "green", "yellow": "yellow", "red": "red", "gray": "dim", "grey": "dim"}


def _status_markup(text: str | None, icon: str | None) -> str | None:
    if not text:
        return None
    color = _STATUS_COLORS.get((icon or "").lower())
    return f"[{color}]{escape(text)}[/]" if color else escape(text)


def _name_with_code(name: str | None, code: str | None) -> str | None:
    if name and code:
        return f"{escape(name)} ({escape(code)})"
    return escape(name or code) if (name or code) else None


class Model:
    COLUMNS: ClassVar[tuple[Column, ...]] = ()
    DEFAULT: ClassVar[tuple[str, ...]] = ()


# --- live flights -------------------------------------------------------------------

@dataclass
class LiveFlight(Model):
    id: str
    callsign: str | None
    flight: str | None
    registration: str | None
    aircraft_code: str | None
    aircraft: str | None
    airline_icao: str | None
    airline_iata: str | None
    airline: str | None
    origin: str | None
    destination: str | None
    altitude: int | None
    ground_speed: int | None
    vertical_speed: int | None
    heading: int | None
    latitude: float | None
    longitude: float | None
    squawk: str | None
    on_ground: bool
    icao_24bit: str | None
    timestamp: int | None
    distance_km: float | None = None
    status: str | None = None
    origin_name: str | None = None
    destination_name: str | None = None

    COLUMNS: ClassVar = (
        Column("callsign", "Callsign"),
        Column("flight", "Flight"),
        Column("registration", "Reg"),
        Column("aircraft_code", "Type"),
        Column("aircraft", "Aircraft"),
        Column("airline", "Airline", render=lambda r, u: escape(r.airline or r.airline_icao or "") or None),
        Column("origin", "From"),
        Column("destination", "To"),
        Column("altitude", "Alt", Kind.ALTITUDE),
        Column("ground_speed", "GS", Kind.SPEED),
        Column("vertical_speed", "VS", Kind.VSPEED),
        Column("heading", "Hdg", Kind.HEADING),
        Column("latitude", "Lat", Kind.COORD),
        Column("longitude", "Lon", Kind.COORD),
        Column("distance_km", "Dist", Kind.DISTANCE),
        Column("squawk", "Squawk"),
        Column("on_ground", "Ground", Kind.BOOL),
        Column("timestamp", "Updated", Kind.TIME),
        Column("icao_24bit", "Hex"),
        Column("status", "Status"),
        Column("origin_name", "Origin"),
        Column("destination_name", "Destination"),
    )
    DEFAULT: ClassVar = ("callsign", "flight", "registration", "aircraft_code", "aircraft", "airline",
                         "origin", "destination", "altitude", "ground_speed", "vertical_speed", "heading")

    @classmethod
    def from_fr24(cls, flight: Any) -> "LiveFlight":
        code = _upper(flight.aircraft_code)
        airline_icao = _upper(flight.airline_icao)
        return cls(
            id=flight.id,
            callsign=clean(flight.callsign),
            flight=clean(flight.number),
            registration=clean(flight.registration),
            aircraft_code=code,
            aircraft=lookups.aircraft_name(code),
            airline_icao=airline_icao,
            airline_iata=clean(flight.airline_iata),
            airline=lookups.airline_name(airline_icao),
            origin=clean(flight.origin_airport_iata),
            destination=clean(flight.destination_airport_iata),
            altitude=_int(flight.altitude),
            ground_speed=_int(flight.ground_speed),
            vertical_speed=_int(flight.vertical_speed),
            heading=_int(flight.heading),
            latitude=clean(flight.latitude),
            longitude=clean(flight.longitude),
            squawk=clean(flight.squawk),
            on_ground=bool(_int(flight.on_ground)),
            icao_24bit=clean(flight.icao_24bit),
            timestamp=_int(flight.time),
        )

    def apply_details(self, details: dict) -> None:
        """Fill names and status from get_flight_details(); FR24's own names win over lookups."""
        self.aircraft = dig(details, "aircraft", "model", "text") or self.aircraft
        self.airline = dig(details, "airline", "name") or self.airline
        self.status = dig(details, "status", "text")
        self.origin_name = dig(details, "airport", "origin", "name")
        self.destination_name = dig(details, "airport", "destination", "name")


# --- airports -----------------------------------------------------------------------

@dataclass
class Runway(Model):
    name: str | None
    length: int | None
    surface: str | None

    COLUMNS: ClassVar = (Column("name", "Runway"), Column("length", "Length", Kind.ALTITUDE),
                         Column("surface", "Surface"))


@dataclass
class AirportInfo(Model):
    iata: str | None
    icao: str | None
    name: str | None
    city: str | None = None
    country: str | None = None
    country_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    elevation: int | None = None
    timezone: str | None = None
    utc_offset: str | None = None
    website: str | None = None
    # --details only
    wikipedia: str | None = None
    rating: float | None = None
    reviews: int | None = None
    aircraft_on_ground: int | None = None
    arrivals_delay_index: float | None = None
    departures_delay_index: float | None = None
    runways: list[Runway] = field(default_factory=list)

    COLUMNS: ClassVar = (
        Column("iata", "IATA"),
        Column("icao", "ICAO"),
        Column("name", "Name"),
        Column("city", "City"),
        Column("country", "Country"),
        Column("country_code", "Country code"),
        Column("latitude", "Latitude", Kind.COORD),
        Column("longitude", "Longitude", Kind.COORD),
        Column("elevation", "Elevation", Kind.ALTITUDE),
        Column("timezone", "Timezone", render=lambda r, u: escape(
            f"{r.timezone} (UTC{r.utc_offset})" if r.timezone and r.utc_offset else (r.timezone or "")) or None),
        Column("utc_offset", "UTC offset"),
        Column("website", "Website"),
        Column("wikipedia", "Wikipedia"),
        Column("rating", "Rating", Kind.FLOAT, render=lambda r, u: (
            f"{r.rating:.2f} / 5 ({r.reviews:,} reviews)" if r.rating and r.reviews else
            format_value(r.rating, Kind.FLOAT, u))),
        Column("reviews", "Reviews", Kind.INT),
        Column("aircraft_on_ground", "Aircraft on ground", Kind.INT),
        Column("arrivals_delay_index", "Arrival delay index", Kind.FLOAT),
        Column("departures_delay_index", "Departure delay index", Kind.FLOAT),
        Column("runways", "Runways", render=lambda r, u: escape(", ".join(w.name for w in r.runways if w.name))
               or None),
    )
    DEFAULT: ClassVar = ("iata", "icao", "name", "city", "country", "latitude", "longitude", "elevation",
                         "timezone", "website")
    DETAILS: ClassVar = (*DEFAULT, "wikipedia", "rating", "aircraft_on_ground", "arrivals_delay_index",
                         "departures_delay_index", "runways")
    LIST: ClassVar = ("iata", "icao", "name", "country")

    @classmethod
    def from_fr24(cls, airport: Any) -> "AirportInfo":
        """From the library's Airport object (get_airport / get_airports)."""
        get = lambda name: clean(getattr(airport, name, None))  # noqa: E731
        offset = get("timezone_offset")
        return cls(
            iata=get("iata"),
            icao=get("icao"),
            name=get("name"),
            city=get("city"),
            country=get("country"),
            country_code=get("country_code"),
            latitude=get("latitude"),
            longitude=get("longitude"),
            elevation=_int(get("altitude")),
            timezone=get("timezone_name"),
            utc_offset=utc_offset_text(offset),
            website=get("website"),
        )

    @classmethod
    def from_details(cls, result: dict) -> "AirportInfo":
        """From get_airport_details()' raw response."""
        plugin = dig(result, "airport", "pluginData") or {}
        details = plugin.get("details") or {}
        offset = dig(details, "timezone", "offset")
        return cls(
            iata=dig(details, "code", "iata"),
            icao=dig(details, "code", "icao"),
            name=dig(details, "name"),
            city=dig(details, "position", "region", "city"),
            country=dig(details, "position", "country", "name"),
            country_code=dig(details, "position", "country", "code"),
            latitude=dig(details, "position", "latitude"),
            longitude=dig(details, "position", "longitude"),
            elevation=_int(dig(details, "position", "elevation")),
            timezone=dig(details, "timezone", "name"),
            utc_offset=utc_offset_text(offset),
            website=dig(details, "url", "homepage"),
            wikipedia=dig(details, "url", "wikipedia"),
            rating=dig(plugin, "flightdiary", "ratings", "avg"),
            reviews=_int(dig(plugin, "flightdiary", "ratings", "total")),
            aircraft_on_ground=_int(dig(plugin, "aircraftCount", "onGround", "total")),
            arrivals_delay_index=dig(details, "delayIndex", "arrivals"),
            departures_delay_index=dig(details, "delayIndex", "departures"),
            runways=[
                Runway(name=clean(r.get("name")), length=_int(dig(r, "length", "ft")),
                       surface=dig(r, "surface", "name"))
                for r in plugin.get("runways") or [] if isinstance(r, dict)
            ],
        )


@dataclass
class BoardEntry(Model):
    """One row of an airport's arrivals or departures board."""

    direction: str  # "arrival" | "departure"
    id: str | None
    flight: str | None
    callsign: str | None
    status: str | None
    status_kind: str | None
    status_color: str | None
    live: bool
    aircraft_code: str | None
    aircraft: str | None
    registration: str | None
    airline: str | None
    airline_icao: str | None
    airline_iata: str | None
    origin_iata: str | None
    origin_icao: str | None
    origin_name: str | None
    origin_city: str | None
    destination_iata: str | None
    destination_icao: str | None
    destination_name: str | None
    destination_city: str | None
    scheduled_departure: int | None
    scheduled_arrival: int | None
    actual_departure: int | None
    actual_arrival: int | None
    estimated_departure: int | None
    estimated_arrival: int | None
    tz_offset: int | None  # UTC offset of the board's airport, for local times

    @property
    def scheduled(self) -> int | None:
        return self.scheduled_arrival if self.direction == "arrival" else self.scheduled_departure

    @property
    def expected(self) -> int | None:
        if self.direction == "arrival":
            return self.actual_arrival or self.estimated_arrival
        return self.actual_departure or self.estimated_departure

    COLUMNS: ClassVar = (
        Column("scheduled_arrival", "Sched", Kind.TIME, render=lambda r, u: fmt_time(r.scheduled_arrival, r.tz_offset)),
        Column("scheduled_departure", "Sched", Kind.TIME,
               render=lambda r, u: fmt_time(r.scheduled_departure, r.tz_offset)),
        Column("actual_arrival", "Landed", Kind.TIME, render=lambda r, u: fmt_time(r.actual_arrival, r.tz_offset)),
        Column("actual_departure", "Departed", Kind.TIME,
               render=lambda r, u: fmt_time(r.actual_departure, r.tz_offset)),
        Column("estimated_arrival", "Est", Kind.TIME, render=lambda r, u: fmt_time(r.estimated_arrival, r.tz_offset)),
        Column("estimated_departure", "Est", Kind.TIME,
               render=lambda r, u: fmt_time(r.estimated_departure, r.tz_offset)),
        Column("flight", "Flight"),
        Column("callsign", "Callsign"),
        Column("origin_iata", "From"),
        Column("origin_name", "Origin", render=lambda r, u: escape(r.origin_city or r.origin_name or "") or None),
        Column("destination_iata", "To"),
        Column("destination_name", "Destination",
               render=lambda r, u: escape(r.destination_city or r.destination_name or "") or None),
        Column("airline", "Airline"),
        Column("aircraft_code", "Type"),
        Column("aircraft", "Aircraft"),
        Column("registration", "Reg"),
        Column("status", "Status", render=lambda r, u: _status_markup(r.status, r.status_color)),
        Column("live", "Live", Kind.BOOL),
    )
    ARRIVALS: ClassVar = ("scheduled_arrival", "flight", "origin_iata", "origin_name", "airline",
                          "aircraft_code", "aircraft", "registration", "status")
    DEPARTURES: ClassVar = ("scheduled_departure", "flight", "destination_iata", "destination_name", "airline",
                            "aircraft_code", "aircraft", "registration", "status")

    @classmethod
    def from_fr24(cls, row: dict, direction: str) -> "BoardEntry":
        f = row.get("flight") or {}
        here = "destination" if direction == "arrival" else "origin"
        code = _upper(dig(f, "aircraft", "model", "code"))
        airline_icao = dig(f, "airline", "code", "icao")
        flight_id = dig(f, "identification", "id")
        return cls(
            direction=direction,
            id=flight_id,
            flight=dig(f, "identification", "number", "default"),
            callsign=dig(f, "identification", "callsign"),
            status=dig(f, "status", "text"),
            status_kind=dig(f, "status", "generic", "status", "text"),
            status_color=dig(f, "status", "icon"),
            live=bool(dig(f, "status", "live")),
            aircraft_code=code,
            aircraft=dig(f, "aircraft", "model", "text") or lookups.aircraft_name(code),
            registration=dig(f, "aircraft", "registration"),
            airline=dig(f, "airline", "name") or lookups.airline_name(airline_icao),
            airline_icao=airline_icao,
            airline_iata=dig(f, "airline", "code", "iata"),
            origin_iata=dig(f, "airport", "origin", "code", "iata"),
            origin_icao=dig(f, "airport", "origin", "code", "icao"),
            origin_name=dig(f, "airport", "origin", "name"),
            origin_city=dig(f, "airport", "origin", "position", "region", "city"),
            destination_iata=dig(f, "airport", "destination", "code", "iata"),
            destination_icao=dig(f, "airport", "destination", "code", "icao"),
            destination_name=dig(f, "airport", "destination", "name"),
            destination_city=dig(f, "airport", "destination", "position", "region", "city"),
            scheduled_departure=_int(dig(f, "time", "scheduled", "departure")),
            scheduled_arrival=_int(dig(f, "time", "scheduled", "arrival")),
            actual_departure=_int(dig(f, "time", "real", "departure")),
            actual_arrival=_int(dig(f, "time", "real", "arrival")),
            estimated_departure=_int(dig(f, "time", "estimated", "departure")),
            estimated_arrival=_int(dig(f, "time", "estimated", "arrival")),
            tz_offset=_int(dig(f, "airport", here, "timezone", "offset")),
        )


@dataclass
class Weather(Model):
    airport: str
    metar: str | None
    observed: int | None
    flight_category: str | None
    condition: str | None
    temperature_c: int | None
    dewpoint_c: int | None
    humidity: int | None
    pressure_hpa: int | None
    wind_direction: int | None
    wind_speed: int | None
    wind_text: str | None
    visibility_km: float | None
    elevation: int | None

    COLUMNS: ClassVar = (
        Column("airport", "Airport"),
        Column("observed", "Observed", Kind.DATETIME),
        Column("metar", "METAR"),
        Column("flight_category", "Category"),
        Column("condition", "Sky"),
        Column("temperature_c", "Temperature", render=lambda r, u: f"{r.temperature_c} °C"
               if r.temperature_c is not None else None),
        Column("dewpoint_c", "Dew point", render=lambda r, u: f"{r.dewpoint_c} °C" if r.dewpoint_c is not None
               else None),
        Column("humidity", "Humidity", render=lambda r, u: f"{r.humidity}%" if r.humidity is not None else None),
        Column("pressure_hpa", "Pressure", render=lambda r, u: f"{r.pressure_hpa} hPa"
               if r.pressure_hpa is not None else None),
        Column("wind_speed", "Wind", Kind.SPEED, render=lambda r, u: _wind(r, u)),
        Column("wind_direction", "Wind direction", Kind.HEADING),
        Column("wind_text", "Wind strength"),
        Column("visibility_km", "Visibility", Kind.FLOAT, render=lambda r, u: _visibility(r.visibility_km)),
        Column("elevation", "Elevation", Kind.ALTITUDE),
    )
    DEFAULT: ClassVar = ("airport", "observed", "metar", "flight_category", "condition", "temperature_c",
                         "dewpoint_c", "humidity", "pressure_hpa", "wind_speed", "visibility_km")

    @classmethod
    def from_details(cls, code: str, result: dict) -> "Weather":
        w = dig(result, "airport", "pluginData", "weather") or {}
        visibility = dig(w, "sky", "visibility", "km")
        # FR24 reports "10 km or more" (METAR 9999) as a huge sentinel number.
        if isinstance(visibility, (int, float)) and visibility > 1000:
            visibility = 10.0
        return cls(
            airport=code.upper(),
            metar=dig(w, "metar"),
            observed=_int(dig(w, "time")),
            flight_category=dig(w, "flight", "category"),
            condition=dig(w, "sky", "condition", "text"),
            temperature_c=_int(dig(w, "temp", "celsius")),
            dewpoint_c=_int(dig(w, "dewpoint", "celsius")),
            humidity=_int(dig(w, "humidity")),
            pressure_hpa=_int(dig(w, "pressure", "hpa")) or _int(dig(w, "qnh")),
            wind_direction=_int(dig(w, "wind", "direction", "degree")),
            wind_speed=_int(dig(w, "wind", "speed", "kts")),
            wind_text=dig(w, "wind", "speed", "text"),
            visibility_km=visibility,
            elevation=_int(dig(w, "elevation", "ft")),
        )


def _wind(r: Weather, units: Units) -> str | None:
    if r.wind_speed is None:
        return None
    speed = format_value(r.wind_speed, Kind.SPEED, units, with_unit=True)
    direction = f"{r.wind_direction:03d}° " if r.wind_direction is not None else ""
    return f"{direction}{speed}" + (f" ({escape(r.wind_text)})" if r.wind_text else "")


def _visibility(km: float | None) -> str | None:
    if km is None:
        return None
    return "10+ km" if km >= 10 else f"{km:g} km"


# --- single flight ------------------------------------------------------------------

@dataclass
class TrailPoint(Model):
    timestamp: int | None
    latitude: float | None
    longitude: float | None
    altitude: int | None
    ground_speed: int | None
    heading: int | None

    COLUMNS: ClassVar = (
        Column("timestamp", "Time", Kind.DATETIME),
        Column("latitude", "Lat", Kind.COORD),
        Column("longitude", "Lon", Kind.COORD),
        Column("altitude", "Alt", Kind.ALTITUDE),
        Column("ground_speed", "GS", Kind.SPEED),
        Column("heading", "Hdg", Kind.HEADING),
    )

    @classmethod
    def from_fr24(cls, p: dict) -> "TrailPoint":
        return cls(timestamp=_int(p.get("ts")), latitude=clean(p.get("lat")), longitude=clean(p.get("lng")),
                   altitude=_int(p.get("alt")), ground_speed=_int(p.get("spd")), heading=_int(p.get("hd")))


def _airport_line(iata: str | None, icao: str | None, name: str | None) -> str | None:
    codes = " / ".join(c for c in (iata, icao) if c)
    if not codes and not name:
        return None
    return escape(f"{codes}  {name}" if codes and name else codes or name)


def _times_line(r: "FlightDetails", leg: str) -> str | None:
    offset = getattr(r, f"{'origin' if leg == 'departure' else 'destination'}_tz_offset")
    abbr = getattr(r, f"{'origin' if leg == 'departure' else 'destination'}_tz_abbr")
    parts = []
    for label, attr in (("scheduled", "scheduled"), ("actual", "actual"), ("estimated", "estimated")):
        text = local_datetime(getattr(r, f"{attr}_{leg}"), offset, abbr)
        if text:
            parts.append(f"{text} {label}")
    return "\n".join(parts) or None


@dataclass
class FlightDetails(Model):
    id: str
    flight: str | None
    callsign: str | None
    status: str | None
    status_color: str | None
    live: bool
    aircraft_code: str | None
    aircraft: str | None
    registration: str | None
    airline: str | None
    airline_icao: str | None
    airline_iata: str | None
    origin_iata: str | None
    origin_icao: str | None
    origin_name: str | None
    origin_tz_offset: int | None
    origin_tz_abbr: str | None
    destination_iata: str | None
    destination_icao: str | None
    destination_name: str | None
    destination_tz_offset: int | None
    destination_tz_abbr: str | None
    scheduled_departure: int | None
    scheduled_arrival: int | None
    actual_departure: int | None
    actual_arrival: int | None
    estimated_departure: int | None
    estimated_arrival: int | None
    latitude: float | None
    longitude: float | None
    altitude: int | None
    ground_speed: int | None
    heading: int | None
    position_time: int | None

    COLUMNS: ClassVar = (
        Column("flight", "Flight"),
        Column("callsign", "Callsign"),
        Column("id", "FR24 id"),
        Column("status", "Status", render=lambda r, u: _status_markup(r.status, r.status_color)),
        Column("airline", "Airline", render=lambda r, u: _name_with_code(r.airline, r.airline_icao)),
        Column("aircraft", "Aircraft", render=lambda r, u: _name_with_code(r.aircraft, r.aircraft_code)),
        Column("aircraft_code", "Type"),
        Column("registration", "Registration"),
        Column("origin_iata", "From", render=lambda r, u: _airport_line(r.origin_iata, r.origin_icao, r.origin_name)),
        Column("destination_iata", "To",
               render=lambda r, u: _airport_line(r.destination_iata, r.destination_icao, r.destination_name)),
        Column("scheduled_departure", "Departure", Kind.DATETIME, render=lambda r, u: _times_line(r, "departure")),
        Column("scheduled_arrival", "Arrival", Kind.DATETIME, render=lambda r, u: _times_line(r, "arrival")),
        Column("altitude", "Altitude", Kind.ALTITUDE),
        Column("ground_speed", "Ground speed", Kind.SPEED),
        Column("heading", "Heading", Kind.HEADING),
        Column("latitude", "Latitude", Kind.COORD),
        Column("longitude", "Longitude", Kind.COORD),
        Column("position_time", "Position at", Kind.DATETIME),
        Column("live", "Live", Kind.BOOL),
    )
    DEFAULT: ClassVar = ("flight", "callsign", "id", "status", "airline", "aircraft", "registration",
                         "origin_iata", "destination_iata", "scheduled_departure", "scheduled_arrival",
                         "altitude", "ground_speed", "heading", "latitude", "longitude", "position_time")

    @classmethod
    def from_fr24(cls, flight_id: str, d: dict) -> "FlightDetails":
        trail = d.get("trail") or []
        last = trail[0] if trail and isinstance(trail[0], dict) else {}  # FR24 lists newest first
        code = _upper(dig(d, "aircraft", "model", "code"))
        airline_icao = dig(d, "airline", "code", "icao")
        return cls(
            id=dig(d, "identification", "id") or flight_id,
            flight=dig(d, "identification", "number", "default"),
            callsign=dig(d, "identification", "callsign"),
            status=dig(d, "status", "text"),
            status_color=dig(d, "status", "icon"),
            live=bool(dig(d, "status", "live")),
            aircraft_code=code,
            aircraft=dig(d, "aircraft", "model", "text") or lookups.aircraft_name(code),
            registration=dig(d, "aircraft", "registration"),
            airline=dig(d, "airline", "name") or lookups.airline_name(airline_icao),
            airline_icao=airline_icao,
            airline_iata=dig(d, "airline", "code", "iata"),
            origin_iata=dig(d, "airport", "origin", "code", "iata"),
            origin_icao=dig(d, "airport", "origin", "code", "icao"),
            origin_name=dig(d, "airport", "origin", "name"),
            origin_tz_offset=_int(dig(d, "airport", "origin", "timezone", "offset")),
            origin_tz_abbr=dig(d, "airport", "origin", "timezone", "abbr"),
            destination_iata=dig(d, "airport", "destination", "code", "iata"),
            destination_icao=dig(d, "airport", "destination", "code", "icao"),
            destination_name=dig(d, "airport", "destination", "name"),
            destination_tz_offset=_int(dig(d, "airport", "destination", "timezone", "offset")),
            destination_tz_abbr=dig(d, "airport", "destination", "timezone", "abbr"),
            scheduled_departure=_int(dig(d, "time", "scheduled", "departure")),
            scheduled_arrival=_int(dig(d, "time", "scheduled", "arrival")),
            actual_departure=_int(dig(d, "time", "real", "departure")),
            actual_arrival=_int(dig(d, "time", "real", "arrival")),
            estimated_departure=_int(dig(d, "time", "estimated", "departure")),
            estimated_arrival=_int(dig(d, "time", "estimated", "arrival")),
            latitude=clean(last.get("lat")),
            longitude=clean(last.get("lng")),
            altitude=_int(last.get("alt")),
            ground_speed=_int(last.get("spd")),
            heading=_int(last.get("hd")),
            position_time=_int(last.get("ts")),
        )


@dataclass
class HistoryEntry(Model):
    id: str | None
    flight: str | None
    origin_iata: str | None
    origin_name: str | None
    destination_iata: str | None
    destination_name: str | None
    departure: int | None

    COLUMNS: ClassVar = (
        Column("departure", "Departed", Kind.DATETIME),
        Column("flight", "Flight"),
        Column("origin_iata", "From"),
        Column("destination_iata", "To"),
        Column("origin_name", "Origin"),
        Column("destination_name", "Destination"),
        Column("id", "FR24 id"),
    )
    DEFAULT: ClassVar = ("departure", "flight", "origin_iata", "destination_iata", "origin_name",
                         "destination_name")

    @classmethod
    def from_fr24(cls, h: dict) -> "HistoryEntry":
        return cls(
            id=dig(h, "identification", "id"),
            flight=dig(h, "identification", "number", "default"),
            origin_iata=dig(h, "airport", "origin", "code", "iata"),
            origin_name=dig(h, "airport", "origin", "name"),
            destination_iata=dig(h, "airport", "destination", "code", "iata"),
            destination_name=dig(h, "airport", "destination", "name"),
            departure=_int(dig(h, "time", "real", "departure")),
        )


def _current_flight(r: "AircraftInfo", units: Units) -> str | None:
    f = r.flight
    if f is None:
        return "not flying right now" if not r.live else None
    route = "→".join(code or "?" for code in (f.origin_iata, f.destination_iata))
    parts = [p for p in (f.flight or f.callsign, route,
                         format_value(f.altitude, Kind.ALTITUDE, units, with_unit=True),
                         format_value(f.ground_speed, Kind.SPEED, units, with_unit=True)) if p]
    return escape("  ".join(parts))


@dataclass
class AircraftInfo(Model):
    registration: str
    aircraft_code: str | None
    aircraft: str | None
    airline: str | None
    airline_icao: str | None
    icao_24bit: str | None
    live: bool
    flight: FlightDetails | None = None
    history: list[HistoryEntry] = field(default_factory=list)

    COLUMNS: ClassVar = (
        Column("registration", "Registration"),
        Column("aircraft", "Aircraft", render=lambda r, u: _name_with_code(r.aircraft, r.aircraft_code)),
        Column("aircraft_code", "Type"),
        Column("airline", "Operator", render=lambda r, u: _name_with_code(r.airline, r.airline_icao)),
        Column("icao_24bit", "Hex"),
        Column("live", "Flying", Kind.BOOL),
        Column("flight", "Current flight", render=_current_flight),
    )
    DEFAULT: ClassVar = ("registration", "aircraft", "airline", "icao_24bit", "live", "flight")


# --- reference data -----------------------------------------------------------------

@dataclass
class Airline(Model):
    icao: str
    iata: str | None
    name: str
    fleet: int | None = None

    COLUMNS: ClassVar = (Column("icao", "ICAO"), Column("iata", "IATA"), Column("name", "Name"),
                         Column("fleet", "Fleet", Kind.INT))
    DEFAULT: ClassVar = ("icao", "iata", "name", "fleet")


@dataclass
class AircraftType(Model):
    code: str
    name: str
    manufacturer: str | None
    model: str | None
    kind: str | None
    engines: int | None
    engine_type: str | None
    wtc: str | None

    COLUMNS: ClassVar = (Column("code", "Code"), Column("name", "Name"), Column("manufacturer", "Manufacturer"),
                         Column("model", "Model"), Column("kind", "Kind"), Column("engines", "Engines", Kind.INT),
                         Column("engine_type", "Engine type"), Column("wtc", "WTC"))
    DEFAULT: ClassVar = ("code", "name", "kind", "engines", "engine_type", "wtc")


@dataclass
class AircraftFamilyRow(Model):
    id: str
    name: str
    category: str
    codes: list[str]

    COLUMNS: ClassVar = (Column("id", "Family"), Column("name", "Name"), Column("category", "Category"),
                         Column("codes", "Codes", render=lambda r, _units: ", ".join(r.codes)))


@dataclass
class Zone(Model):
    path: str
    north: float
    south: float
    west: float
    east: float

    COLUMNS: ClassVar = (Column("path", "Zone"), Column("north", "North", Kind.COORD),
                         Column("south", "South", Kind.COORD), Column("west", "West", Kind.COORD),
                         Column("east", "East", Kind.COORD))


@dataclass
class SearchHit(Model):
    kind: str
    id: str | None
    label: str | None
    name: str | None
    match: str | None
    detail: dict = field(default_factory=dict)

    COLUMNS: ClassVar = (Column("kind", "Kind"), Column("id", "ID"), Column("label", "Label"),
                         Column("name", "Name"), Column("match", "Match"))
    DEFAULT: ClassVar = ("kind", "id", "label")

    @classmethod
    def from_fr24(cls, kind: str, hit: dict) -> "SearchHit":
        return cls(kind=kind, id=clean(hit.get("id")), label=clean(hit.get("label")), name=clean(hit.get("name")),
                   match=clean(hit.get("match")), detail=hit.get("detail") or {})


@dataclass
class TrackedFlight(Model):
    flight_id: str | None
    callsign: str | None
    flight: str | None
    aircraft_code: str | None
    aircraft: str | None
    origin: str | None
    origin_city: str | None
    destination: str | None
    destination_city: str | None
    squawk: str | None
    clicks: int | None

    COLUMNS: ClassVar = (
        Column("clicks", "Viewers", Kind.INT),
        Column("callsign", "Callsign"),
        Column("flight", "Flight"),
        Column("aircraft_code", "Type"),
        Column("aircraft", "Aircraft"),
        Column("origin", "From"),
        Column("origin_city", "Origin"),
        Column("destination", "To"),
        Column("destination_city", "Destination"),
        Column("squawk", "Squawk"),
        Column("flight_id", "FR24 id"),
    )
    DEFAULT: ClassVar = ("clicks", "callsign", "flight", "aircraft_code", "aircraft", "origin", "origin_city",
                         "destination", "destination_city", "squawk")

    @classmethod
    def from_fr24(cls, row: dict) -> "TrackedFlight":
        code = _upper(row.get("model"))
        return cls(
            flight_id=clean(row.get("flight_id")),
            callsign=clean(row.get("callsign")),
            flight=clean(row.get("flight")),
            aircraft_code=code,
            aircraft=clean(row.get("type")) or lookups.aircraft_name(code),
            origin=clean(row.get("from_iata")),
            origin_city=clean(row.get("from_city")),
            destination=clean(row.get("to_iata")),
            destination_city=clean(row.get("to_city")),
            squawk=clean(row.get("squawk")),
            clicks=_int(row.get("clicks")),
        )


@dataclass
class Disruption(Model):
    rank: int
    iata: str | None
    icao: str | None
    name: str | None
    city: str | None
    country: str | None
    arrivals_index: float | None
    arrivals_delay_avg_min: int | None
    arrivals_delayed: float | None
    arrivals_cancelled: float | None
    departures_index: float | None
    departures_delay_avg_min: int | None
    departures_delayed: float | None
    departures_cancelled: float | None
    weather: str | None
    temperature_c: int | None

    COLUMNS: ClassVar = (
        Column("rank", "#", Kind.INT),
        Column("iata", "IATA"),
        Column("icao", "ICAO"),
        Column("name", "Airport"),
        Column("city", "City"),
        Column("country", "Country"),
        Column("arrivals_index", "Arr idx", Kind.FLOAT),
        Column("arrivals_delay_avg_min", "Arr delay (min)", Kind.INT),
        Column("arrivals_delayed", "Arr delayed", Kind.PERCENT),
        Column("arrivals_cancelled", "Arr cancelled", Kind.PERCENT),
        Column("departures_index", "Dep idx", Kind.FLOAT),
        Column("departures_delay_avg_min", "Dep delay (min)", Kind.INT),
        Column("departures_delayed", "Dep delayed", Kind.PERCENT),
        Column("departures_cancelled", "Dep cancelled", Kind.PERCENT),
        Column("weather", "Weather"),
        Column("temperature_c", "Temp (°C)", Kind.INT),
    )
    DEFAULT: ClassVar = ("rank", "iata", "city", "arrivals_index", "arrivals_delay_avg_min", "arrivals_delayed",
                         "departures_index", "departures_delay_avg_min", "departures_delayed", "weather")

    @classmethod
    def from_fr24(cls, rank: int, row: dict) -> "Disruption":
        a = row.get("airport") or {}
        return cls(
            rank=rank,
            iata=dig(a, "code", "iata"),
            icao=dig(a, "code", "icao"),
            name=dig(a, "name"),
            city=dig(a, "city"),
            country=(dig(a, "country", "name") or "").title() or None,
            arrivals_index=dig(row, "arrivals", "live", "index"),
            arrivals_delay_avg_min=_int(dig(row, "arrivals", "live", "averageDelayMin")),
            arrivals_delayed=dig(row, "arrivals", "live", "delayedPercentage"),
            arrivals_cancelled=dig(row, "arrivals", "live", "cancelledPercentage"),
            departures_index=dig(row, "departures", "live", "index"),
            departures_delay_avg_min=_int(dig(row, "departures", "live", "averageDelayMin")),
            departures_delayed=dig(row, "departures", "live", "delayedPercentage"),
            departures_cancelled=dig(row, "departures", "live", "cancelledPercentage"),
            weather=dig(a, "weather", "sky", "condition", "text"),
            temperature_c=_int(dig(a, "weather", "temp", "celsius")),
        )

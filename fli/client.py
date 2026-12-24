"""The one place that talks to FlightRadarAPI.

A single FlightRadar24API instance is created lazily per process. Tests replace
it by monkeypatching `get_api`. The wrappers below return library objects or raw
dicts; turning them into models is the commands' job.
"""

from types import SimpleNamespace
from typing import Any

from FlightRadarAPI import FlightRadar24API, FlightTrackerConfig, RetryPolicy

from fli.errors import NotFoundError, UsageError

DEFAULT_TIMEOUT = 30
DEFAULT_RETRIES = 1

_settings = {"timeout": DEFAULT_TIMEOUT, "retries": DEFAULT_RETRIES}
_api: FlightRadar24API | None = None


def configure(*, timeout: int = DEFAULT_TIMEOUT, retries: int = DEFAULT_RETRIES) -> None:
    """Set connection options; takes effect for the next get_api() if they changed."""
    global _api
    new = {"timeout": timeout, "retries": retries}
    if new != _settings:
        _settings.update(new)
        _api = None


def get_api() -> FlightRadar24API:
    global _api
    if _api is None:
        retry = RetryPolicy(max_attempts=_settings["retries"]) if _settings["retries"] > 1 else None
        _api = FlightRadar24API(timeout=_settings["timeout"], retry=retry)
    return _api


def validate_airport_code(code: str) -> str:
    code = code.strip().upper()
    if not (3 <= len(code) <= 4) or not code.isalnum():
        raise UsageError(f"'{code}' is not an airport code.", hint="Use an IATA (LHR) or ICAO (EGLL) code.")
    return code


# --- wrappers -----------------------------------------------------------------------

def airport(code: str) -> Any:
    return get_api().get_airport(validate_airport_code(code))


def airport_details(code: str, *, limit: int = 1, page: int = 1) -> dict:
    return get_api().get_airport_details(validate_airport_code(code), flight_limit=limit, page=page)


def airport_position(code: str) -> tuple[float, float]:
    found = airport(code)
    if found.latitude is None or found.longitude is None:
        raise NotFoundError(f"FR24 has no position for airport '{code.upper()}'.")
    return found.latitude, found.longitude


def iata_for(code: str) -> str:
    """The live feed only knows IATA codes; resolve an ICAO code with one lookup."""
    code = validate_airport_code(code)
    if len(code) == 3:
        return code
    found = airport(code)
    if not found.iata:
        raise NotFoundError(f"Airport '{code}' has no IATA code, so it cannot match live flights.")
    return found.iata.upper()


def flights(kwargs: dict[str, Any], tracker: dict[str, str]) -> list[Any]:
    api = get_api()
    api.set_flight_tracker_config(FlightTrackerConfig(), **tracker)
    return api.get_flights(**kwargs)


def _reg_key(reg: Any) -> str:
    return str(reg or "").upper().replace("-", "")


def flights_by_registration(registration: str, tracker: dict[str, str]) -> list[Any]:
    """Live flights of exactly this registration (dash and case insensitive)."""
    wanted = _reg_key(registration)
    found = flights({"registration": registration.strip().upper()}, tracker)
    return [f for f in found if _reg_key(f.registration) == wanted]


def flight_details(flight_id: str) -> dict:
    # get_flight_details() only reads `.id` from the Flight it is given.
    details = get_api().get_flight_details(SimpleNamespace(id=flight_id))
    if not isinstance(details, dict) or not details.get("identification"):
        raise NotFoundError(f"No flight with FR24 id '{flight_id}' (it may have ended).")
    return details


def search(query: str, limit: int = 50) -> dict[str, list[dict]]:
    return get_api().search(query, limit=limit)


def zones() -> dict:
    return get_api().get_zones()


def airports(countries: list[str]) -> list[Any]:
    return get_api().get_airports(countries)


def airlines() -> list[dict]:
    return get_api().get_airlines()


def most_tracked() -> dict:
    return get_api().get_most_tracked()


def disruptions() -> dict:
    return get_api().get_airport_disruptions()

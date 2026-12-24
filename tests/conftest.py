"""Shared fixtures: an in-memory stand-in for FlightRadar24API and Flight builders."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from FlightRadarAPI import Flight
from typer.testing import CliRunner

from fli import client, lookups
from fli.cli.app import app

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def make_flight(
    flight_id: str = "3a1b2c3d",
    *,
    lat: float = 51.5,
    lon: float = -0.4,
    heading: int = 90,
    altitude: int = 35000,
    speed: int = 450,
    squawk: str = "1234",
    aircraft: str = "B748",
    registration: str = "D-ABYK",
    time: int = 1798067191,
    origin: str = "FRA",
    destination: str = "HND",
    number: str = "LH716",
    on_ground: int = 0,
    vspeed: int = 0,
    callsign: str = "DLH716",
    airline: str = "DLH",
) -> Flight:
    """A library Flight built from the feed's positional row format."""
    row = ["3C4B26", lat, lon, heading, altitude, speed, squawk, "F-EDDF1", aircraft, registration, time,
           origin, destination, number, on_ground, vspeed, callsign, 0, airline]
    return Flight(flight_id, row)


class FakeAPI:
    """Records what the CLI asks for and answers from fixtures."""

    def __init__(self) -> None:
        self.flights: list[Flight] = []
        self.flight_calls: list[dict] = []
        self.tracker: dict = {}
        self.details_calls: list[tuple] = []
        self.flight_detail: dict = load("flight_details.json")
        self.airport_detail: dict = load("airport_details.json")
        self.search_result: dict = load("search.json")
        self.error: Exception | None = None

    def _maybe_fail(self) -> None:
        if self.error is not None:
            raise self.error

    def get_airport(self, code: str, *, details: bool = False) -> Any:
        self._maybe_fail()
        return SimpleNamespace(
            latitude=51.471626, longitude=-0.467081, altitude=83, name="London Heathrow Airport", icao="EGLL",
            iata="LHR", country="United Kingdom", country_code="GB", city="London", timezone_name="Europe/London",
            timezone_offset=0, website="http://www.heathrowairport.com/")

    def get_airport_details(self, code: str, flight_limit: int = 100, page: int = 1) -> dict:
        self._maybe_fail()
        self.details_calls.append((code, flight_limit, page))
        return self.airport_detail

    def set_flight_tracker_config(self, config: Any = None, **options: str) -> None:
        self.tracker = options

    def get_flights(self, **kwargs: Any) -> list[Flight]:
        self._maybe_fail()
        self.flight_calls.append(kwargs)
        return list(self.flights)

    def get_flight_details(self, flight: Any) -> dict:
        self._maybe_fail()
        return self.flight_detail

    def search(self, query: str, limit: int = 50) -> dict:
        self._maybe_fail()
        return self.search_result

    def get_zones(self) -> dict:
        return {
            "europe": {"tl_y": 72.57, "tl_x": -16.96, "br_y": 33.57, "br_x": 53.05, "subzones": {
                "uk": {"tl_y": 62.61, "tl_x": -13.07, "br_y": 49.71, "br_x": 3.46, "subzones": {
                    "london": {"tl_y": 53.06, "tl_x": -2.87, "br_y": 50.07, "br_x": 3.26}}},
                "germany": {"tl_y": 57.92, "tl_x": 1.81, "br_y": 45.81, "br_x": 16.83}}},
            "northamerica": {"tl_y": 75, "tl_x": -180, "br_y": 3, "br_x": -52},
        }

    def get_airports(self, countries: list[str]) -> list[Any]:
        return [
            SimpleNamespace(latitude=None, longitude=None, altitude=None, name="Akureyri Airport", icao="BIAR",
                            iata="AEY", country="Iceland"),
            SimpleNamespace(latitude=None, longitude=None, altitude=None, name="Reykjavik Airport", icao="BIRK",
                            iata="RKV", country="Iceland"),
        ]

    def get_airlines(self) -> list[dict]:
        return [{"Name": "Test Air", "ICAO": "TST", "IATA": "T1", "n_aircrafts": 42},
                {"Name": "British Airways", "ICAO": "BAW", "IATA": "BA", "n_aircrafts": 290}]

    def get_most_tracked(self) -> dict:
        return load("most_tracked.json")

    def get_airport_disruptions(self) -> dict:
        return load("disruptions.json")


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Never read or write the user's real airline cache."""
    monkeypatch.setattr(lookups, "airlines_cache_path", lambda: tmp_path / "airlines.json")
    lookups.airlines.cache_clear()
    yield
    lookups.airlines.cache_clear()


@pytest.fixture
def fake_api(monkeypatch) -> FakeAPI:
    api = FakeAPI()
    monkeypatch.setattr(client, "get_api", lambda: api)
    return api


@pytest.fixture
def cli():
    runner = CliRunner()

    def invoke(*args: str, env: dict | None = None):
        return runner.invoke(app, list(args), env={"FLI_OUTPUT": None, "FLI_UNITS": None, **(env or {})})

    return invoke

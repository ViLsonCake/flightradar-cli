"""Smoke tests against the real Flightradar24 API. Run with: pytest -m live

They need network access and depend on what is flying right now, so they only
check shapes and invariants, never specific flights.
"""

import json

import pytest

pytestmark = pytest.mark.live


def run(cli, *args):
    result = cli(*args, "--json", "--retries", "3")
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


def test_airport_get(cli):
    assert run(cli, "airport", "get", "LHR")["icao"] == "EGLL"


def test_arrivals_board(cli):
    rows = run(cli, "airport", "arrivals", "EGLL", "--limit", "5")
    assert 0 < len(rows) <= 5
    assert all(r["direction"] == "arrival" for r in rows)


def test_flights_by_code(cli):
    rows = run(cli, "flights", "live", "--code", "B748")
    assert all(r["aircraft_code"] == "B748" for r in rows)


def test_flights_by_family(cli):
    rows = run(cli, "flights", "live", "--type", "Boeing-747")
    assert rows and all(r["aircraft_code"].startswith(("B74", "BLCF")) for r in rows)


def test_flights_near_sorted_by_distance(cli):
    rows = run(cli, "flights", "live", "--near", "LHR", "--radius", "30km", "--limit", "20")
    distances = [r["distance_km"] for r in rows]
    assert distances == sorted(distances)
    assert all(d <= 30 for d in distances)


def test_flight_get_from_feed(cli):
    rows = run(cli, "flights", "live", "--type", "A380", "--airborne", "--limit", "1")
    if not rows:
        pytest.skip("no A388 airborne right now")
    detail = run(cli, "flight", "get", rows[0]["id"])
    assert detail["id"] == rows[0]["id"]

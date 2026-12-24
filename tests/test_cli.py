"""End-to-end command tests against FakeAPI: arguments in, stdout/stderr/exit code out."""

import csv
import io
import json

import pytest
from curl_cffi.requests.exceptions import RequestException
from FlightRadarAPI import AirportNotFoundError, CloudflareError

from conftest import make_flight
from fli import lookups


def out_json(result):
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


# --- shared behaviour ---------------------------------------------------------------

def test_version(cli):
    result = cli("--version")
    assert result.exit_code == 0 and result.stdout.startswith("fli ")


def test_help_lists_groups(cli):
    result = cli("--help")
    assert result.exit_code == 0
    for group in ("flights", "flight", "airport", "aircraft", "airlines", "search", "zones"):
        assert group in result.stdout


def test_bad_airport_code_exit_2_json_error_on_stderr(cli, fake_api):
    result = cli("airport", "get", "LONDON", "--json")
    assert result.exit_code == 2
    assert result.stdout == ""
    assert json.loads(result.stderr)["code"] == 2


def test_not_found_exit_3(cli, fake_api):
    fake_api.error = AirportNotFoundError("Could not find an airport by the code 'QQQ'.")
    result = cli("airport", "get", "QQQ")
    assert result.exit_code == 3
    assert "Could not find" in result.stderr


@pytest.mark.parametrize("error", [CloudflareError("blocked", None), RequestException("dns failure")])
def test_network_errors_exit_4(cli, fake_api, error):
    fake_api.error = error
    result = cli("airport", "get", "LHR")
    assert result.exit_code == 4


def test_unexpected_error_is_reported_and_verbose_reraises(cli, fake_api):
    fake_api.error = ZeroDivisionError("boom")
    result = cli("airport", "get", "LHR")
    assert result.exit_code == 1 and "Unexpected error: boom" in result.stderr
    result = cli("airport", "get", "LHR", "--verbose")
    assert isinstance(result.exception, ZeroDivisionError)


def test_output_env_var(cli, fake_api):
    result = cli("airport", "get", "LHR", env={"FLI_OUTPUT": "json"})
    assert out_json(result)["iata"] == "LHR"


# --- airport ------------------------------------------------------------------------

def test_airport_get_table(cli, fake_api):
    result = cli("airport", "get", "LHR")
    assert result.exit_code == 0
    assert "London Heathrow Airport" in result.stdout and "83 ft" in result.stdout


def test_airport_get_details_json(cli, fake_api):
    data = out_json(cli("airport", "get", "EGLL", "--details", "--json"))
    assert data["rating"] == 4.16
    assert [r["name"] for r in data["runways"]] == ["09L", "09R", "27L", "27R"]


def test_airport_get_metric_units(cli, fake_api):
    assert "25 m" in cli("airport", "get", "LHR", "--units", "metric").stdout


def test_arrivals_json(cli, fake_api):
    rows = out_json(cli("airport", "arrivals", "LHR", "--json"))
    assert len(rows) == 5
    assert rows[0]["flight"] == "BA78" and rows[0]["origin_iata"] == "ACC"
    assert fake_api.details_calls == [("LHR", 25, 1)]


def test_arrivals_filter_scans_full_pages(cli, fake_api):
    rows = out_json(cli("airport", "arrivals", "LHR", "--code", "A38*", "--json", "--pages", "2"))
    assert [r["aircraft_code"] for r in rows] == ["A388"]
    # Fixture claims 157 pages, so a filtered board reads both requested pages of 100.
    assert fake_api.details_calls == [("LHR", 100, 1), ("LHR", 100, 2)]


def test_arrivals_family_and_category_filters(cli, fake_api):
    by_family = out_json(cli("airport", "arrivals", "LHR", "--type", "A380", "--json", "--pages", "1"))
    assert [r["aircraft_code"] for r in by_family] == ["A388"]
    # Fixture: arrivals are all wide-bodies (A35K B78X B772 A388 B789), departures all A320s.
    assert len(out_json(cli("airport", "arrivals", "LHR", "--wide-body", "--json", "--pages", "1"))) == 5
    assert out_json(cli("airport", "arrivals", "LHR", "--narrow-body", "--json", "--pages", "1")) == []
    assert len(out_json(cli("airport", "departures", "LHR", "--narrow-body", "--json", "--pages", "1"))) == 5
    assert out_json(cli("airport", "departures", "LHR", "--type", "Airbus-A320", "--json", "--pages", "1"))


def test_departures_to_filter_and_csv(cli, fake_api):
    result = cli("airport", "departures", "LHR", "--to", "ZRH", "-o", "csv", "-c", "flight,destination_iata")
    rows = list(csv.reader(io.StringIO(result.stdout)))
    assert rows[0] == ["flight", "destination_iata"]
    assert all(r[1] == "ZRH" for r in rows[1:]) and len(rows) > 1


def test_weather(cli, fake_api):
    data = out_json(cli("airport", "weather", "LHR", "--json"))
    assert data["metar"].startswith("EGLL") and data["wind_speed"] == 14 and data["visibility_km"] == 10.0


def test_airport_list_validates_country(cli, fake_api):
    result = cli("airport", "list", "-C", "icelan")
    assert result.exit_code == 2 and "iceland" in result.stderr
    rows = out_json(cli("airport", "list", "-C", "Iceland", "-s", "reyk", "--json"))
    assert [r["iata"] for r in rows] == ["RKV"]


def test_disruptions(cli, fake_api):
    rows = out_json(cli("airport", "disruptions", "--json", "-l", "2"))
    assert [r["rank"] for r in rows] == [1, 2] and rows[0]["iata"] == "SRQ"


# --- flights ------------------------------------------------------------------------

def _fleet(fake_api):
    fake_api.flights = [
        make_flight("00000001", altitude=38000, speed=480, callsign="BAW11", aircraft="A388", airline="BAW",
                    registration="G-XLEA", origin="LHR", destination="SIN", lat=51.6, lon=-0.4),
        make_flight("00000002", altitude=2500, speed=160, callsign="EZY12", aircraft="A20N", airline="EZY",
                    registration="G-UZHA", origin="LGW", destination="GVA", lat=51.2, lon=-0.2),
        make_flight("00000003", altitude=0, speed=0, callsign="DLH9", aircraft="B748", airline="DLH",
                    registration="D-ABYK", origin="FRA", destination="LHR", on_ground=1, squawk="7700",
                    lat=51.47, lon=-0.45),
    ]


def test_flights_live_server_params_and_tracker(cli, fake_api):
    _fleet(fake_api)
    out_json(cli("flights", "live", "-a", "BAW,DLH", "--code", "B74*", "--airborne", "--json"))
    call = fake_api.flight_calls[0]
    assert call["airline"] == "BAW,DLH"
    assert "B748" in call["aircraft_type"].split(",")  # glob expanded to concrete codes
    assert fake_api.tracker["gnd"] == "0" and fake_api.tracker["vehicles"] == "0"


def test_flights_live_family_sends_every_variant(cli, fake_api):
    _fleet(fake_api)
    rows = out_json(cli("flights", "live", "--type", "Boeing-747", "--json"))
    sent = fake_api.flight_calls[0]["aircraft_type"].split(",")
    assert {"B741", "B744", "B748", "BLCF"} <= set(sent) and "A388" not in sent
    assert [r["callsign"] for r in rows] == ["DLH9"]


@pytest.mark.parametrize("spelling", ["boeing 747", "BOEING_747", "747", "b747"])
def test_flights_live_family_spellings(cli, fake_api, spelling):
    _fleet(fake_api)
    assert [r["callsign"] for r in out_json(cli("flights", "live", "--type", spelling, "--json"))] == ["DLH9"]


def test_flights_live_code_is_exact(cli, fake_api):
    _fleet(fake_api)
    out_json(cli("flights", "live", "--code", "B744", "--json"))
    assert fake_api.flight_calls[0]["aircraft_type"] == "B744"


def test_flights_live_body_filters_and_union(cli, fake_api):
    _fleet(fake_api)
    assert [r["callsign"] for r in out_json(cli("flights", "live", "--wide-body", "--json"))] == ["BAW11", "DLH9"]
    assert [r["callsign"] for r in out_json(cli("flights", "live", "--narrow-body", "--json"))] == ["EZY12"]
    rows = out_json(cli("flights", "live", "--type", "a380", "--code", "A20N", "--json"))
    assert [r["callsign"] for r in rows] == ["BAW11", "EZY12"]


def test_flights_live_unknown_family(cli, fake_api):
    result = cli("flights", "live", "--type", "Boeing-74")
    assert result.exit_code == 2
    assert "boeing-747" in result.stderr and "fli aircraft families" in result.stderr


def test_flights_live_client_filters(cli, fake_api):
    _fleet(fake_api)
    assert [f["callsign"] for f in out_json(cli("flights", "live", "--min-alt", "FL100", "--json"))] == ["BAW11"]
    assert [f["callsign"] for f in out_json(cli("flights", "live", "--squawk", "7700", "--json"))] == ["DLH9"]
    assert [f["callsign"] for f in out_json(cli("flights", "live", "--route", "LGW-GVA", "--json"))] == ["EZY12"]
    assert [f["callsign"] for f in out_json(cli("flights", "live", "--callsign", "baw*", "--json"))] == ["BAW11"]


def test_flights_live_near_sorts_by_distance(cli, fake_api):
    _fleet(fake_api)
    rows = out_json(cli("flights", "live", "--near", "51.47,-0.45", "--radius", "20km", "--json"))
    assert [r["callsign"] for r in rows] == ["DLH9", "BAW11"]  # EZY12 is ~33 km away
    assert rows[0]["distance_km"] == 0
    assert "bounds" in fake_api.flight_calls[0]


def test_flights_live_near_airport_code(cli, fake_api):
    _fleet(fake_api)
    rows = out_json(cli("flights", "live", "--near", "LHR", "--radius", "5nm", "--json"))
    assert [r["callsign"] for r in rows] == ["DLH9"]


def test_flights_live_zone_sort_limit_count(cli, fake_api):
    _fleet(fake_api)
    rows = out_json(cli("flights", "live", "--zone", "london", "--sort", "altitude", "--reverse", "-l", "2", "--json"))
    assert [r["callsign"] for r in rows] == ["BAW11", "EZY12"]
    assert fake_api.flight_calls[0]["bounds"].startswith("53.0600,50.0700")
    assert out_json(cli("flights", "live", "--count", "--json")) == {"count": 3}


def test_flights_live_details_adds_status(cli, fake_api):
    _fleet(fake_api)
    rows = out_json(cli("flights", "live", "--callsign", "BAW11", "--details", "--json"))
    assert rows[0]["status"] == "Delayed 08:42"
    assert rows[0]["origin_name"] == "Toronto Pearson International Airport"


@pytest.mark.parametrize("args", [
    ["--on-ground", "--airborne"],
    ["--zone", "europe", "--near", "LHR"],
    ["--sort", "distance"],
    ["--min-alt", "very high"],
    ["--route", "LHR"],
    ["--zone", "atlantis"],
])
def test_flights_live_usage_errors(cli, fake_api, args):
    result = cli("flights", "live", *args)
    assert result.exit_code == 2, result.stderr


def test_flights_live_empty_result(cli, fake_api):
    result = cli("flights", "live")
    assert result.exit_code == 0 and "No flights found" in result.stderr


# --- flight / aircraft --------------------------------------------------------------

def test_flight_get_resolves_callsign_via_search(cli, fake_api):
    data = out_json(cli("flight", "get", "BAW11", "--json"))
    assert data["flight"] == "CX75"  # the fixture's details payload
    assert data["altitude"] == 40100 and data["origin_iata"] == "YYZ"


def test_flight_get_table(cli, fake_api):
    result = cli("flight", "get", "431999c9")
    assert result.exit_code == 0 and "Toronto Pearson" in result.stdout


def test_flight_get_trail_oldest_first(cli, fake_api):
    points = out_json(cli("flight", "get", "431999c9", "--trail", "--json"))
    stamps = [p["timestamp"] for p in points]
    assert stamps == sorted(stamps) and len(points) == 4


def test_flight_get_not_found(cli, fake_api):
    fake_api.search_result = {"live": []}
    result = cli("flight", "get", "NOPE123")
    assert result.exit_code == 3 and "No live flight" in result.stderr


def test_aircraft_get_live_with_history(cli, fake_api):
    fake_api.flights = [make_flight("431999c9", registration="B-LJJ")]
    data = out_json(cli("aircraft", "get", "b-ljj", "--json"))
    assert data["live"] is True and data["flight"]["callsign"] == "CPA075"
    assert data["history"][0]["origin_iata"] == "JFK"


def test_aircraft_get_not_flying_uses_search(cli, fake_api):
    fake_api.search_result = {"aircraft": [{"id": "D-AIMA", "detail": {"owner": "DLH", "equip": "A388",
                                                                       "hex": "3C65A1"}}]}
    data = out_json(cli("aircraft", "get", "D-AIMA", "--json"))
    assert data["live"] is False and data["aircraft"] == "Airbus A380-800" and data["airline"] == "Lufthansa"


def test_aircraft_types_offline(cli):
    rows = out_json(cli("aircraft", "types", "747", "--json"))
    codes = {r["code"] for r in rows}
    assert {"B744", "B748"} <= codes


# --- airlines, search, zones, most tracked ------------------------------------------

def test_airlines_get_by_icao_and_iata(cli):
    assert out_json(cli("airlines", "get", "baw", "--json"))["name"] == "British Airways"
    assert out_json(cli("airlines", "get", "LH", "--json"))["icao"] == "DLH"
    assert cli("airlines", "get", "QQQ").exit_code == 3


def test_airlines_refresh_writes_cache(cli, fake_api):
    rows = out_json(cli("airlines", "list", "--refresh", "-s", "test air", "--json"))
    assert rows == [{"icao": "TST", "iata": "T1", "name": "Test Air", "fleet": 42}]
    assert lookups.airlines_cache_path().exists()


def test_search_kind_filter(cli, fake_api):
    rows = out_json(cli("search", "BAW1", "--kind", "live", "--json"))
    assert rows and all(r["kind"] == "live" for r in rows)


def test_zones(cli, fake_api):
    paths = [z["path"] for z in out_json(cli("zones", "--json"))]
    assert "europe.uk.london" in paths
    assert "london" in cli("zones", "--tree").stdout


def test_most_tracked(cli, fake_api):
    rows = out_json(cli("most-tracked", "--json", "-l", "2"))
    assert len(rows) == 2 and rows[0]["clicks"] == 197


def test_aircraft_families(cli):
    rows = out_json(cli("aircraft", "families", "--json"))
    assert {"boeing-747", "airbus-a320", "bombardier-crj"} <= {r["id"] for r in rows}
    wide = out_json(cli("aircraft", "families", "--category", "wide", "--json"))
    assert wide and all(r["category"] == "wide" for r in wide)
    assert [r["id"] for r in out_json(cli("aircraft", "families", "777", "--json"))] == ["boeing-777"]
    assert cli("aircraft", "families", "--category", "huge").exit_code == 2

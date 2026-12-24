import pytest

from conftest import make_flight
from fli import lookups
from fli.filters import (
    BoardFilter,
    FlightFilter,
    FlightQuery,
    SortKey,
    aircraft_codes,
    expand_types,
    sort_rows,
    split_values,
)
from fli.models import BoardEntry, LiveFlight


def live(**kwargs) -> LiveFlight:
    return LiveFlight.from_fr24(make_flight(**kwargs))


def test_split_values():
    assert split_values(["BAW, dlh", "afr", "BAW"]) == ["BAW", "DLH", "AFR"]
    assert split_values(None) == []


def test_expand_types_turns_globs_into_codes():
    expanded = expand_types(["B74*", "A388"])
    assert {"B744", "B748", "A388"} <= set(expanded)
    assert not any("*" in t for t in expanded)


def test_expand_types_keeps_unmatched_or_huge_globs():
    assert expand_types(["ZZ*"]) == ["ZZ*"]
    assert expand_types(["*"]) == ["*"]


def test_query_sends_exact_values_and_keeps_globs_local():
    q = FlightQuery(airlines=["BAW", "DLH"], types=["B748", "A38*"], registrations=["G-XLEA"])
    kwargs = q.get_flights_kwargs()
    assert kwargs == {"airline": "BAW,DLH", "registration": "G-XLEA"}


def test_tracker_config():
    assert FlightQuery().tracker_config() == {"gnd": "1", "air": "1", "vehicles": "0", "gliders": "0"}
    assert FlightQuery(airborne=True, vehicles=True).tracker_config()["gnd"] == "0"
    assert FlightQuery(on_ground=True).tracker_config()["air"] == "0"


def test_flight_filter_ranges_and_globs():
    high = live(altitude=38000, speed=480, callsign="BAW11", squawk="7700", origin="LHR", destination="SIN")
    low = live(altitude=3000, speed=180, callsign="EZY12", origin="LGW")
    assert FlightFilter(min_altitude=30000).matches(high) and not FlightFilter(min_altitude=30000).matches(low)
    assert FlightFilter(max_speed=200).matches(low)
    assert FlightFilter(callsigns=["BAW*"]).matches(high) and not FlightFilter(callsigns=["BAW*"]).matches(low)
    assert FlightFilter(squawks=["7700", "7600"]).matches(high)
    assert FlightFilter(origins=["LHR"], destinations=["SIN"]).matches(high)
    assert not FlightFilter(origins=["LHR"]).matches(low)


def test_flight_filter_registration_ignores_dashes():
    assert FlightFilter(registrations=["DABYK"]).matches(live(registration="D-ABYK"))
    assert FlightFilter(registrations=["D-AB*"]).matches(live(registration="D-ABYK"))


def test_flight_filter_missing_value_fails_range():
    f = live()
    f.altitude = None
    assert not FlightFilter(min_altitude=1000).matches(f)
    assert FlightFilter().matches(f)


def test_sort_rows_puts_missing_last_both_ways():
    a, b, c = live(altitude=1000), live(altitude=3000), live()
    c.altitude = None
    assert [r.altitude for r in sort_rows([b, c, a], SortKey.ALTITUDE)] == [1000, 3000, None]
    assert [r.altitude for r in sort_rows([b, c, a], SortKey.ALTITUDE, reverse=True)] == [3000, 1000, None]


def _entry(**overrides) -> BoardEntry:
    fields = dict(direction="arrival", id="1", flight="BA78", callsign="BAW78", status="Canceled",
                  status_kind="canceled", status_color="red", live=False, aircraft_code="A35K",
                  aircraft="Airbus A350-1041", registration="G-XWBM", airline="British Airways",
                  airline_icao="BAW", airline_iata="BA", origin_iata="ACC", origin_icao="DGAA", origin_name=None,
                  origin_city="Accra", destination_iata=None, destination_icao=None, destination_name=None,
                  destination_city=None, scheduled_departure=None, scheduled_arrival=None, actual_departure=None,
                  actual_arrival=None, estimated_departure=None, estimated_arrival=None, tz_offset=0)
    fields.update(overrides)
    return BoardEntry(**fields)


def test_board_filter_airline_by_code_or_name():
    e = _entry()
    assert BoardFilter(airlines=["BA"]).matches(e)
    assert BoardFilter(airlines=["BAW"]).matches(e)
    assert BoardFilter(airlines=["british"]).matches(e)
    assert not BoardFilter(airlines=["DLH"]).matches(e)


def test_board_filter_status_accepts_both_spellings_and_icao_origin():
    e = _entry()
    assert BoardFilter(statuses=["cancelled"]).matches(e)
    assert BoardFilter(origins=["DGAA"]).matches(e)
    assert not BoardFilter(live_only=True).matches(e)
    assert not BoardFilter().active and BoardFilter(types=["A35K"]).active


def test_aircraft_codes_family_code_and_categories():
    codes = aircraft_codes(["Boeing-747"], ["A35K"])
    assert "B748" in codes and "B744" in codes and codes[-1] == "A35K"
    wide = aircraft_codes(wide_body=True)
    narrow = aircraft_codes(narrow_body=True)
    assert {"A388", "B77W", "A359", "B789"} <= set(wide)
    assert {"A320", "B738", "B752", "CRJ9", "E190"} <= set(narrow)
    assert set(wide).isdisjoint(narrow)
    assert "AT76" not in wide + narrow  # turboprops are in neither


def test_aircraft_codes_unknown_family_suggests():
    with pytest.raises(ValueError, match="boeing-737"):
        aircraft_codes(["boeing-73"])


def test_family_lookup_spellings():
    for spelling in ("Boeing-737", "boeing 737", "737", "B737"):
        assert lookups.find_family(spelling).id == "boeing-737"
    assert lookups.find_family("737 MAX").id == "boeing-737-max"
    assert lookups.find_family("dreamliner").id == "boeing-787"

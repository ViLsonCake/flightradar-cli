import csv
import io
import json

import pytest

from conftest import load, make_flight
from fli.errors import UsageError
from fli.models import AirportInfo, BoardEntry, LiveFlight
from fli.output import Kind, OutputFormat, OutputOptions, emit, emit_count, format_value
from fli.units import Units


def flights() -> list[LiveFlight]:
    a = LiveFlight.from_fr24(make_flight(altitude=35000, speed=450, vspeed=-640))
    b = LiveFlight.from_fr24(make_flight("4b5c6d7e", squawk="", callsign="BAW11", aircraft="A388", airline="BAW"))
    return [a, b]


def test_json_list_keeps_raw_units_and_nulls(capsys):
    emit(flights(), OutputOptions(format=OutputFormat.JSON, units=Units.METRIC), model=LiveFlight)
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["altitude"] == 35000  # feet even with --units metric
    assert rows[0]["aircraft"] == "Boeing 747-8"
    assert rows[1]["squawk"] is None
    assert rows[1]["airline"] == "British Airways"


def test_json_columns_trim(capsys):
    emit(flights(), OutputOptions(format=OutputFormat.JSON, columns=["callsign", "altitude"]), model=LiveFlight)
    assert json.loads(capsys.readouterr().out)[0] == {"callsign": "DLH716", "altitude": 35000}


def test_csv_converts_units_and_names_headers(capsys):
    emit(flights(), OutputOptions(format=OutputFormat.CSV, units=Units.METRIC,
                                  columns=["callsign", "altitude", "ground_speed", "vertical_speed"]),
         model=LiveFlight)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0] == ["callsign", "altitude_m", "ground_speed_kmh", "vertical_speed_ms"]
    assert rows[1] == ["DLH716", "10668", "833", "-3.3"]


def test_unknown_column_is_a_usage_error():
    with pytest.raises(UsageError, match="nope"):
        emit(flights(), OutputOptions(columns=["nope"]), model=LiveFlight)


def test_empty_table_reports_on_stderr(capsys):
    emit([], OutputOptions(), model=LiveFlight, noun="flight")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No flights found" in captured.err


def test_empty_json_is_an_empty_list(capsys):
    emit([], OutputOptions(format=OutputFormat.JSON), model=LiveFlight)
    assert json.loads(capsys.readouterr().out) == []


def test_record_json_includes_nested_lists(capsys):
    info = AirportInfo.from_details(load("airport_details.json"))
    emit(info, OutputOptions(format=OutputFormat.JSON), model=AirportInfo, record=True)
    data = json.loads(capsys.readouterr().out)
    assert data["icao"] == "EGLL"
    assert data["runways"][0] == {"name": "09L", "length": 12799, "surface": "Asphalt"}


def test_board_times_render_in_airport_time_but_csv_is_utc(capsys):
    row = load("airport_details.json")["airport"]["pluginData"]["schedule"]["arrivals"]["data"][0]
    entry = BoardEntry.from_fr24(row, "arrival")
    emit([entry], OutputOptions(format=OutputFormat.CSV, columns=["flight", "scheduled_arrival"]), model=BoardEntry)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[1][0] == "BA78"
    assert rows[1][1].endswith("+00:00")


def test_count(capsys):
    emit_count(7, OutputOptions(format=OutputFormat.JSON))
    assert json.loads(capsys.readouterr().out) == {"count": 7}


@pytest.mark.parametrize(("value", "kind", "units", "text"), [
    (1216, Kind.VSPEED, Units.AVIATION, "+1,216"),
    (0, Kind.VSPEED, Units.AVIATION, "0"),
    (35000, Kind.ALTITUDE, Units.AVIATION, "35,000"),
    (35000, Kind.ALTITUDE, Units.METRIC, "10,668"),
    (18.52, Kind.DISTANCE, Units.AVIATION, "10.0"),
    (0.11, Kind.PERCENT, Units.AVIATION, "11%"),
    (None, Kind.ALTITUDE, Units.AVIATION, None),
])
def test_format_value(value, kind, units, text):
    assert format_value(value, kind, units) == text

import pytest

from fli.units import Units, parse_altitude, parse_distance, parse_speed


@pytest.mark.parametrize(("text", "units", "feet"), [
    ("FL350", Units.AVIATION, 35000),
    ("fl 090", Units.AVIATION, 9000),
    ("10000ft", Units.METRIC, 10000),
    ("3048m", Units.AVIATION, 10000),
    ("10000", Units.AVIATION, 10000),
    ("3048", Units.METRIC, 10000),
])
def test_parse_altitude(text, units, feet):
    assert parse_altitude(text, units) == pytest.approx(feet)


@pytest.mark.parametrize(("text", "units", "knots"), [
    ("450kt", Units.METRIC, 450),
    ("450", Units.AVIATION, 450),
    ("1852kmh", Units.AVIATION, 1000),
    ("1852", Units.METRIC, 1000),
    ("115 mph", Units.AVIATION, 99.93),
])
def test_parse_speed(text, units, knots):
    assert parse_speed(text, units) == pytest.approx(knots, rel=1e-3)


@pytest.mark.parametrize(("text", "units", "km"), [
    ("50km", Units.AVIATION, 50),
    ("10nm", Units.METRIC, 18.52),
    ("10", Units.AVIATION, 18.52),
    ("10", Units.METRIC, 10),
    ("1mi", Units.METRIC, 1.609344),
])
def test_parse_distance(text, units, km):
    assert parse_distance(text, units) == pytest.approx(km)


@pytest.mark.parametrize("bad", ["high", "10 parsecs", "FLx", ""])
def test_bad_altitude(bad):
    with pytest.raises(ValueError):
        parse_altitude(bad, Units.AVIATION)


def test_distance_must_be_positive():
    with pytest.raises(ValueError):
        parse_distance("0km", Units.METRIC)

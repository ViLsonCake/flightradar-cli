import pytest

from conftest import FakeAPI
from fli.geo import Bounds, bounds_around, distance_km, flatten_zones, parse_bounds, parse_point, resolve_zone

ZONES = FakeAPI().get_zones()


def test_parse_bounds_and_fr24_format():
    b = parse_bounds("52, 50, -1, 1")
    assert b == Bounds(52, 50, -1, 1)
    assert b.to_fr24() == "52.0000,50.0000,-1.0000,1.0000"


@pytest.mark.parametrize("bad", ["1,2,3", "50,52,-1,1", "a,b,c,d", "52,50,-200,1"])
def test_parse_bounds_rejects(bad):
    with pytest.raises(ValueError):
        parse_bounds(bad)


def test_parse_point():
    assert parse_point("51.47,-0.45") == (51.47, -0.45)
    assert parse_point("51.47 -0.45") == (51.47, -0.45)
    assert parse_point("LHR") is None
    with pytest.raises(ValueError):
        parse_point("95,0")


def test_bounds_around_contains_circle():
    b = bounds_around(51.47, -0.45, 50)
    assert b.north > 51.47 > b.south and b.east > -0.45 > b.west
    # Each edge is 50 km from the centre.
    assert distance_km(51.47, -0.45, b.north, -0.45) == pytest.approx(50, rel=0.01)
    assert distance_km(51.47, -0.45, 51.47, b.east) == pytest.approx(50, rel=0.02)


def test_distance_lhr_jfk():
    assert distance_km(51.4700, -0.4543, 40.6413, -73.7781) == pytest.approx(5555, rel=0.01)


def test_flatten_zones_paths():
    assert set(flatten_zones(ZONES)) == {"europe", "europe.uk", "europe.uk.london", "europe.germany",
                                          "northamerica"}


def test_resolve_zone_by_path_and_leaf():
    assert resolve_zone("europe.uk.london", ZONES)[0] == "europe.uk.london"
    path, bounds = resolve_zone("London", ZONES)
    assert path == "europe.uk.london"
    assert bounds.north == 53.06


def test_resolve_zone_unknown_suggests():
    with pytest.raises(ValueError, match="Did you mean: europe"):
        resolve_zone("eurpe", ZONES)

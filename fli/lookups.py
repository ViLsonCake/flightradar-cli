"""Code -> name lookups for aircraft types and airlines.

Both tables ship with the package (fli/data). Airlines can be refreshed from
FR24 with `fli airlines list --refresh`; the refreshed copy is kept in the user's
app dir and layered over the bundled one. Lookups never raise for unknown codes.
"""

import difflib
import json
import re
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path

import typer


@dataclass(frozen=True)
class AirlineRecord:
    icao: str
    iata: str | None
    name: str
    fleet: int | None = None


def _bundled(name: str):
    return json.loads(resources.files("fli.data").joinpath(name).read_text(encoding="utf-8"))


def cache_dir() -> Path:
    return Path(typer.get_app_dir("fli"))


def airlines_cache_path() -> Path:
    return cache_dir() / "airlines.json"


# --- aircraft types -----------------------------------------------------------------

@cache
def aircraft_types() -> dict[str, dict]:
    return _bundled("aircraft_types.json")


def aircraft_name(code: str | None) -> str | None:
    if not code:
        return None
    info = aircraft_types().get(code.upper())
    return info["name"] if info else None


# --- aircraft families --------------------------------------------------------------

WIDE_BODY = "wide"
NARROW_BODY = "narrow"


@dataclass(frozen=True)
class AircraftFamily:
    id: str
    name: str
    category: str  # wide, narrow, turboprop, military, cargo
    codes: tuple[str, ...]
    aliases: tuple[str, ...] = ()


def _family_key(text: str) -> str:
    """'Boeing-747', 'boeing 747' and 'BOEING_747' all become 'boeing747'."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


@cache
def aircraft_families() -> tuple[AircraftFamily, ...]:
    return tuple(
        AircraftFamily(id=row["id"], name=row["name"], category=row["category"],
                       codes=tuple(row["codes"]), aliases=tuple(row.get("aliases", ())))
        for row in _bundled("aircraft_families.json")
    )


@cache
def _family_index() -> dict[str, AircraftFamily]:
    """Every accepted spelling -> family: the id, the full name, the name without
    its maker ('747', 'A380'), maker initial + number ('B747') and the aliases.
    Earlier families win a clash."""
    index: dict[str, AircraftFamily] = {}
    for fam in aircraft_families():
        maker, _, model = fam.name.partition(" ")
        initial = maker[0] + model if model[:1].isdigit() else model
        for spelling in (fam.id, fam.name, model, initial, *fam.aliases):
            index.setdefault(_family_key(spelling), fam)
    return index


def find_family(name: str) -> AircraftFamily:
    """Resolve a family name as a user would type it; ValueError (with suggestions) if unknown."""
    key = _family_key(name)
    family = _family_index().get(key)
    if family is not None:
        return family
    ids = [f.id for f in aircraft_families()]
    close = difflib.get_close_matches(name.lower(), ids, n=3, cutoff=0.6)
    close += [f.id for f in aircraft_families() if key and key in _family_key(f.id) and f.id not in close]
    message = f"Unknown aircraft family '{name}'."
    if close:
        message += f" Did you mean: {', '.join(close[:5])}?"
    raise ValueError(message)


def category_codes(category: str) -> list[str]:
    """All type codes of the families in one category, e.g. every wide-body code."""
    codes = (c for fam in aircraft_families() if fam.category == category for c in fam.codes)
    return list(dict.fromkeys(codes))


# --- airlines -----------------------------------------------------------------------

@cache
def airlines() -> dict[str, AirlineRecord]:
    """ICAO -> airline, bundled data overlaid with the refreshed cache (if any)."""
    table = {
        row["icao"]: AirlineRecord(icao=row["icao"], iata=row.get("iata"), name=row["name"])
        for row in _bundled("airlines.json")
    }
    path = airlines_cache_path()
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = []
        for row in cached:
            if row.get("icao") and row.get("name"):
                table[row["icao"]] = AirlineRecord(row["icao"], row.get("iata"), row["name"], row.get("fleet"))
    return table


def airline_name(icao: str | None) -> str | None:
    if not icao:
        return None
    record = airlines().get(icao.upper())
    return record.name if record else None


def find_airlines(code: str) -> list[AirlineRecord]:
    """Airlines matching an ICAO (3 letters) or IATA (2 characters) code, biggest fleet first."""
    code = code.strip().upper()
    if len(code) == 3 and code in airlines():
        return [airlines()[code]]
    matches = [a for a in airlines().values() if a.iata == code]
    return sorted(matches, key=lambda a: -(a.fleet or 0))


def save_airlines_cache(rows: list[dict]) -> Path:
    """Store FR24's airline list ([{'Name', 'ICAO', 'IATA', 'n_aircrafts'}]) as the cache."""
    records = [
        {"icao": r["ICAO"].upper(), "iata": (r.get("IATA") or None) and r["IATA"].upper(),
         "name": r["Name"], "fleet": r.get("n_aircrafts")}
        for r in rows if r.get("ICAO") and r.get("Name")
    ]
    path = airlines_cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    airlines.cache_clear()
    return path

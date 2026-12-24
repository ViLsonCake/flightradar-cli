"""`fli aircraft ...`: a tail number's status and history, the type table and the family list."""

from typing import Annotated

import typer

from fli import client, lookups
from fli.cli.options import fli_command
from fli.errors import NotFoundError, UsageError
from fli.filters import FlightQuery
from fli.models import AircraftFamilyRow, AircraftInfo, AircraftType, FlightDetails, HistoryEntry, clean, dig
from fli.output import OutputOptions, emit, progress

app = typer.Typer(help="Aircraft by registration, and the aircraft type table.", no_args_is_help=True)


@app.command("get")
@fli_command
def get(
    registration: Annotated[str, typer.Argument(
        metavar="REG", show_default=False, help="Registration (tail number), e.g. G-XLEA.")],
    *,
    opts: OutputOptions,
) -> None:
    """An aircraft's current flight and its recent flights.

    Example: [bold]fli aircraft get D-AIMA[/]
    """
    reg = registration.strip().upper()
    with progress(f"Looking up {reg}…"):
        info = _live_aircraft(reg) or _known_aircraft(reg)
    if info is None:
        raise NotFoundError(f"FR24 knows no aircraft registered '{reg}'.",
                            hint=f"Check the registration, or try: fli search {reg}")
    emit(info, opts, model=AircraftInfo, record=True, title=info.registration,
         sections=[("Recent flights", info.history, HistoryEntry)])


def _live_aircraft(reg: str) -> AircraftInfo | None:
    live = client.flights_by_registration(reg, FlightQuery().tracker_config())
    if not live:
        return None
    current = live[0]
    details = client.flight_details(current.id)
    flight = FlightDetails.from_fr24(current.id, details)
    return AircraftInfo(
        registration=flight.registration or reg,
        aircraft_code=flight.aircraft_code,
        aircraft=flight.aircraft,
        airline=flight.airline,
        airline_icao=flight.airline_icao,
        icao_24bit=clean(current.icao_24bit),
        live=True,
        flight=flight,
        history=[HistoryEntry.from_fr24(h) for h in dig(details, "flightHistory", "aircraft") or []
                 if isinstance(h, dict)],
    )


def _known_aircraft(reg: str) -> AircraftInfo | None:
    """Not flying: fall back to FR24's aircraft search index (type, operator, hex)."""
    hits = client.search(reg, limit=10).get("aircraft", [])
    hit = next((h for h in hits if (h.get("id") or "").upper().replace("-", "") == reg.replace("-", "")), None)
    if hit is None:
        return None
    detail = hit.get("detail") or {}
    code = clean(detail.get("equip"))
    owner = clean(detail.get("owner"))
    return AircraftInfo(
        registration=hit.get("id") or reg,
        aircraft_code=code,
        aircraft=lookups.aircraft_name(code),
        airline=lookups.airline_name(owner),
        airline_icao=owner,
        icao_24bit=clean(detail.get("hex")),
        live=False,
    )


@app.command("types")
@fli_command(network=False)
def types(
    query: Annotated[str | None, typer.Argument(
        metavar="[QUERY]", show_default=False,
        help="Part of a type code or name: 747, A35, 'dash 8'. Lists all when omitted.")] = None,
    kind: Annotated[str | None, typer.Option(
        "--kind", "-k", help="Only this kind: landplane, helicopter, seaplane, amphibian, gyrocopter, tiltrotor.")]
    = None,
    *,
    opts: OutputOptions,
) -> None:
    """Search the bundled ICAO aircraft type table (works offline).

    Example: [bold]fli aircraft types 747[/]
    """
    needle = (query or "").strip().lower()
    rows = []
    for code, info in lookups.aircraft_types().items():
        if needle and needle not in code.lower() and needle not in info["name"].lower():
            continue
        if kind and (info.get("kind") or "").lower() != kind.lower():
            continue
        rows.append(AircraftType(code=code, name=info["name"], manufacturer=info.get("manufacturer"),
                                 model=info.get("model"), kind=info.get("kind"), engines=info.get("engines"),
                                 engine_type=info.get("engine_type"), wtc=info.get("wtc")))
    emit(rows, opts, model=AircraftType, noun="type")


CATEGORIES = ("wide", "narrow", "turboprop", "military", "cargo")


@app.command("families")
@fli_command(network=False)
def families(
    query: Annotated[str | None, typer.Argument(
        metavar="[QUERY]", show_default=False,
        help="Resolve one family name as --type would (747, a380, Boeing-737), or part of a name.")] = None,
    category: Annotated[str | None, typer.Option(
        "--category", metavar="CATEGORY", help=f"Only one category: {', '.join(CATEGORIES)}.")] = None,
    *,
    opts: OutputOptions,
) -> None:
    """List the aircraft families accepted by [bold]--type[/] (works offline).

    --wide-body and --narrow-body select the families in the wide and narrow categories.

    Examples:
      [bold]fli aircraft families[/]
      [bold]fli aircraft families --category wide[/]
      [bold]fli aircraft families 747[/]
    """
    if category and category.lower() not in CATEGORIES:
        raise UsageError(f"Unknown category '{category}'.", hint=f"Use one of: {', '.join(CATEGORIES)}.")
    rows = list(lookups.aircraft_families())
    if query:
        try:
            rows = [lookups.find_family(query)]
        except ValueError:
            needle = query.lower()
            rows = [f for f in rows if needle in f.id or needle in f.name.lower()]
    if category:
        rows = [f for f in rows if f.category == category.lower()]
    emit([AircraftFamilyRow(f.id, f.name, f.category, list(f.codes)) for f in rows], opts,
         model=AircraftFamilyRow, noun="family")

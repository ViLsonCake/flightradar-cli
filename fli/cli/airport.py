"""`fli airport ...`: airport info, boards, weather, listings and disruptions."""

import difflib
import math
import re
import unicodedata
from typing import Annotated

import typer
from FlightRadarAPI import Countries

from fli import client
from fli.cli import aircraft_options as ac
from fli.cli.options import fli_command
from fli.errors import NotFoundError, UsageError
from fli.filters import BoardFilter, split_values
from fli.models import AirportInfo, BoardEntry, Disruption, Runway, Weather, dig, utc_offset_text
from fli.output import OutputOptions, emit, progress

app = typer.Typer(help="Airport information, arrival and departure boards, weather.", no_args_is_help=True)

CodeArg = Annotated[str, typer.Argument(metavar="CODE", help="IATA (LHR) or ICAO (EGLL) airport code.",
                                        show_default=False)]
FILTERS = "Board filters"
BOARD_PAGE_SIZE = 100


@app.command("get")
@fli_command
def get(
    code: CodeArg,
    details: Annotated[bool, typer.Option(
        "--details", "-d", help="Add ratings, delay indices, aircraft on ground and runways.")] = False,
    *,
    opts: OutputOptions,
) -> None:
    """Show an airport's location, timezone and links.

    Example: [bold]fli airport get LHR --details[/]
    """
    with progress(f"Looking up {code.upper()}…"):
        info = (AirportInfo.from_details(client.airport_details(code)) if details
                else AirportInfo.from_fr24(client.airport(code)))
    emit(info, opts, model=AirportInfo, record=True, title=info.name,
         default=[k for k in AirportInfo.DETAILS if k != "runways"] if details else AirportInfo.DEFAULT,
         sections=[("Runways", info.runways, Runway)] if details else [])


def _board(direction: str, code: str, limit: int, page: int, pages: int, flt: BoardFilter,
           opts: OutputOptions) -> None:
    code = client.validate_airport_code(code)
    key = "arrivals" if direction == "arrival" else "departures"
    rows: list[BoardEntry] = []
    seen: set[tuple] = set()
    name = offset = None

    with progress(f"Fetching {key} for {code}…"):
        # Unfiltered: just enough pages for --limit (FR24 serves at most 100 per
        # page). Filtered: scan full pages until enough rows match, so filters see
        # more than one screenful of flights.
        page_size = BOARD_PAGE_SIZE if flt.active else min(limit, BOARD_PAGE_SIZE)
        max_pages = pages if flt.active else math.ceil(limit / page_size)
        for current in range(page, page + max_pages):
            result = client.airport_details(code, limit=page_size, page=current)
            name = name or dig(result, "airport", "pluginData", "details", "name")
            offset = offset if offset is not None else dig(result, "airport", "pluginData", "details",
                                                            "timezone", "offset")
            board = dig(result, "airport", "pluginData", "schedule", key) or {}
            data = board.get("data") or []
            for entry in (BoardEntry.from_fr24(r, direction) for r in data):
                # The board can shift between page requests; never list a flight twice.
                row_key = (entry.id, entry.flight, entry.scheduled)
                if row_key not in seen and flt.matches(entry):
                    seen.add(row_key)
                    rows.append(entry)
            total_pages = dig(board, "page", "total") or current
            if len(rows) >= limit or current >= total_pages or not data:
                break

    title = f"{name or code} {key}"
    if offset is not None:
        title += f" (local time, UTC{utc_offset_text(offset)})"
    emit(rows[:limit], opts, model=BoardEntry, title=title, noun="flight",
         default=BoardEntry.ARRIVALS if direction == "arrival" else BoardEntry.DEPARTURES)


LimitOpt = Annotated[int, typer.Option("--limit", "-l", min=1, max=500, help="Maximum rows to show.")]
PageOpt = Annotated[int, typer.Option("--page", help="Board page to start from (FR24 pages; negative = earlier).")]
PagesOpt = Annotated[int, typer.Option(
    "--pages", min=1, max=20, rich_help_panel=FILTERS,
    help=f"With filters: how many pages of {BOARD_PAGE_SIZE} flights to scan for matches.")]
AirlineOpt = Annotated[list[str] | None, typer.Option(
    "--airline", "-a", rich_help_panel=FILTERS, metavar="AIRLINE",
    help="Airline ICAO/IATA code or part of its name; repeatable.")]
RegOpt = Annotated[list[str] | None, typer.Option(
    "--reg", "-r", rich_help_panel=FILTERS, metavar="REG", help="Registration or glob ('G-XLE*'); repeatable.")]
LiveOpt = Annotated[bool, typer.Option("--live", rich_help_panel=FILTERS, help="Only flights airborne now.")]
StatusOpt = Annotated[list[str] | None, typer.Option(
    "--status", rich_help_panel=FILTERS, metavar="TEXT",
    help="Status text contains this (delayed, landed, canceled, …).")]


@app.command("arrivals")
@fli_command
def arrivals(
    code: CodeArg,
    origin: Annotated[list[str] | None, typer.Option(
        "--from", rich_help_panel=FILTERS, metavar="AIRPORT",
        help="Origin airport (IATA or ICAO); repeatable.")] = None,
    family: ac.FamilyOpt = None,
    type_code: ac.CodeOpt = None,
    wide_body: ac.WideOpt = False,
    narrow_body: ac.NarrowOpt = False,
    airline: AirlineOpt = None,
    registration: RegOpt = None,
    live: LiveOpt = False,
    status: StatusOpt = None,
    limit: LimitOpt = 25,
    page: PageOpt = 1,
    pages: PagesOpt = 3,
    *,
    opts: OutputOptions,
) -> None:
    """Arrivals board, times in the airport's local time.

    Example: [bold]fli airport arrivals LHR --type A380 --type Boeing-747[/]
    """
    flt = BoardFilter(types=ac.resolve(family, type_code, wide_body, narrow_body), airlines=split_values(airline),
                      origins=split_values(origin), registrations=split_values(registration),
                      statuses=split_values(status), live_only=live)
    _board("arrival", code, limit, page, pages, flt, opts)


@app.command("departures")
@fli_command
def departures(
    code: CodeArg,
    destination: Annotated[list[str] | None, typer.Option(
        "--to", rich_help_panel=FILTERS, metavar="AIRPORT",
        help="Destination airport (IATA or ICAO); repeatable.")] = None,
    family: ac.FamilyOpt = None,
    type_code: ac.CodeOpt = None,
    wide_body: ac.WideOpt = False,
    narrow_body: ac.NarrowOpt = False,
    airline: AirlineOpt = None,
    registration: RegOpt = None,
    live: LiveOpt = False,
    status: StatusOpt = None,
    limit: LimitOpt = 25,
    page: PageOpt = 1,
    pages: PagesOpt = 3,
    *,
    opts: OutputOptions,
) -> None:
    """Departures board, times in the airport's local time.

    Example: [bold]fli airport departures EGLL --wide-body --airline BAW --status delayed[/]
    """
    flt = BoardFilter(types=ac.resolve(family, type_code, wide_body, narrow_body), airlines=split_values(airline),
                      destinations=split_values(destination), registrations=split_values(registration),
                      statuses=split_values(status), live_only=live)
    _board("departure", code, limit, page, pages, flt, opts)


@app.command("weather")
@fli_command
def weather(code: CodeArg, *, opts: OutputOptions) -> None:
    """Current weather and METAR at an airport.

    Example: [bold]fli airport weather KJFK --units metric[/]
    """
    with progress(f"Fetching weather for {code.upper()}…"):
        result = client.airport_details(code)
    report = Weather.from_details(code, result)
    if report.metar is None and report.temperature_c is None:
        raise NotFoundError(f"FR24 has no weather report for {code.upper()}.")
    name = dig(result, "airport", "pluginData", "details", "name") or code.upper()
    emit(report, opts, model=Weather, record=True, title=f"Weather at {name}")


def _country_slug(name: str) -> str:
    ascii_only = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")


def _resolve_countries(names: list[str]) -> list[str]:
    known = {c.value for c in Countries}
    slugs = []
    for name in names:
        slug = _country_slug(name)
        if slug not in known:
            close = difflib.get_close_matches(slug, sorted(known), n=3, cutoff=0.6)
            raise UsageError(f"Unknown country '{name}'.",
                             hint=f"Did you mean: {', '.join(close)}?" if close else
                             "Use the English name, e.g. 'united kingdom', 'germany', 'united states'.")
        slugs.append(slug)
    return slugs


@app.command("list")
@fli_command
def list_airports(
    country: Annotated[list[str], typer.Option(
        "--country", "-C", metavar="COUNTRY",
        help="Country name; repeatable: -C 'united kingdom' -C ireland.", show_default=False)],
    search: Annotated[str | None, typer.Option(
        "--search", "-s", help="Only airports whose name or code contains this.")] = None,
    *,
    opts: OutputOptions,
) -> None:
    """List a country's airports (names and codes).

    Example: [bold]fli airport list -C iceland[/]
    """
    slugs = _resolve_countries(country)
    with progress(f"Fetching airports for {', '.join(slugs)}…"):
        found = [AirportInfo.from_fr24(a) for a in client.airports(slugs)]
    if search:
        needle = search.lower()
        found = [a for a in found if any(needle in (v or "").lower() for v in (a.name, a.iata, a.icao))]
    emit(found, opts, model=AirportInfo, default=AirportInfo.LIST, noun="airport")


@app.command("disruptions")
@fli_command
def disruptions(
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, help="Maximum rows to show.")] = 20,
    *,
    opts: OutputOptions,
) -> None:
    """Airports with the worst delays right now, ranked by FR24's disruption index."""
    with progress("Fetching airport disruptions…"):
        data = client.disruptions()
    ranked = dig(data, "data", "rank") or []
    rows = [Disruption.from_fr24(i, row) for i, row in enumerate(ranked, start=1) if isinstance(row, dict)]
    emit(rows[:limit], opts, model=Disruption, title="Airport disruptions", noun="airport")

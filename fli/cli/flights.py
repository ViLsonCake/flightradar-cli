"""`fli flights live`: the live feed with filters."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Annotated

import typer
from curl_cffi.requests.exceptions import RequestException
from FlightRadarAPI import FlightRadarError

from fli import client
from fli.cli import aircraft_options as ac
from fli.cli.options import fli_command
from fli.errors import CliError, UsageError
from fli.filters import FlightFilter, FlightQuery, SortKey, sort_rows, split_values
from fli.geo import Bounds, bounds_around, distance_km, parse_bounds, parse_point, resolve_zone
from fli.models import LiveFlight
from fli.output import OutputOptions, emit, emit_count, progress, warn
from fli.units import parse_altitude, parse_distance, parse_speed

app = typer.Typer(help="Live flights from the Flightradar24 feed.", no_args_is_help=True)

FEED = "Feed filters (sent to FR24)"
AREA = "Area (pick one)"
LOCAL = "Flight filters"
SORTING = "Sorting and limits"
DETAILS_WARN_AT = 50
FEED_CAP = 1500  # FR24 returns at most this many flights per request without an account
DETAILS_WORKERS = 8


@app.command("live")
@fli_command
def live_flights(
    airline: Annotated[list[str] | None, typer.Option(
        "--airline", "-a", rich_help_panel=FEED, metavar="ICAO",
        help="Airline ICAO code; repeat or comma-separate: -a BAW,DLH.")] = None,
    registration: Annotated[list[str] | None, typer.Option(
        "--reg", "-r", rich_help_panel=FEED, metavar="REG",
        help="Aircraft registration (G-XLEA); repeatable, globs allowed.")] = None,
    family: ac.FamilyOpt = None,
    type_code: ac.CodeOpt = None,
    wide_body: ac.WideOpt = False,
    narrow_body: ac.NarrowOpt = False,
    on_ground: Annotated[bool, typer.Option("--on-ground", rich_help_panel=FEED, help="Only aircraft on the ground.")]
    = False,
    airborne: Annotated[bool, typer.Option("--airborne", rich_help_panel=FEED, help="Only aircraft in the air.")]
    = False,
    vehicles: Annotated[bool, typer.Option(
        "--include-vehicles", rich_help_panel=FEED, help="Include airport ground vehicles.")] = False,
    gliders: Annotated[bool, typer.Option("--include-gliders", rich_help_panel=FEED, help="Include gliders.")]
    = False,
    zone: Annotated[str | None, typer.Option(
        "--zone", "-z", rich_help_panel=AREA, help="Named zone: europe, europe.uk.london, … (see: fli zones).")]
    = None,
    bounds: Annotated[str | None, typer.Option(
        "--bounds", rich_help_panel=AREA, metavar="N,S,W,E", help="Box by latitude/longitude edges.")] = None,
    near: Annotated[str | None, typer.Option(
        "--near", rich_help_panel=AREA, metavar="CODE|LAT,LON", help="Around an airport or a point.")] = None,
    radius: Annotated[str, typer.Option(
        "--radius", rich_help_panel=AREA, metavar="DIST",
        help="Radius for --near: 50km, 30nm, 20mi (bare number uses --units).")] = "50km",
    origin: Annotated[list[str] | None, typer.Option(
        "--from", rich_help_panel=LOCAL, metavar="AIRPORT", help="Origin airport (IATA, or ICAO); repeatable.")] = None,
    destination: Annotated[list[str] | None, typer.Option(
        "--to", rich_help_panel=LOCAL, metavar="AIRPORT",
        help="Destination airport (IATA, or ICAO); repeatable.")] = None,
    route: Annotated[str | None, typer.Option(
        "--route", rich_help_panel=LOCAL, metavar="FROM-TO", help="Shortcut for --from/--to: LHR-JFK.")] = None,
    min_alt: Annotated[str | None, typer.Option(
        "--min-alt", rich_help_panel=LOCAL, metavar="ALT", help="Minimum altitude: FL300, 30000ft, 9000m.")] = None,
    max_alt: Annotated[str | None, typer.Option(
        "--max-alt", rich_help_panel=LOCAL, metavar="ALT", help="Maximum altitude.")] = None,
    min_speed: Annotated[str | None, typer.Option(
        "--min-speed", rich_help_panel=LOCAL, metavar="SPEED", help="Minimum ground speed: 450kt, 800kmh.")] = None,
    max_speed: Annotated[str | None, typer.Option(
        "--max-speed", rich_help_panel=LOCAL, metavar="SPEED", help="Maximum ground speed.")] = None,
    callsign: Annotated[list[str] | None, typer.Option(
        "--callsign", rich_help_panel=LOCAL, metavar="CALLSIGN", help="Callsign or glob: 'BAW*'; repeatable.")] = None,
    number: Annotated[list[str] | None, typer.Option(
        "--flight-number", rich_help_panel=LOCAL, metavar="NUMBER",
        help="Flight number or glob: 'BA1*'; repeatable.")] = None,
    squawk: Annotated[list[str] | None, typer.Option(
        "--squawk", rich_help_panel=LOCAL, metavar="CODE",
        help="Transponder code; --squawk 7700,7600,7500 finds emergencies.")]
    = None,
    sort: Annotated[SortKey | None, typer.Option(
        "--sort", "-s", rich_help_panel=SORTING, case_sensitive=False,
        help="Sort by this field (default: distance with --near, else FR24's order).")] = None,
    reverse: Annotated[bool, typer.Option("--reverse", rich_help_panel=SORTING, help="Reverse the sort.")] = False,
    limit: Annotated[int | None, typer.Option(
        "--limit", "-l", min=1, rich_help_panel=SORTING, help="Show at most this many flights.")] = None,
    count: Annotated[bool, typer.Option(
        "--count", rich_help_panel=SORTING, help="Print only the number of matching flights.")] = False,
    details: Annotated[bool, typer.Option(
        "--details", "-d", rich_help_panel=SORTING,
        help="Fetch each flight's details (status, FR24 names): one extra request per flight shown.")] = False,
    *,
    opts: OutputOptions,
) -> None:
    """List live flights, filtered on the FR24 side and locally.

    Examples:
      [bold]fli flights live --type Boeing-747 --type A380[/]
      [bold]fli flights live --code B748,A35K[/]
      [bold]fli flights live --wide-body --near LHR --radius 30km[/]
      [bold]fli flights live --zone europe --min-alt FL300 --sort speed --reverse --limit 10[/]
      [bold]fli flights live --squawk 7700 --json[/]
    """
    if on_ground and airborne:
        raise UsageError("--on-ground and --airborne exclude each other.")
    if sum(1 for area in (zone, bounds, near) if area) > 1:
        raise UsageError("Use only one of --zone, --bounds and --near.")
    if sort is SortKey.DISTANCE and not near:
        raise UsageError("--sort distance needs --near.")

    origins, destinations = split_values(origin), split_values(destination)
    if route:
        parts = [p.strip().upper() for p in route.split("-")]
        if len(parts) != 2 or not all(parts):
            raise UsageError(f"--route must look like LHR-JFK, got '{route}'.")
        origins.append(parts[0])
        destinations.append(parts[1])

    type_codes = ac.resolve(family, type_code, wide_body, narrow_body)
    units = opts.units
    try:
        min_alt_ft = parse_altitude(min_alt, units) if min_alt else None
        max_alt_ft = parse_altitude(max_alt, units) if max_alt else None
        min_speed_kt = parse_speed(min_speed, units) if min_speed else None
        max_speed_kt = parse_speed(max_speed, units) if max_speed else None
        radius_km = parse_distance(radius, units) if near else None
        area_bounds: Bounds | None = parse_bounds(bounds) if bounds else None
        point = parse_point(near) if near else None
    except ValueError as e:
        raise UsageError(str(e)) from None

    with progress("Fetching live flights…"):
        center = None
        if zone:
            try:
                _, area_bounds = resolve_zone(zone, client.zones())
            except ValueError as e:
                raise UsageError(str(e)) from None
        elif near:
            center = point or client.airport_position(near)
            area_bounds = bounds_around(center[0], center[1], radius_km)

        query = FlightQuery(
            airlines=split_values(airline), types=type_codes,
            registrations=split_values(registration), bounds=area_bounds,
            on_ground=on_ground, airborne=airborne, vehicles=vehicles, gliders=gliders,
        )
        flt = FlightFilter(
            types=query.types, registrations=query.registrations,
            callsigns=split_values(callsign), numbers=split_values(number), squawks=split_values(squawk),
            origins=[client.iata_for(c) for c in origins], destinations=[client.iata_for(c) for c in destinations],
            min_altitude=min_alt_ft, max_altitude=max_alt_ft, min_speed=min_speed_kt, max_speed=max_speed_kt,
            max_distance_km=radius_km, on_ground=True if on_ground else False if airborne else None,
        )
        raw = client.flights(query.get_flights_kwargs(), query.tracker_config())
        flights = [LiveFlight.from_fr24(f) for f in raw]

    if len(raw) >= FEED_CAP:
        warn(f"FR24 returned its maximum of {FEED_CAP} flights, so results may be incomplete. "
             "Narrow the request with --type, --code, --airline, --reg or an area (--zone, --near, --bounds).")

    if center is not None:
        for f in flights:
            if f.latitude is not None and f.longitude is not None:
                f.distance_km = round(distance_km(center[0], center[1], f.latitude, f.longitude), 2)
    flights = [f for f in flights if flt.matches(f)]

    if count:
        emit_count(len(flights), opts)
        return

    sort = sort or (SortKey.DISTANCE if center is not None else None)
    if sort is not None:
        flights = sort_rows(flights, sort, reverse)
    elif reverse:
        flights.reverse()
    if limit:
        flights = flights[:limit]
    if details:
        _add_details(flights)

    columns = list(LiveFlight.DEFAULT)
    if center is not None:
        columns.append("distance_km")
    if details:
        columns.append("status")
    emit(flights, opts, model=LiveFlight, default=columns, noun="flight")


def _add_details(flights: list[LiveFlight]) -> None:
    if len(flights) > DETAILS_WARN_AT:
        warn(f"Fetching details for {len(flights)} flights, one request each. "
             "Narrow the filters or use --limit to speed this up.")
    failed = 0
    with progress(f"Fetching details for {len(flights)} flights…"), \
            ThreadPoolExecutor(max_workers=DETAILS_WORKERS) as pool:
        futures = {pool.submit(client.flight_details, f.id): f for f in flights}
        for future in as_completed(futures):
            try:
                futures[future].apply_details(future.result())
            except (CliError, FlightRadarError, RequestException):
                failed += 1
    if failed:
        warn(f"No details for {failed} flight(s); they may have just landed.")

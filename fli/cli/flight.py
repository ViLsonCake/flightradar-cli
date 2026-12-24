"""`fli flight get`: one flight in detail."""

import re
from typing import Annotated

import typer

from fli import client
from fli.cli.options import fli_command
from fli.errors import NotFoundError
from fli.filters import FlightQuery
from fli.models import FlightDetails, TrailPoint
from fli.output import OutputOptions, emit, progress, warn

app = typer.Typer(help="Details of a single live flight.", no_args_is_help=True)

_FR24_ID = re.compile(r"^[0-9a-f]{8}$")


def _norm(value: str | None) -> str:
    return (value or "").upper().replace("-", "")


def find_live_flight_id(query: str) -> str:
    """Resolve an FR24 id, callsign, flight number or registration to a live flight's FR24 id."""
    q = query.strip()
    if _FR24_ID.match(q):
        return q

    wanted = _norm(q)
    hits = client.search(q, limit=20).get("live", [])
    exact = [h for h in hits if wanted in {_norm(h.get("detail", {}).get(k)) for k in ("callsign", "flight", "reg")}]
    if exact:
        if len(exact) > 1:
            warn(f"{len(exact)} live flights match '{q}'; showing {exact[0].get('label') or exact[0]['id']}.")
        return exact[0]["id"]

    # The search index can lag behind; ask the feed for the registration directly.
    by_reg = client.flights_by_registration(q, FlightQuery().tracker_config())
    if by_reg:
        return by_reg[0].id

    similar = [h.get("label") for h in hits[:5] if h.get("label")]
    raise NotFoundError(
        f"No live flight matches '{q}'.",
        hint=f"Similar live flights: {'; '.join(similar)}" if similar
        else f"It may not be flying right now. Try: fli search {q}",
    )


@app.command("get")
@fli_command
def get(
    query: Annotated[str, typer.Argument(
        metavar="QUERY", show_default=False,
        help="Callsign (BAW11), flight number (BA11), registration (G-XLEA) or FR24 id (431b05fe).")],
    trail: Annotated[bool, typer.Option(
        "--trail", help="Output the flight's track points instead, oldest first.")] = False,
    *,
    opts: OutputOptions,
) -> None:
    """Route, times, aircraft and position of a live flight.

    Examples:
      [bold]fli flight get BAW11[/]
      [bold]fli flight get G-XLEA --trail -o csv > track.csv[/]
    """
    with progress(f"Finding {query}…"):
        flight_id = find_live_flight_id(query)
        details = client.flight_details(flight_id)

    if trail:
        points = [TrailPoint.from_fr24(p) for p in reversed(details.get("trail") or []) if isinstance(p, dict)]
        emit(points, opts, model=TrailPoint, noun="point")
        return

    info = FlightDetails.from_fr24(flight_id, details)
    title = " / ".join(x for x in (info.flight, info.callsign) if x) or flight_id
    emit(info, opts, model=FlightDetails, record=True, title=title)

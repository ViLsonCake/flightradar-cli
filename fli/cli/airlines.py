"""`fli airlines ...`: the airline code table."""

from typing import Annotated

import typer

from fli import client, lookups
from fli.cli.options import fli_command
from fli.errors import NotFoundError, UsageError
from fli.models import Airline
from fli.output import OutputOptions, emit, err_console, progress, warn

app = typer.Typer(help="Airline names and codes.", no_args_is_help=True)


def _row(record: lookups.AirlineRecord) -> Airline:
    return Airline(icao=record.icao, iata=record.iata, name=record.name, fleet=record.fleet)


@app.command("list")
@fli_command
def list_airlines(
    search: Annotated[str | None, typer.Option(
        "--search", "-s", help="Only airlines whose name or code contains this.")] = None,
    refresh: Annotated[bool, typer.Option(
        "--refresh", help="Download FR24's current airline list (adds fleet sizes) and cache it.")] = False,
    *,
    opts: OutputOptions,
) -> None:
    """List airlines (bundled table; --refresh updates it from FR24).

    Example: [bold]fli airlines list -s lufthansa[/]
    """
    if refresh:
        with progress("Downloading FR24's airline list…"):
            fetched = client.airlines()
        if not fetched:
            raise NotFoundError("FR24 returned no airlines; kept the current table.")
        path = lookups.save_airlines_cache(fetched)
        err_console.print(f"[green]Cached {len(fetched)} airlines[/] in {path}")

    rows = [_row(r) for r in lookups.airlines().values()]
    if search:
        needle = search.lower()
        rows = [a for a in rows if needle in a.name.lower() or needle == (a.iata or "").lower()
                or needle in a.icao.lower()]
    rows.sort(key=lambda a: (-(a.fleet or 0), a.name.lower()))
    # Fleet sizes exist only after --refresh; don't show an empty column before that.
    columns = Airline.DEFAULT if any(a.fleet for a in rows) else ("icao", "iata", "name")
    emit(rows, opts, model=Airline, default=columns, noun="airline")


@app.command("get")
@fli_command(network=False)
def get(
    code: Annotated[str, typer.Argument(
        metavar="CODE", show_default=False, help="ICAO (BAW) or IATA (BA) airline code.")],
    *,
    opts: OutputOptions,
) -> None:
    """Look up an airline by its ICAO or IATA code.

    Example: [bold]fli airlines get DLH[/]
    """
    code = code.strip().upper()
    if len(code) not in (2, 3):
        raise UsageError(f"'{code}' is not an airline code.", hint="Use ICAO (3 letters) or IATA (2 characters).")
    matches = lookups.find_airlines(code)
    if not matches:
        raise NotFoundError(f"No airline with code '{code}'.", hint=f"Try: fli airlines list -s {code}")
    if len(matches) > 1:
        others = ", ".join(f"{m.icao} {m.name}" for m in matches[1:4])
        warn(f"IATA code {code} is shared; also used by: {others}.")
    emit(_row(matches[0]), opts, model=Airline, record=True, title=matches[0].name)

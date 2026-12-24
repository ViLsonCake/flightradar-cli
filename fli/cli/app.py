"""Root of the `fli` command tree."""

from typing import Annotated

import typer

from fli import __version__
from fli.cli import aircraft, airlines, airport, flight, flights, misc

app = typer.Typer(
    name="fli",
    help="Flightradar24 data in your terminal: live flights, airport boards, weather and more.\n\n"
         "Every command takes [bold]--json[/] / [bold]-o csv[/], [bold]--columns[/] and [bold]--units metric[/].",
    epilog="Exit codes: 0 ok, 1 error, 2 bad input, 3 not found, 4 FR24 unreachable or blocking.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
    pretty_exceptions_enable=False,
)

app.add_typer(flights.app, name="flights")
app.add_typer(flight.app, name="flight")
app.add_typer(airport.app, name="airport")
app.add_typer(aircraft.app, name="aircraft")
app.add_typer(airlines.app, name="airlines")
app.command("search")(misc.search)
app.command("zones")(misc.zones)
app.command("most-tracked")(misc.most_tracked)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"fli {__version__}")
        raise typer.Exit()


@app.callback()
def root(
    version: Annotated[bool, typer.Option(
        "--version", "-V", callback=_version, is_eager=True, help="Show the version and exit.")] = False,
) -> None:
    """Flightradar24 data in your terminal."""


def main() -> None:
    app()

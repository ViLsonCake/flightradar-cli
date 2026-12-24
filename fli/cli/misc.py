"""Top-level commands: search, zones, most-tracked."""

from enum import Enum
from typing import Annotated

import typer
from rich.markup import escape
from rich.tree import Tree

from fli import client
from fli.cli.options import fli_command
from fli.geo import flatten_zones, zone_bounds
from fli.models import SearchHit, TrackedFlight, Zone
from fli.output import OutputFormat, OutputOptions, console, emit, progress


class SearchKind(str, Enum):
    AIRPORT = "airport"
    OPERATOR = "operator"
    LIVE = "live"
    SCHEDULE = "schedule"
    AIRCRAFT = "aircraft"


@fli_command
def search(
    query: Annotated[str, typer.Argument(show_default=False, help="Anything: BAW11, Heathrow, G-XLEA, Lufthansa.")],
    kind: Annotated[list[SearchKind] | None, typer.Option(
        "--kind", "-k", case_sensitive=False, help="Only these result kinds; repeatable.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, max=100, help="Maximum results.")] = 20,
    *,
    opts: OutputOptions,
) -> None:
    """Search FR24 for airports, airlines, live flights, schedules and aircraft.

    Example: [bold]fli search heathrow[/]
    """
    with progress(f"Searching for {query}…"):
        found = client.search(query, limit=limit)
    wanted = {k.value for k in kind} if kind else None
    hits = [SearchHit.from_fr24(k, hit) for k, items in found.items() if wanted is None or k in wanted
            for hit in items if isinstance(hit, dict)]
    emit(hits[:limit], opts, model=SearchHit, noun="result")


@fli_command(network=False)
def zones(
    tree: Annotated[bool, typer.Option("--tree", help="Show zones as a tree (table output only).")] = False,
    *,
    opts: OutputOptions,
) -> None:
    """List the zones accepted by [bold]fli flights live --zone[/]."""
    raw = client.zones()
    rows = [Zone(path, *_edges(zone)) for path, zone in flatten_zones(raw).items()]
    if tree and opts.format is OutputFormat.TABLE and not opts.columns:
        root = Tree("[bold]zones[/]")
        _grow(root, raw)
        console.print(root)
        return
    emit(rows, opts, model=Zone, noun="zone")


def _edges(zone: dict) -> tuple[float, float, float, float]:
    b = zone_bounds(zone)
    return b.north, b.south, b.west, b.east


def _grow(node: Tree, zones: dict) -> None:
    for name, zone in zones.items():
        if isinstance(zone, dict) and "tl_y" in zone:
            _grow(node.add(escape(name)), zone.get("subzones", {}))


@fli_command
def most_tracked(
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, help="Maximum rows to show.")] = 10,
    *,
    opts: OutputOptions,
) -> None:
    """The flights most people are watching on Flightradar24 right now."""
    with progress("Fetching most tracked flights…"):
        data = client.most_tracked()
    rows = [TrackedFlight.from_fr24(r) for r in (data or {}).get("data") or [] if isinstance(r, dict)]
    emit(rows[:limit], opts, model=TrackedFlight, title="Most tracked flights", noun="flight")

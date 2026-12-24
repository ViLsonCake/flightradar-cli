"""Aircraft filters shared by `flights live` and the airport boards.

--type takes a family (Boeing-747 -> every 747 variant), --code exact ICAO codes,
and --wide-body / --narrow-body whole categories. They combine with OR: a flight
passes if its type code is in any of them.
"""

from typing import Annotated

import typer

from fli.errors import UsageError
from fli.filters import aircraft_codes

PANEL = "Aircraft filters"

FamilyOpt = Annotated[list[str] | None, typer.Option(
    "--type", "-t", rich_help_panel=PANEL, metavar="FAMILY",
    help="Aircraft family, all variants: Boeing-747, A380, 737-max, CRJ; repeatable (see: fli aircraft families).")]
CodeOpt = Annotated[list[str] | None, typer.Option(
    "--code", rich_help_panel=PANEL, metavar="CODE",
    help="Exact ICAO type code: B748, A35K; repeatable. Globs like 'B77*' expand to matching codes.")]
WideOpt = Annotated[bool, typer.Option(
    "--wide-body", rich_help_panel=PANEL, help="Wide-body (twin-aisle) airliners: 747, 777, A330, A380, ….")]
NarrowOpt = Annotated[bool, typer.Option(
    "--narrow-body", rich_help_panel=PANEL,
    help="Narrow-body (single-aisle) jets: 737, A320, 757, E-Jets, CRJ, ….")]


def resolve(families: list[str] | None, codes: list[str] | None, wide_body: bool, narrow_body: bool) -> list[str]:
    try:
        return aircraft_codes(families, codes, wide_body=wide_body, narrow_body=narrow_body)
    except ValueError as e:
        raise UsageError(str(e), hint="List the families with: fli aircraft families") from None

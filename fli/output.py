"""Rendering of command results as a Rich table, JSON or CSV.

Commands never print data themselves: they build model objects and hand them to
`emit()`, which applies the user's output format, units and column selection.
stdout carries only data; progress, warnings and errors go to stderr.
"""

import contextlib
import csv
import dataclasses
import json
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from fli import units as u
from fli.errors import UsageError
from fli.units import Units

console = Console(highlight=False, soft_wrap=False)
err_console = Console(stderr=True, highlight=False)


class OutputFormat(str, Enum):
    TABLE = "table"
    JSON = "json"
    CSV = "csv"


class Kind(Enum):
    TEXT = "text"
    INT = "int"
    FLOAT = "float"
    COORD = "coord"
    ALTITUDE = "altitude"
    SPEED = "speed"
    VSPEED = "vspeed"
    DISTANCE = "distance"
    HEADING = "heading"
    PERCENT = "percent"
    BOOL = "bool"
    TIME = "time"          # Unix timestamp shown as HH:MM UTC
    DATETIME = "datetime"  # Unix timestamp shown as YYYY-MM-DD HH:MM UTC


_UNIT_KINDS = {Kind.ALTITUDE: "altitude", Kind.SPEED: "speed", Kind.VSPEED: "vspeed", Kind.DISTANCE: "distance"}
_NUMERIC_KINDS = {Kind.INT, Kind.FLOAT, Kind.COORD, Kind.PERCENT, Kind.HEADING, *_UNIT_KINDS}


@dataclasses.dataclass(frozen=True)
class Column:
    key: str
    header: str | None = None
    kind: Kind = Kind.TEXT
    # Optional table/CSV formatter receiving the whole row, for cells that need
    # context from other fields (e.g. a time shown in the airport's local zone).
    render: Callable[[Any, Units], str | None] | None = None

    @property
    def title(self) -> str:
        return self.header or self.key.replace("_", " ").capitalize()


@dataclasses.dataclass
class OutputOptions:
    format: OutputFormat = OutputFormat.TABLE
    units: Units = Units.AVIATION
    columns: list[str] | None = None
    verbose: bool = False

    @property
    def is_json(self) -> bool:
        return self.format is OutputFormat.JSON


# --- value access and formatting -----------------------------------------------------

def value_of(row: Any, key: str) -> Any:
    if isinstance(row, dict):
        return row.get(key)
    return getattr(row, key, None)


def to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, Enum):
        return obj.value
    return obj


def fmt_time(ts: int | None, offset_seconds: int | None = 0) -> str | None:
    """HH:MM for a Unix timestamp, shifted by a UTC offset (0 = UTC)."""
    if not isinstance(ts, (int, float)) or ts <= 0:
        return None
    tz = timezone(timedelta(seconds=offset_seconds or 0))
    return datetime.fromtimestamp(ts, tz).strftime("%H:%M")


def fmt_datetime(ts: int | None) -> str | None:
    if not isinstance(ts, (int, float)) or ts <= 0:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _convert(value: float, kind: Kind, units: Units) -> float:
    if kind is Kind.ALTITUDE:
        return u.altitude(value, units)
    if kind is Kind.SPEED:
        return u.speed(value, units)
    if kind is Kind.VSPEED:
        return u.vspeed(value, units)
    if kind is Kind.DISTANCE:
        return u.distance(value, units)
    return value


def format_value(value: Any, kind: Kind, units: Units, *, with_unit: bool = False) -> str | None:
    """Human text for a cell; None means 'no value'."""
    if value is None or value == "":
        return None
    if kind is Kind.BOOL:
        return "yes" if value else "no"
    if kind is Kind.TIME:
        return fmt_time(value)
    if kind is Kind.DATETIME:
        return fmt_datetime(value)
    if kind is Kind.TEXT or not isinstance(value, (int, float)):
        return str(value)

    suffix = f" {u.unit_label(_UNIT_KINDS[kind], units)}" if with_unit and kind in _UNIT_KINDS else ""
    number = _convert(value, kind, units)
    if kind is Kind.VSPEED:
        if units is Units.METRIC:
            return f"{number:+.1f}{suffix}" if number else f"0{suffix}"
        return f"{number:+,.0f}{suffix}" if number else f"0{suffix}"
    if kind is Kind.DISTANCE:
        return f"{number:,.1f}{suffix}"
    if kind is Kind.HEADING:
        return f"{number:.0f}°"
    if kind is Kind.PERCENT:
        return f"{number * 100:.0f}%"
    if kind is Kind.COORD:
        return f"{number:.4f}"
    if kind is Kind.FLOAT:
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    return f"{number:,.0f}{suffix}"


def _csv_value(value: Any, kind: Kind, units: Units) -> Any:
    if value is None:
        return ""
    if kind in (Kind.TIME, Kind.DATETIME) and isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    if kind in _UNIT_KINDS and isinstance(value, (int, float)):
        converted = _convert(value, kind, units)
        return round(converted, 1) if kind in (Kind.DISTANCE, Kind.VSPEED) else round(converted)
    if isinstance(value, (list, dict)) or (dataclasses.is_dataclass(value) and not isinstance(value, type)):
        return json.dumps(to_jsonable(value), ensure_ascii=False)
    return value


def _csv_header(col: Column, units: Units) -> str:
    if col.kind in _UNIT_KINDS:
        label = u.unit_label(_UNIT_KINDS[col.kind], units).replace("/", "")
        return f"{col.key}_{label}"
    return col.key


def _table_header(col: Column, units: Units) -> str:
    if col.kind in _UNIT_KINDS:
        return f"{col.title} ({u.unit_label(_UNIT_KINDS[col.kind], units)})"
    return col.title


def _cell(row: Any, col: Column, units: Units, *, with_unit: bool = False) -> str | None:
    """Rich-markup text for a table cell. Renderers return markup and escape their own data."""
    if col.render is not None:
        return col.render(row, units)
    text = format_value(value_of(row, col.key), col.kind, units, with_unit=with_unit)
    return escape(text) if text is not None else None


# --- column selection ---------------------------------------------------------------

def resolve_columns(model: type, default: Sequence[str] | None, selected: list[str] | None) -> list[Column]:
    """Column specs for the model, in the order the user asked for (or the default order)."""
    specs: dict[str, Column] = {c.key: c for c in getattr(model, "COLUMNS", ())}
    fields = [f.name for f in dataclasses.fields(model)] if dataclasses.is_dataclass(model) else list(specs)
    available = list(dict.fromkeys([*specs, *fields]))

    keys = selected or list(default or getattr(model, "DEFAULT", ()) or available)
    unknown = [k for k in keys if k not in available]
    if unknown:
        raise UsageError(
            f"Unknown column(s): {', '.join(unknown)}.",
            hint=f"Available: {', '.join(available)}",
        )
    return [specs.get(k) or Column(k) for k in keys]


def parse_columns(text: str | None) -> list[str] | None:
    if not text:
        return None
    keys = [part.strip() for part in text.split(",") if part.strip()]
    return keys or None


# --- emitters -----------------------------------------------------------------------

def emit(
    data: Any,
    opts: OutputOptions,
    *,
    model: type,
    default: Sequence[str] | None = None,
    record: bool = False,
    title: str | None = None,
    noun: str = "result",
    sections: Iterable[tuple[str, Sequence[Any], type]] = (),
) -> None:
    """Print a list of rows (or one record when `record=True`) in the chosen format.

    `sections` are extra (title, rows, model) tables shown under a record in table
    mode only: in JSON they are already part of the record's own fields.
    """
    columns = resolve_columns(model, default, opts.columns)

    if opts.format is OutputFormat.JSON:
        _emit_json(data, opts, record)
    elif opts.format is OutputFormat.CSV:
        _emit_csv([data] if record else list(data), columns, opts.units)
    elif record:
        _emit_record(data, columns, opts.units, title)
        for section_title, rows, section_model in sections:
            if rows:
                console.print()
                section_cols = resolve_columns(section_model, None, None)
                _emit_table(rows, section_cols, opts.units, section_title, noun=None)
    else:
        _emit_table(list(data), columns, opts.units, title, noun=noun)


def emit_count(count: int, opts: OutputOptions) -> None:
    if opts.format is OutputFormat.JSON:
        _print_json({"count": count})
    elif opts.format is OutputFormat.CSV:
        _emit_csv([{"count": count}], [Column("count", kind=Kind.INT)], opts.units)
    else:
        console.print(str(count))


def emit_json(obj: Any) -> None:
    _print_json(to_jsonable(obj))


def _emit_json(data: Any, opts: OutputOptions, record: bool) -> None:
    def trim(item: Any) -> Any:
        full = to_jsonable(item)
        if opts.columns and isinstance(full, dict):
            return {k: full.get(k) for k in opts.columns}
        return full

    _print_json(trim(data) if record else [trim(item) for item in data])


def _print_json(obj: Any) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def _emit_csv(rows: Sequence[Any], columns: list[Column], units: Units) -> None:
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow([_csv_header(c, units) for c in columns])
    for row in rows:
        out = []
        for col in columns:
            raw = value_of(row, col.key)
            # Composite text cells (render=...) use their rendered text; plain
            # values stay machine-readable.
            if col.render is not None and col.kind is Kind.TEXT and raw is None:
                out.append(Text.from_markup(col.render(row, units) or "").plain)
            else:
                out.append(_csv_value(raw, col.kind, units))
        writer.writerow(out)


def plural(noun: str) -> str:
    return noun[:-1] + "ies" if noun.endswith("y") and noun[-2:-1] not in "aeiou" else noun + "s"


def _emit_table(rows: Sequence[Any], columns: list[Column], units: Units, title: str | None,
                noun: str | None) -> None:
    if not rows:
        err_console.print(f"[yellow]No {plural(noun or 'result')} found.[/]")
        return
    caption = f"{len(rows)} {noun if len(rows) == 1 else plural(noun)}" if noun else None
    table = Table(box=box.SIMPLE_HEAD, header_style="bold", title=title, title_justify="left",
                  caption=caption, caption_justify="left", pad_edge=False)
    for col in columns:
        numeric = col.kind in _NUMERIC_KINDS
        table.add_column(_table_header(col, units), justify="right" if numeric else "left",
                         no_wrap=numeric or col.kind in (Kind.TIME, Kind.DATETIME))
    for row in rows:
        table.add_row(*[_cell(row, col, units) or "[dim]-[/]" for col in columns])
    console.print(table)


def _emit_record(row: Any, columns: list[Column], units: Units, title: str | None) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold cyan", no_wrap=True)
    grid.add_column()
    for col in columns:
        text = _cell(row, col, units, with_unit=True)
        if text is not None:
            grid.add_row(col.title, text)
    if title:
        console.print(f"[bold]{title}[/]")
    console.print(grid)


# --- stderr helpers -----------------------------------------------------------------

def warn(message: str) -> None:
    err_console.print(f"[yellow]Warning:[/] {message}")


@contextlib.contextmanager
def progress(message: str) -> Iterator[None]:
    """Spinner on stderr while a slow request runs; silent when stderr is not a terminal."""
    if not err_console.is_terminal:
        yield
        return
    with err_console.status(message, spinner="dots"):
        yield

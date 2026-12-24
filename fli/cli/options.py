"""Options shared by every command, and the decorator that adds them.

Typer's global options must come *before* the subcommand, which is not how
people type (`fli airport get LHR --json`). `@fli_command` instead appends the
shared options to each command's own signature, builds an `OutputOptions` for it,
and maps every failure to a message on stderr plus a meaningful exit code.
"""

import functools
import inspect
import json
import os
import sys
from collections.abc import Callable
from typing import Annotated, Any

import typer
from curl_cffi.requests.exceptions import HTTPError, RequestException
from FlightRadarAPI import AirportNotFoundError, CloudflareError, FlightRadarError
from rich.markup import escape

from fli import client
from fli.errors import EXIT_BROKEN_PIPE, EXIT_ERROR, EXIT_NETWORK, EXIT_NOT_FOUND, CliError
from fli.output import OutputFormat, OutputOptions, err_console, parse_columns
from fli.units import Units

OUTPUT_PANEL = "Output"
CONNECTION_PANEL = "Connection"

OutputOpt = Annotated[OutputFormat, typer.Option(
    "--output", "-o", envvar="FLI_OUTPUT", case_sensitive=False, rich_help_panel=OUTPUT_PANEL,
    help="Output format. [env: FLI_OUTPUT]", show_envvar=False)]
JsonOpt = Annotated[bool, typer.Option(
    "--json", rich_help_panel=OUTPUT_PANEL, help="Shortcut for --output json.")]
UnitsOpt = Annotated[Units, typer.Option(
    "--units", "-u", envvar="FLI_UNITS", case_sensitive=False, rich_help_panel=OUTPUT_PANEL, show_envvar=False,
    help="Units for tables, CSV and bare filter values: aviation (ft, kt, fpm, nm) or metric (m, km/h, m/s, km). "
         "JSON always uses FR24's raw units. [env: FLI_UNITS]")]
ColumnsOpt = Annotated[str | None, typer.Option(
    "--columns", "-c", rich_help_panel=OUTPUT_PANEL, metavar="FIELDS",
    help="Comma-separated fields to show, in order (also trims JSON). Any field of the JSON output works.")]
VerboseOpt = Annotated[bool, typer.Option(
    "--verbose", "-v", envvar="FLI_DEBUG", rich_help_panel=OUTPUT_PANEL, show_envvar=False,
    help="Show full tracebacks on errors.")]
TimeoutOpt = Annotated[int, typer.Option(
    "--timeout", envvar="FLI_TIMEOUT", min=1, rich_help_panel=CONNECTION_PANEL, show_envvar=False,
    help="Request timeout in seconds. [env: FLI_TIMEOUT]")]
RetriesOpt = Annotated[int, typer.Option(
    "--retries", envvar="FLI_RETRIES", min=1, max=10, rich_help_panel=CONNECTION_PANEL, show_envvar=False,
    help="Attempts per request when FR24 or the network fails transiently. [env: FLI_RETRIES]")]

_OUTPUT_PARAMS: dict[str, tuple[Any, Any]] = {
    "fli_output": (OutputOpt, OutputFormat.TABLE),
    "fli_json": (JsonOpt, False),
    "fli_units": (UnitsOpt, Units.AVIATION),
    "fli_columns": (ColumnsOpt, None),
    "fli_verbose": (VerboseOpt, False),
}
_NETWORK_PARAMS: dict[str, tuple[Any, Any]] = {
    "fli_timeout": (TimeoutOpt, client.DEFAULT_TIMEOUT),
    "fli_retries": (RetriesOpt, client.DEFAULT_RETRIES),
}


def fli_command(func: Callable | None = None, *, network: bool = True) -> Callable:
    """Add the shared options to a command; the command receives them as `opts: OutputOptions`."""
    if func is None:
        return functools.partial(fli_command, network=network)

    extra = {**_OUTPUT_PARAMS, **(_NETWORK_PARAMS if network else {})}
    signature = inspect.signature(func)
    own = [p for p in signature.parameters.values() if p.name != "opts"]
    added = [inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=ann, default=default)
             for name, (ann, default) in extra.items()]

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        shared = {name: kwargs.pop(name, default) for name, (_, default) in extra.items()}
        opts = OutputOptions(
            format=OutputFormat.JSON if shared["fli_json"] else shared["fli_output"],
            units=shared["fli_units"],
            columns=parse_columns(shared["fli_columns"]),
            verbose=shared["fli_verbose"],
        )
        if network:
            client.configure(timeout=shared["fli_timeout"], retries=shared["fli_retries"])
        return run_guarded(lambda: func(*args, opts=opts, **kwargs), opts)

    wrapper.__signature__ = signature.replace(parameters=[*own, *added])  # type: ignore[attr-defined]
    wrapper.__annotations__ = {**{k: v for k, v in func.__annotations__.items() if k != "opts"},
                               **{name: ann for name, (ann, _) in extra.items()}}
    return wrapper


def run_guarded(call: Callable[[], Any], opts: OutputOptions) -> Any:
    """Run a command body, turning every known failure into a message and an exit code."""
    try:
        return call()
    except (typer.Exit, typer.Abort, typer.BadParameter):
        raise
    except CliError as e:
        fail(opts, e.message, e.exit_code, e.hint)
    except AirportNotFoundError as e:
        fail(opts, str(e) or "Airport not found.", EXIT_NOT_FOUND,
             "Check the code, or find it with: fli search <name>")
    except CloudflareError:
        fail(opts, "Flightradar24 blocked the request (Cloudflare bot protection).", EXIT_NETWORK,
             "Wait a moment and try again, or retry automatically with --retries 3.")
    except HTTPError as e:
        _http_failure(opts, e)
    except RequestException as e:
        fail(opts, f"Could not reach Flightradar24: {e}", EXIT_NETWORK,
             "Check your connection, or raise --timeout / --retries.")
    except BrokenPipeError:
        # The reader went away (e.g. `| head`): stop quietly, like other Unix tools.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        raise typer.Exit(EXIT_BROKEN_PIPE) from None
    except FlightRadarError as e:
        fail(opts, f"Flightradar24 error: {e}", EXIT_ERROR)
    except KeyboardInterrupt:
        raise typer.Exit(130) from None
    except Exception as e:
        if opts.verbose:
            raise
        fail(opts, f"Unexpected error: {e}", EXIT_ERROR, "Run again with --verbose for the full traceback.")


def _http_failure(opts: OutputOptions, error: HTTPError) -> None:
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status == 429:
        fail(opts, "Flightradar24 is rate limiting requests (HTTP 429).", EXIT_NETWORK,
             "Wait a minute before trying again.")
    if status == 404:
        fail(opts, "Flightradar24 has no such resource (HTTP 404).", EXIT_NOT_FOUND)
    if status == 403:
        fail(opts, "Flightradar24 refused the request (HTTP 403).", EXIT_NETWORK,
             "Wait a moment and try again, or retry automatically with --retries 3.")
    if status is not None and status >= 500:
        fail(opts, f"Flightradar24 server error (HTTP {status}).", EXIT_NETWORK,
             "FR24 is having trouble; try again shortly, or use --retries 3.")
    fail(opts, f"Flightradar24 request failed: {error}", EXIT_NETWORK)


def fail(opts: OutputOptions, message: str, code: int, hint: str | None = None) -> None:
    if opts.verbose and sys.exc_info()[0] is not None:
        err_console.print_exception()
    if opts.is_json:
        payload = {"error": message, "code": code, **({"hint": hint} if hint else {})}
        sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
    else:
        err_console.print(f"[bold red]Error:[/] {escape(message)}", soft_wrap=True, emoji=False)
        if hint:
            err_console.print(f"[dim]{escape(hint)}[/]", soft_wrap=True, emoji=False)
    raise typer.Exit(code)

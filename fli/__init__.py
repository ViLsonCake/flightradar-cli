"""fli: a command-line client for Flightradar24 data."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("fli")
except PackageNotFoundError:  # running from a source checkout without installing
    __version__ = "0.0.0"

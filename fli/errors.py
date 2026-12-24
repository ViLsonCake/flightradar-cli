"""CLI-level errors. Each carries the process exit code it maps to."""

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_NETWORK = 4
EXIT_BROKEN_PIPE = 141  # 128 + SIGPIPE: what a shell reports when the reader closed the pipe


class CliError(Exception):
    exit_code = EXIT_ERROR

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint


class UsageError(CliError):
    """Bad input the user can fix (invalid code, malformed value, conflicting options)."""

    exit_code = EXIT_USAGE


class NotFoundError(CliError):
    """The thing asked for does not exist or is not flying right now."""

    exit_code = EXIT_NOT_FOUND


class NetworkError(CliError):
    """Flightradar24 could not be reached or refused the request."""

    exit_code = EXIT_NETWORK

"""Stable CLI error types and exit codes."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class ExitCode(IntEnum):
    OK = 0
    USAGE = 2
    AUTH = 3
    CONNECTION = 4
    NOT_FOUND = 5
    API = 6
    PARTIAL = 7
    CONFIRMATION = 8
    IO = 9


@dataclass(slots=True)
class CLIError(Exception):
    code: str
    message: str
    exit_code: ExitCode
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message

    def as_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {
            "code": self.code,
            "exitCode": int(self.exit_code),
            "message": self.message,
        }
        if self.details:
            error["details"] = self.details
        return {"error": error, "ok": False}


class UsageError(CLIError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(code, message, ExitCode.USAGE, details)


class AuthError(CLIError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(code, message, ExitCode.AUTH, details)


class ConnectionError(CLIError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(code, message, ExitCode.CONNECTION, details)


class NotFoundError(CLIError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__("not_found", message, ExitCode.NOT_FOUND, details)


class APIError(CLIError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(code, message, ExitCode.API, details)


class PartialFailureError(CLIError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__("partial_failure", message, ExitCode.PARTIAL, details)


class ConfirmationError(CLIError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(
            "confirmation_required", message, ExitCode.CONFIRMATION, details
        )


class IOErrorCLI(CLIError):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(code, message, ExitCode.IO, details)

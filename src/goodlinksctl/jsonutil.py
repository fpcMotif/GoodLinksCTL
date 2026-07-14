"""Canonical JSON and safe text helpers."""

from __future__ import annotations

import json
import re
from typing import Any


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def canonical_json(value: Any) -> str:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            separators=(",", ": "),
        )
        + "\n"
    )


def sanitize_terminal(value: Any) -> str:
    text = "" if value is None else str(value)
    return _CONTROL.sub("�", text.replace("\r", " ").replace("\n", " "))


def sanitize_tty_stream(value: str) -> str:
    """Preserve text layout while neutralizing terminal control sequences."""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = _OSC.sub("", _ANSI.sub("", text))
    return _CONTROL.sub("�", text)


def visible_width(value: str) -> int:
    return len(_ANSI.sub("", value))

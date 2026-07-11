"""Human-readable and canonical machine output."""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
from datetime import datetime
from typing import Any, Iterable, Sequence

from .jsonutil import canonical_json, sanitize_terminal


PINK_TOP = (255, 74, 115)
PINK_BOTTOM = (212, 31, 61)
WHITE = (255, 255, 255)
DIM = (151, 151, 160)


FONT: dict[str, tuple[str, ...]] = {
    "A": (" ███ ", "█   █", "█████", "█   █", "█   █"),
    "C": (" ████", "█    ", "█    ", "█    ", " ████"),
    "D": ("████ ", "█   █", "█   █", "█   █", "████ "),
    "G": (" ████", "█    ", "█  ██", "█   █", " ███ "),
    "I": ("█████", "  █  ", "  █  ", "  █  ", "█████"),
    "K": ("█   █", "█  █ ", "███  ", "█  █ ", "█   █"),
    "L": ("█    ", "█    ", "█    ", "█    ", "█████"),
    "N": ("█   █", "██  █", "█ █ █", "█  ██", "█   █"),
    "O": (" ███ ", "█   █", "█   █", "█   █", " ███ "),
    "S": (" ████", "█    ", " ███ ", "    █", "████ "),
    "T": ("█████", "  █  ", "  █  ", "  █  ", "  █  "),
}


def _rgb(text: str, color: tuple[int, int, int], enabled: bool) -> str:
    if not enabled:
        return text
    return f"\x1b[38;2;{color[0]};{color[1]};{color[2]}m{text}\x1b[0m"


def color_enabled(*, no_color: bool, stream: Any = sys.stdout) -> bool:
    return (
        not no_color
        and "NO_COLOR" not in os.environ
        and bool(getattr(stream, "isatty", lambda: False)())
    )


def _gradient(row: int, rows: int = 7) -> tuple[int, int, int]:
    ratio = row / max(rows - 1, 1)
    return (
        round(PINK_TOP[0] + (PINK_BOTTOM[0] - PINK_TOP[0]) * ratio),
        round(PINK_TOP[1] + (PINK_BOTTOM[1] - PINK_TOP[1]) * ratio),
        round(PINK_TOP[2] + (PINK_BOTTOM[2] - PINK_TOP[2]) * ratio),
    )


def splash(*, color: bool) -> str:
    logo_rows: list[list[tuple[str, tuple[int, int, int]]]] = [
        [("╭──────────────╮", _gradient(0))],
        [("│   ", _gradient(1)), ("╭──────╮", WHITE), ("   │", _gradient(1))],
        [
            ("│   ", _gradient(2)),
            ("│  ", WHITE),
            ("★", _gradient(2)),
            ("   │", WHITE),
            ("   │", _gradient(2)),
        ],
        [("│   ", _gradient(3)), ("│      │", WHITE), ("   │", _gradient(3))],
        [("│   ", _gradient(4)), ("│  ╱╲  │", WHITE), ("   │", _gradient(4))],
        [("│   ", _gradient(5)), ("╰╱    ╲╯", WHITE), ("   │", _gradient(5))],
        [("╰──────────────╯", _gradient(6))],
    ]
    mark = ["".join(_rgb(text, tone, color) for text, tone in row) for row in logo_rows]
    good = "GOODLINKS"
    ctl = "CTL"
    letters: list[str] = []
    for row in range(5):
        left = " ".join(FONT[character][row] for character in good)
        right = " ".join(FONT[character][row] for character in ctl)
        letters.append(
            _rgb(left, _gradient(row + 1), color) + "  " + _rgb(right, WHITE, color)
        )
    name_rows = [
        "",
        *letters,
        _rgb("GoodLinks", PINK_TOP, color) + _rgb("CTL", WHITE, color),
    ]
    lines = []
    for index in range(7):
        lines.append(f"{mark[index]}   {name_rows[index]}")
    return "\n".join(lines)


def _truncate(value: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(value) <= width:
        return value
    if width == 1:
        return "…"
    return value[: width - 1] + "…"


def table(
    headers: Sequence[str], rows: Iterable[Sequence[Any]], *, width: int | None = None
) -> str:
    materialized = [[sanitize_terminal(cell) for cell in row] for row in rows]
    if not materialized:
        return "No results."
    header_values = [sanitize_terminal(header) for header in headers]
    column_widths = [len(header) for header in header_values]
    for row in materialized:
        for index, cell in enumerate(row):
            column_widths[index] = max(column_widths[index], len(cell))
    terminal_width = width or shutil.get_terminal_size((110, 24)).columns
    natural = sum(column_widths) + 3 * (len(column_widths) - 1)
    while natural > terminal_width and max(column_widths) > 8:
        index = max(range(len(column_widths)), key=column_widths.__getitem__)
        column_widths[index] -= 1
        natural -= 1

    def render(row: Sequence[str]) -> str:
        return " │ ".join(
            _truncate(value, column_widths[index]).ljust(column_widths[index])
            for index, value in enumerate(row)
        ).rstrip()

    separator = "─┼─".join("─" * item for item in column_widths)
    return "\n".join(
        [render(header_values), separator, *(render(row) for row in materialized)]
    )


def _date(value: Any) -> str:
    if not value:
        return "—"
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return sanitize_terminal(text)


def render_links(links: list[dict[str, Any]], mode: str) -> str:
    if mode == "json":
        return canonical_json(links)
    if mode == "plain":
        blocks = []
        for link in links:
            status = "read" if link.get("readAt") else "unread"
            if link.get("starred"):
                status += ", starred"
            tags = ", ".join(link.get("tags") or []) or "—"
            blocks.append(
                "\n".join(
                    [
                        sanitize_terminal(link.get("title") or "Untitled"),
                        f"  ID: {sanitize_terminal(link.get('id'))}",
                        f"  URL: {sanitize_terminal(link.get('url'))}",
                        f"  Status: {status}",
                        f"  Tags: {sanitize_terminal(tags)}",
                    ]
                )
            )
        return "\n\n".join(blocks) if blocks else "No links."
    rows = []
    for link in links:
        flags = ("★" if link.get("starred") else "·") + (
            " R" if link.get("readAt") else " U"
        )
        rows.append(
            [
                link.get("id", ""),
                flags,
                _date(link.get("addedAt")),
                link.get("title") or "Untitled",
                ", ".join(link.get("tags") or []),
                link.get("url", ""),
            ]
        )
    return table(["ID", "STATE", "SAVED", "TITLE", "TAGS", "URL"], rows)


def render_highlights(highlights: list[dict[str, Any]], mode: str) -> str:
    if mode == "json":
        return canonical_json(highlights)
    if mode == "plain":
        blocks = []
        for item in highlights:
            blocks.append(
                "\n".join(
                    [
                        sanitize_terminal(item.get("content")),
                        f"  ID: {sanitize_terminal(item.get('id'))}",
                        f"  Link: {sanitize_terminal(item.get('linkID'))}",
                        f"  Note: {sanitize_terminal(item.get('note') or '—')}",
                    ]
                )
            )
        return "\n\n".join(blocks) if blocks else "No highlights."
    return table(
        ["ID", "LINK ID", "CREATED", "CONTENT", "NOTE"],
        [
            [
                item.get("id", ""),
                item.get("linkID", ""),
                _date(item.get("createdAt")),
                item.get("content", ""),
                item.get("note") or "",
            ]
            for item in highlights
        ],
    )


def render_lists(items: list[dict[str, Any]], mode: str) -> str:
    if mode == "json":
        return canonical_json(items)
    if mode == "plain":
        return "\n".join(
            f"{sanitize_terminal(item.get('id'))}\t{sanitize_terminal(item.get('name'))}"
            for item in items
        )
    return table(
        ["ID", "NAME"], [[item.get("id", ""), item.get("name", "")] for item in items]
    )


def render_tags(items: list[str], mode: str) -> str:
    if mode == "json":
        return canonical_json(items)
    if mode == "plain":
        return "\n".join(sanitize_terminal(item) for item in items)
    return table(["TAG"], [[item] for item in items])


def human_error(code: str, message: str, details: dict[str, Any]) -> str:
    result = f"error[{code}]: {sanitize_terminal(message)}"
    suggestion = details.get("suggestion")
    if suggestion:
        result += f"\nDid you mean `{sanitize_terminal(suggestion)}`?"
    return result


def wrap_note(text: str, width: int = 88) -> str:
    return "\n".join(textwrap.wrap(text, width=width))

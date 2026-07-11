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


ICON_PIXELS = (
    "    PPPPPPPP    ",
    "  PPPPPPPPPPPP  ",
    " PPPPPPPPPPPPPP ",
    "PPPPWWWWWWWWPPPP",
    "PPPWWWWWWWWWWPPP",
    "PPPWWWWSSWWWWPPP",
    "PPPWWWSSSSWWWPPP",
    "PPPSSSSSSSSSSPPP",
    "PPPWSSSSSSSSWPPP",
    "PPPWWSSSSSSWWPPP",
    "PPPWWSSWWSSWWPPP",
    "PPPWWWWWWWWWWPPP",
    "PPPWWWPPPPWWWPPP",
    "  PPPPPPPPPPPP  ",
)
ICON_WIDTH = len(ICON_PIXELS[0])


MONOCHROME_ICON = (
    "  ▄▓▓▓▓▓▓▓▓▓▓▄",
    " ▓▓▓▓▓▓▓▓▓▓▓▓▓▓",
    "▓▓▓▓▄██████▄▓▓▓▓",
    "▓▓▓▓███★████▓▓▓▓",
    "▓▓▓▓████████▓▓▓▓",
    "▓▓▓▓██▓▓▓▓██▓▓▓▓",
    " ▀▓▓▓▓▓▓▓▓▓▓▓▓▀",
)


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


def _half_block(
    top: tuple[int, int, int] | None, bottom: tuple[int, int, int] | None
) -> str:
    if top is None and bottom is None:
        return " "
    if top is None:
        assert bottom is not None
        return _rgb("▄", bottom, True)
    if bottom is None:
        return _rgb("▀", top, True)
    return (
        f"\x1b[38;2;{top[0]};{top[1]};{top[2]}m"
        f"\x1b[48;2;{bottom[0]};{bottom[1]};{bottom[2]}m▀\x1b[0m"
    )


def _icon_pixel(symbol: str, row: int) -> tuple[int, int, int] | None:
    if symbol == " ":
        return None
    if symbol == "W":
        return WHITE
    if symbol == "S":
        return PINK_BOTTOM
    return _gradient(row, rows=len(ICON_PIXELS))


def _color_icon() -> list[str]:
    lines: list[str] = []
    for row in range(0, len(ICON_PIXELS), 2):
        top = ICON_PIXELS[row]
        bottom = ICON_PIXELS[row + 1]
        lines.append(
            "".join(
                _half_block(
                    _icon_pixel(top[column], row),
                    _icon_pixel(bottom[column], row + 1),
                )
                for column in range(len(top))
            )
        )
    return lines


def splash(*, color: bool) -> str:
    mark = _color_icon() if color else list(MONOCHROME_ICON)
    letters: list[str] = []
    for row in range(5):
        left = " ".join(FONT[character][row] for character in "GOODLINKS")
        right = " ".join(FONT[character][row] for character in "CTL")
        letters.append(
            _rgb(left, _gradient(row + 1), color) + "  " + _rgb(right, WHITE, color)
        )
    name_rows = [
        "",
        *letters,
        _rgb("GoodLinks", PINK_TOP, color) + _rgb("CTL", WHITE, color),
    ]
    lines: list[str] = []
    for icon, name in zip(mark, name_rows, strict=True):
        if name:
            visible_width = ICON_WIDTH if color else len(icon)
            lines.append(f"{icon}{' ' * (ICON_WIDTH - visible_width + 3)}{name}")
        else:
            lines.append(icon)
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

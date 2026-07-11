"""Offset pagination helpers for GoodLinks collection endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .errors import APIError, UsageError


@dataclass(frozen=True, slots=True)
class PageResult:
    data: list[Any]
    has_more: bool
    pages: int
    start_offset: int
    page_size: int

    def as_dict(self, *, include_meta: bool) -> dict[str, Any]:
        result: dict[str, Any] = {"data": self.data, "hasMore": self.has_more}
        if include_meta:
            result["meta"] = {
                "pageSize": self.page_size,
                "pagesFetched": self.pages,
                "startOffset": self.start_offset,
            }
        return result


def validate_pagination(limit: int, offset: int, max_items: int | None = None) -> None:
    if not 1 <= limit <= 1000:
        raise UsageError(
            "invalid_limit", "--limit must be between 1 and 1000.", value=limit
        )
    if offset < 0:
        raise UsageError("invalid_offset", "--offset cannot be negative.", value=offset)
    if max_items is not None and max_items < 1:
        raise UsageError(
            "invalid_max_items",
            "--max-items must be greater than zero.",
            value=max_items,
        )


def collect_pages(
    fetch: Callable[[int, int], dict[str, Any]],
    *,
    limit: int,
    offset: int,
    all_pages: bool,
    max_items: int | None = None,
) -> PageResult:
    validate_pagination(limit, offset, max_items)
    collected: list[Any] = []
    current_offset = offset
    pages = 0
    has_more = False
    while True:
        payload = fetch(limit, current_offset)
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("data"), list)
            or "hasMore" not in payload
            or not isinstance(payload["hasMore"], bool)
        ):
            raise APIError(
                "invalid_response",
                "GoodLinks returned an invalid paginated response.",
                expected=["data", "hasMore"],
            )
        page = payload["data"]
        server_has_more = payload["hasMore"]
        pages += 1
        omitted_from_page = False
        if max_items is None:
            collected.extend(page)
        else:
            remaining = max_items - len(collected)
            collected.extend(page[:remaining])
            omitted_from_page = len(page) > remaining
        has_more = server_has_more or omitted_from_page
        reached_cap = max_items is not None and len(collected) >= max_items
        if not all_pages or not server_has_more or reached_cap:
            break
        if not page:
            raise APIError(
                "pagination_stalled",
                "GoodLinks reported more results but returned an empty page.",
                offset=current_offset,
                limit=limit,
            )
        current_offset += len(page)
    return PageResult(collected, has_more, pages, offset, limit)

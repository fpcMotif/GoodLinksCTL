"""Unit tests for GoodLinks offset pagination."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import TestCase


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goodlinksctl.errors import APIError, UsageError  # noqa: E402
from goodlinksctl.pagination import PageResult, collect_pages, validate_pagination  # noqa: E402


class PaginationValidationTests(TestCase):
    def test_valid_boundary_values(self) -> None:
        for limit in (1, 1000):
            for offset in (0, 99):
                for max_items in (None, 1, 5000):
                    with self.subTest(limit=limit, offset=offset, max_items=max_items):
                        validate_pagination(limit, offset, max_items)

    def test_limit_outside_documented_bounds_is_rejected(self) -> None:
        for limit in (0, -1, 1001):
            with self.subTest(limit=limit), self.assertRaises(UsageError) as raised:
                validate_pagination(limit, 0)
            self.assertEqual(raised.exception.code, "invalid_limit")
            self.assertEqual(raised.exception.details["value"], limit)

    def test_negative_offset_is_rejected(self) -> None:
        with self.assertRaises(UsageError) as raised:
            validate_pagination(50, -1)
        self.assertEqual(raised.exception.code, "invalid_offset")
        self.assertEqual(raised.exception.details["value"], -1)

    def test_nonpositive_max_items_is_rejected(self) -> None:
        for max_items in (0, -1):
            with (
                self.subTest(max_items=max_items),
                self.assertRaises(UsageError) as raised,
            ):
                validate_pagination(50, 0, max_items)
            self.assertEqual(raised.exception.code, "invalid_max_items")


class PageResultTests(TestCase):
    def test_minimal_dictionary_uses_canonical_wire_keys(self) -> None:
        page = PageResult([{"id": "one"}], True, 1, 10, 50)
        self.assertEqual(
            page.as_dict(include_meta=False), {"data": [{"id": "one"}], "hasMore": True}
        )

    def test_metadata_dictionary_is_complete(self) -> None:
        page = PageResult([], False, 3, 25, 100)
        self.assertEqual(
            page.as_dict(include_meta=True),
            {
                "data": [],
                "hasMore": False,
                "meta": {"pageSize": 100, "pagesFetched": 3, "startOffset": 25},
            },
        )


class CollectPagesTests(TestCase):
    def test_single_page_mode_makes_one_call_and_preserves_has_more(self) -> None:
        calls: list[tuple[int, int]] = []

        def fetch(limit: int, offset: int) -> dict[str, object]:
            calls.append((limit, offset))
            return {"data": ["a", "b"], "hasMore": True}

        result = collect_pages(fetch, limit=25, offset=10, all_pages=False)
        self.assertEqual(result, PageResult(["a", "b"], True, 1, 10, 25))
        self.assertEqual(calls, [(25, 10)])

    def test_all_pages_advances_offset_by_actual_page_length(self) -> None:
        calls: list[tuple[int, int]] = []
        pages = {
            7: {"data": ["a", "b", "c"], "hasMore": True},
            10: {"data": ["d"], "hasMore": True},
            11: {"data": ["e", "f"], "hasMore": False},
        }

        def fetch(limit: int, offset: int) -> dict[str, object]:
            calls.append((limit, offset))
            return pages[offset]

        result = collect_pages(fetch, limit=100, offset=7, all_pages=True)
        self.assertEqual(result.data, ["a", "b", "c", "d", "e", "f"])
        self.assertFalse(result.has_more)
        self.assertEqual(result.pages, 3)
        self.assertEqual((result.start_offset, result.page_size), (7, 100))
        self.assertEqual(calls, [(100, 7), (100, 10), (100, 11)])

    def test_max_items_truncates_first_page_and_avoids_extra_fetch(self) -> None:
        calls: list[tuple[int, int]] = []

        def fetch(limit: int, offset: int) -> dict[str, object]:
            calls.append((limit, offset))
            return {"data": [1, 2, 3, 4], "hasMore": True}

        result = collect_pages(fetch, limit=100, offset=0, all_pages=True, max_items=2)
        self.assertEqual(result.data, [1, 2])
        self.assertTrue(result.has_more)
        self.assertEqual(result.pages, 1)
        self.assertEqual(calls, [(100, 0)])

    def test_max_items_truncates_across_pages_at_exact_cap(self) -> None:
        calls: list[tuple[int, int]] = []
        pages = {
            0: {"data": [1, 2], "hasMore": True},
            2: {"data": [3, 4, 5], "hasMore": True},
        }

        def fetch(limit: int, offset: int) -> dict[str, object]:
            calls.append((limit, offset))
            return pages[offset]

        result = collect_pages(fetch, limit=2, offset=0, all_pages=True, max_items=4)
        self.assertEqual(result.data, [1, 2, 3, 4])
        self.assertTrue(result.has_more)
        self.assertEqual(result.pages, 2)
        self.assertEqual(calls, [(2, 0), (2, 2)])

    def test_max_items_does_not_claim_more_when_terminal_page_reaches_cap(self) -> None:
        result = collect_pages(
            lambda _limit, _offset: {"data": [1, 2], "hasMore": False},
            limit=2,
            offset=0,
            all_pages=True,
            max_items=2,
        )
        self.assertEqual(result.data, [1, 2])
        self.assertFalse(result.has_more)

    def test_max_items_claims_more_when_terminal_page_is_truncated(self) -> None:
        result = collect_pages(
            lambda _limit, _offset: {"data": [1, 2, 3], "hasMore": False},
            limit=3,
            offset=7,
            all_pages=True,
            max_items=2,
        )
        self.assertEqual(result.data, [1, 2])
        self.assertTrue(result.has_more)
        self.assertEqual(result.start_offset, 7)

    def test_empty_terminal_page_is_valid(self) -> None:
        result = collect_pages(
            lambda _limit, _offset: {"data": [], "hasMore": False},
            limit=50,
            offset=194,
            all_pages=True,
        )
        self.assertEqual(result, PageResult([], False, 1, 194, 50))

    def test_empty_page_with_has_more_is_a_stall(self) -> None:
        with self.assertRaises(APIError) as raised:
            collect_pages(
                lambda _limit, _offset: {"data": [], "hasMore": True},
                limit=50,
                offset=100,
                all_pages=True,
            )
        self.assertEqual(raised.exception.code, "pagination_stalled")
        self.assertEqual(raised.exception.details, {"offset": 100, "limit": 50})

    def test_stall_check_is_not_applied_when_only_one_page_was_requested(self) -> None:
        result = collect_pages(
            lambda _limit, _offset: {"data": [], "hasMore": True},
            limit=50,
            offset=100,
            all_pages=False,
        )
        self.assertEqual(result, PageResult([], True, 1, 100, 50))

    def test_malformed_paginated_payloads_map_to_stable_api_error(self) -> None:
        malformed = [
            None,
            [],
            {},
            {"data": None},
            {"data": {"id": "one"}},
            {"data": "not-a-list"},
            {"data": []},
            {"data": [], "hasMore": None},
            {"data": [], "hasMore": 0},
            {"data": [], "hasMore": 1},
            {"data": [], "hasMore": "false"},
            {"data": [], "hasMore": []},
        ]
        for payload in malformed:
            with self.subTest(payload=payload), self.assertRaises(APIError) as raised:
                collect_pages(
                    lambda _limit, _offset, value=payload: value,  # type: ignore[return-value]
                    limit=10,
                    offset=0,
                    all_pages=True,
                )
            self.assertEqual(raised.exception.code, "invalid_response")
            self.assertEqual(raised.exception.details["expected"], ["data", "hasMore"])

    def test_fetch_errors_propagate_without_rewriting(self) -> None:
        original = APIError("server_failure", "failed", status=503)

        def fetch(_limit: int, _offset: int) -> dict[str, object]:
            raise original

        with self.assertRaises(APIError) as raised:
            collect_pages(fetch, limit=10, offset=0, all_pages=True)
        self.assertIs(raised.exception, original)

    def test_input_page_lists_are_not_mutated(self) -> None:
        first = [1, 2]
        second = [3]
        pages = iter(
            [
                {"data": first, "hasMore": True},
                {"data": second, "hasMore": False},
            ]
        )
        result = collect_pages(
            lambda _limit, _offset: next(pages),
            limit=2,
            offset=0,
            all_pages=True,
        )
        self.assertEqual(result.data, [1, 2, 3])
        self.assertEqual(first, [1, 2])
        self.assertEqual(second, [3])


if __name__ == "__main__":
    import unittest

    unittest.main()

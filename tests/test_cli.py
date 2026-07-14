"""End-to-end command tests for GoodLinksCTL's public CLI contract.

The tests invoke ``cli.run`` exactly as the console script does, but inject an
in-memory API.  Nothing in this module contacts or mutates a real GoodLinks
library.
"""

from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Iterable
from unittest import TestCase, mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from goodlinksctl import __version__  # noqa: E402
from goodlinksctl import cli  # noqa: E402
from goodlinksctl.api import DEFAULT_API_URL, GoodLinksAPI, Response  # noqa: E402
from goodlinksctl.auth import Credential  # noqa: E402
from goodlinksctl.errors import (  # noqa: E402
    APIError,
    AuthError,
    ConnectionError as APIConnectionError,
    NotFoundError,
)
from goodlinksctl.jsonutil import canonical_json  # noqa: E402
from goodlinksctl.output import splash  # noqa: E402


def link(number: int, **overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "addedAt": f"2026-07-{number + 1:02d}T10:00:00Z",
        "highlighted": number % 2 == 0,
        "id": f"link-{number}",
        "modifiedAt": f"2026-07-{number + 1:02d}T11:00:00Z",
        "readAt": None if number % 2 == 0 else f"2026-07-{number + 1:02d}T12:00:00Z",
        "starred": number % 2 == 0,
        "tags": ["apple", f"tag-{number}"],
        "title": f"Link {number}",
        "url": f"https://example.com/articles/{number}",
        "wordCount": 100 + number,
    }
    value.update(overrides)
    return value


def highlight(number: int, **overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "content": f"Highlight {number}",
        "createdAt": f"2026-07-{number + 1:02d}T10:00:00Z",
        "id": f"highlight-{number}",
        "linkID": f"link-{number % 3}",
        "markdownContent": f"**Highlight {number}**",
        "note": None,
    }
    value.update(overrides)
    return value


def query_value(query: Iterable[tuple[str, Any]], name: str, default: Any) -> Any:
    return next((value for key, value in query if key == name), default)


class FakeAPI:
    """Stateful API double with call recording and per-resource failures."""

    def __init__(self) -> None:
        self.base_url = DEFAULT_API_URL
        self.timeout = 15.0
        self.token = ""
        self.calls: list[tuple[Any, ...]] = []
        self.link_items = [link(index) for index in range(7)]
        self.highlight_items = [highlight(index) for index in range(5)]
        self.list_items = [
            {"id": "unread", "name": "Unread"},
            {"id": "starred", "name": "Starred"},
        ]
        self.tag_items = ["ai", "apple", "research"]
        self.get_failures: dict[str, Exception] = {}
        self.url_failures: dict[str, Exception] = {}
        self.add_failures: dict[str, Exception] = {}
        self.update_failures: dict[str, Exception] = {}
        self.highlight_update_failures: dict[str, Exception] = {}
        self.links_failure: Exception | None = None
        self.delete_failure: Exception | None = None
        self.deleted: list[list[str]] = []
        self.content = {
            "html": ("text/html", "<article>Hello</article>"),
            "plaintext": ("text/plain", "Hello plain text"),
            "markdown": ("text/markdown", "# Hello\n\nMarkdown"),
        }
        self.export_text = "# Saved highlights\n\n- One\n"

    def configure(self, token: str, *, base_url: str, timeout: float) -> "FakeAPI":
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.calls.append(("factory", token, base_url, timeout))
        return self

    def links(self, query: Iterable[tuple[str, Any]]) -> dict[str, Any]:
        values = list(query)
        self.calls.append(("links", values))
        if self.links_failure:
            raise self.links_failure
        limit = int(query_value(values, "limit", 20))
        offset = int(query_value(values, "offset", 0))
        data = self.link_items[offset : offset + limit]
        return {"data": data, "hasMore": offset + len(data) < len(self.link_items)}

    def get_link(self, link_id: str) -> dict[str, Any]:
        self.calls.append(("get_link", link_id))
        failure = self.get_failures.get(link_id)
        if failure:
            raise failure
        return next(
            (item for item in self.link_items if item["id"] == link_id),
            link(90, id=link_id),
        )

    def get_link_by_url(self, url: str) -> dict[str, Any]:
        self.calls.append(("get_link_by_url", url))
        failure = self.url_failures.get(url)
        if failure:
            raise failure
        return next(
            (item for item in self.link_items if item["url"] == url), link(91, url=url)
        )

    def current_link(self) -> dict[str, Any]:
        self.calls.append(("current_link",))
        return self.link_items[0]

    def add_link(self, body: dict[str, Any]) -> dict[str, Any]:
        body = dict(body)
        self.calls.append(("add_link", body))
        failure = self.add_failures.get(body["url"])
        if failure:
            raise failure
        return link(80, id=f"added-{len(self.calls)}", **body)

    def update_link(self, link_id: str, body: dict[str, Any]) -> dict[str, Any]:
        body = dict(body)
        self.calls.append(("update_link", link_id, body))
        failure = self.update_failures.get(link_id)
        if failure:
            raise failure
        return link(81, id=link_id, **body)

    def delete_links(self, link_ids: list[str]) -> None:
        values = list(link_ids)
        self.calls.append(("delete_links", values))
        if self.delete_failure:
            raise self.delete_failure
        self.deleted.append(values)

    def article_content(
        self, link_id: str, *, format_name: str, auto_download: bool
    ) -> Response:
        self.calls.append(("article_content", link_id, format_name, auto_download))
        content_type, text = self.content[format_name]
        return Response(200, content_type, text.encode("utf-8"))

    def lists(self) -> list[dict[str, Any]]:
        self.calls.append(("lists",))
        return self.list_items

    def list_links(
        self, list_name: str, query: Iterable[tuple[str, Any]]
    ) -> dict[str, Any]:
        values = list(query)
        self.calls.append(("list_links", list_name, values))
        limit = int(query_value(values, "limit", 20))
        offset = int(query_value(values, "offset", 0))
        data = self.link_items[offset : offset + limit]
        return {"data": data, "hasMore": offset + len(data) < len(self.link_items)}

    def tags(self) -> list[str]:
        self.calls.append(("tags",))
        return self.tag_items

    def highlights(self, query: Iterable[tuple[str, Any]]) -> dict[str, Any]:
        values = list(query)
        self.calls.append(("highlights", values))
        limit = int(query_value(values, "limit", 20))
        offset = int(query_value(values, "offset", 0))
        data = self.highlight_items[offset : offset + limit]
        return {"data": data, "hasMore": offset + len(data) < len(self.highlight_items)}

    def update_highlight(
        self, highlight_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        body = dict(body)
        self.calls.append(("update_highlight", highlight_id, body))
        failure = self.highlight_update_failures.get(highlight_id)
        if failure:
            raise failure
        return highlight(70, id=highlight_id, **body)

    def export_highlights(self, link_id: str) -> Response:
        self.calls.append(("export_highlights", link_id))
        return Response(200, "text/markdown", self.export_text.encode("utf-8"))


class FakeFactory:
    def __init__(self, api: FakeAPI) -> None:
        self.api = api

    def __call__(self, token: str, *, base_url: str, timeout: float) -> FakeAPI:
        return self.api.configure(token, base_url=base_url, timeout=timeout)


class TTYBuffer(io.StringIO):
    def isatty(self) -> bool:
        return True


class CLITestCase(TestCase):
    def setUp(self) -> None:
        self.api = FakeAPI()
        self.factory = FakeFactory(self.api)
        self.environment = mock.patch.dict(
            os.environ,
            {
                "GOODLINKS_API_URL": DEFAULT_API_URL,
                "GOODLINKS_TIMEOUT": "15",
                "GOODLINKS_TOKEN": "unit-test-token",
            },
            clear=True,
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def invoke(
        self,
        *arguments: str,
        stdin_text: str = "",
        tty: bool = False,
    ) -> tuple[int, str, str]:
        stdout = TTYBuffer() if tty else io.StringIO()
        stderr = io.StringIO()
        status = cli.run(
            list(arguments),
            stdin=io.StringIO(stdin_text),
            stdout=stdout,
            stderr=stderr,
            api_factory=self.factory,
        )
        return status, stdout.getvalue(), stderr.getvalue()

    def invoke_json(
        self, *arguments: str, stdin_text: str = ""
    ) -> tuple[int, Any, str, str]:
        status, stdout, stderr = self.invoke(
            *arguments, "--json", stdin_text=stdin_text
        )
        payload_text = stdout if stdout else stderr
        return status, json.loads(payload_text), stdout, stderr


class HelpAndGlobalOptionTests(CLITestCase):
    HELP_PATHS = [
        (),
        ("links",),
        ("links", "list"),
        ("links", "search"),
        ("links", "get"),
        ("links", "current"),
        ("links", "add"),
        ("links", "upsert"),
        ("links", "update"),
        ("links", "delete"),
        ("links", "content"),
        ("lists",),
        ("lists", "list"),
        ("lists", "query"),
        ("tags",),
        ("tags", "list"),
        ("highlights",),
        ("highlights", "list"),
        ("highlights", "search"),
        ("highlights", "update"),
        ("highlights", "export"),
        ("auth",),
        ("auth", "status"),
        ("auth", "set"),
        ("auth", "delete"),
        ("setup",),
        ("doctor",),
        ("completions",),
        ("schema",),
        ("help",),
        ("version",),
    ]

    def test_every_public_help_path_renders(self) -> None:
        for path in self.HELP_PATHS:
            with self.subTest(path=path):
                status, stdout, stderr = self.invoke("help", *path)
                self.assertEqual(status, 0)
                self.assertIn("usage:", stdout)
                self.assertEqual(stderr, "")

    def test_top_level_help_names_every_command(self) -> None:
        status, stdout, _ = self.invoke("help")
        self.assertEqual(status, 0)
        for command in cli.TOP_LEVEL:
            self.assertIn(command, stdout)
        self.assertIn("GOODLINKS_TOKEN", stdout)
        self.assertIn("--token-stdin", stdout)

    def test_nested_help_is_complete_for_documented_options(self) -> None:
        expected = {
            ("links", "list"): [
                "--search",
                "--tag",
                "--starred",
                "--read",
                "--tagged",
                "--highlighted",
                "--word-count-min",
                "--word-count-max",
                "--added-after",
                "--added-before",
                "--read-after",
                "--read-before",
                "--sort",
                "--all-pages",
                "--max-items",
            ],
            ("links", "add"): [
                "--stdin",
                "--stdin-jsonl",
                "--title",
                "--summary",
                "--tag",
                "--read",
                "--unread",
                "--starred",
                "--unstarred",
                "--added-at",
            ],
            ("links", "update"): [
                "--stdin",
                "--stdin-jsonl",
                "--add-tag",
                "--remove-tag",
                "--clear-tags",
            ],
            ("links", "delete"): ["--stdin", "--yes", "--dry-run", "--allow-partial"],
            ("links", "content"): [
                "--format",
                "--auto-download",
                "--no-auto-download",
                "--save",
                "--force",
            ],
            ("lists", "query"): [
                "--search",
                "--tag",
                "--include-read",
                "--no-include-read",
                "--all-pages",
            ],
            ("highlights", "list"): [
                "--query",
                "--link-id",
                "--content",
                "--note",
                "--created-after",
                "--created-before",
                "--sort",
            ],
            ("highlights", "update"): [
                "--stdin",
                "--stdin-jsonl",
                "--note",
                "--clear-note",
            ],
            ("highlights", "export"): ["--save", "--force"],
        }
        for path, options in expected.items():
            with self.subTest(path=path):
                _, stdout, _ = self.invoke("help", *path)
                for option in options:
                    self.assertIn(option, stdout)

    def test_global_options_work_before_between_and_after_commands(self) -> None:
        status, payload, _, stderr = self.invoke_json(
            "links",
            "--api-url",
            "https://goodlinks.test/custom/api",
            "list",
            "--timeout=2.5",
            "--limit",
            "1",
        )
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(len(payload["data"]), 1)
        self.assertIn(
            ("factory", "unit-test-token", "https://goodlinks.test/custom/api", 2.5),
            self.api.calls,
        )

        status, stdout, _ = self.invoke(
            "links", "list", "--limit", "1", "--output-format=table"
        )
        self.assertEqual(status, 0)
        self.assertIn("TITLE", stdout)

    def test_token_stdin_overrides_environment_without_leaking(self) -> None:
        status, stdout, stderr = self.invoke(
            "links", "current", "--token-stdin", "--json", stdin_text="stdin-secret\n"
        )
        self.assertEqual(status, 0)
        self.assertNotIn("stdin-secret", stdout + stderr)
        self.assertEqual(self.api.token, "stdin-secret")

    def test_typo_suggestions_are_human_and_machine_readable(self) -> None:
        status, stdout, stderr = self.invoke("linkz")
        self.assertEqual(status, 2)
        self.assertEqual(stdout, "")
        self.assertIn("Did you mean `links`?", stderr)

        status, payload, stdout, stderr = self.invoke_json("links", "delet")
        self.assertEqual(status, 2)
        self.assertEqual(stdout, "")
        self.assertEqual(payload["error"]["code"], "unknown_subcommand")
        self.assertEqual(payload["error"]["details"]["suggestion"], "delete")
        self.assertTrue(stderr.endswith("\n"))

        status, payload, _, _ = self.invoke_json("help", "highlites")
        self.assertEqual(status, 2)
        self.assertEqual(payload["error"]["code"], "unknown_help_path")
        self.assertEqual(payload["error"]["details"]["suggestion"], "highlights")

    def test_version_command_and_version_option(self) -> None:
        status, stdout, stderr = self.invoke("version")
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(stdout, f"GoodLinksCTL {__version__}\n")
        for arguments in (
            ("--version",),
            ("links", "--version", "list"),
            ("links", "list", "--version"),
        ):
            with self.subTest(arguments=arguments):
                status, stdout, stderr = self.invoke(*arguments)
                self.assertEqual((status, stderr), (0, ""))
                self.assertEqual(stdout, f"GoodLinksCTL {__version__}\n")
        parser = cli.build_parser()
        with (
            self.assertRaises(SystemExit) as caught,
            mock.patch("sys.stdout", new=io.StringIO()),
        ):
            parser.parse_args(["--version"])
        self.assertEqual(caught.exception.code, 0)


class LinkReadCommandTests(CLITestCase):
    def test_link_list_forwards_every_filter_and_repeated_tags(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "search",
            "--search",
            "café",
            "--tag",
            "apple news",
            "--tag",
            "AI/ML",
            "--starred",
            "true",
            "--read",
            "false",
            "--tagged",
            "yes",
            "--highlighted",
            "0",
            "--word-count-min",
            "10",
            "--word-count-max",
            "900",
            "--added-after",
            "2026-01-01T00:00:00Z",
            "--added-before",
            "2026-12-31T23:59:59+01:00",
            "--read-after",
            "2026-02-01T00:00:00Z",
            "--read-before",
            "2026-11-01T00:00:00Z",
            "--sort",
            "titleA",
            "--limit",
            "3",
            "--offset",
            "1",
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            [item["id"] for item in payload["data"]], ["link-1", "link-2", "link-3"]
        )
        query = next(call[1] for call in self.api.calls if call[0] == "links")
        self.assertEqual(
            query,
            [
                ("tag", "apple news"),
                ("tag", "AI/ML"),
                ("search", "café"),
                ("starred", True),
                ("read", False),
                ("tagged", True),
                ("highlighted", False),
                ("wordCountMin", 10),
                ("wordCountMax", 900),
                ("addedAfter", "2026-01-01T00:00:00Z"),
                ("addedBefore", "2026-12-31T23:59:59+01:00"),
                ("readAfter", "2026-02-01T00:00:00Z"),
                ("readBefore", "2026-11-01T00:00:00Z"),
                ("sort", "titleA"),
                ("limit", 3),
                ("offset", 1),
            ],
        )

    def test_all_pages_uses_returned_page_lengths_and_honors_max_items(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "list",
            "--all-pages",
            "--limit",
            "2",
            "--offset",
            "1",
            "--max-items",
            "5",
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            [item["id"] for item in payload["data"]],
            [f"link-{index}" for index in range(1, 6)],
        )
        self.assertEqual(
            payload["meta"], {"pageSize": 2, "pagesFetched": 3, "startOffset": 1}
        )
        offsets = [
            query_value(call[1], "offset", None)
            for call in self.api.calls
            if call[0] == "links"
        ]
        self.assertEqual(offsets, [1, 3, 5])

    def test_all_pages_applies_a_safe_default_item_cap(self) -> None:
        with mock.patch.object(cli, "DEFAULT_ALL_PAGES_MAX_ITEMS", 3):
            status, payload, _, _ = self.invoke_json(
                "links", "list", "--all-pages", "--limit", "2"
            )
        self.assertEqual(status, 0)
        self.assertEqual(len(payload["data"]), 3)
        self.assertTrue(payload["hasMore"])
        self.assertEqual(payload["meta"]["pagesFetched"], 2)

    def test_get_by_id_url_batch_and_current(self) -> None:
        status, payload, _, _ = self.invoke_json("links", "get", "link-1")
        self.assertEqual(status, 0)
        self.assertEqual(payload["id"], "link-1")

        target_url = "https://example.com/articles/2?x=one%20two&emoji=✓"
        status, payload, _, _ = self.invoke_json("links", "get", "--url", target_url)
        self.assertEqual(status, 0)
        self.assertEqual(payload["url"], target_url)

        status, payload, _, _ = self.invoke_json(
            "links",
            "get",
            "link-0",
            "--url",
            target_url,
            "--stdin",
            stdin_text="link-2\n",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"], {"failed": 0, "succeeded": 3, "total": 3})
        self.assertEqual(
            [item["target"] for item in payload["results"]],
            [
                {"type": "id", "value": "link-0"},
                {"type": "id", "value": "link-2"},
                {"type": "url", "value": target_url},
            ],
        )

        status, payload, _, _ = self.invoke_json("links", "current")
        self.assertEqual(status, 0)
        self.assertEqual(payload["id"], "link-0")

    def test_get_batch_reports_partial_failures_with_stable_exit(self) -> None:
        self.api.get_failures["missing"] = NotFoundError(
            "Missing fixture.", id="missing"
        )
        status, payload, stdout, stderr = self.invoke_json(
            "links", "get", "link-0", "missing"
        )
        self.assertEqual(status, 7)
        self.assertNotEqual(stdout, "")
        self.assertEqual(stderr, "")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["summary"], {"failed": 1, "succeeded": 1, "total": 2})
        self.assertEqual(payload["results"][1]["error"]["exitCode"], 5)

    def test_plain_table_and_json_outputs_are_distinct_and_sanitized(self) -> None:
        self.api.link_items = [link(0, title="unsafe\nheading\x07")]
        status, stdout, _ = self.invoke("links", "list")
        self.assertEqual(status, 0)
        self.assertIn("unsafe heading�", stdout)
        self.assertNotIn("TITLE", stdout)

        status, stdout, _ = self.invoke(
            "links", "list", "--output-format", "table", tty=True
        )
        self.assertEqual(status, 0)
        self.assertIn("TITLE", stdout)
        self.assertIn("unsafe heading�", stdout)

        status, stdout, _ = self.invoke("links", "list", "--json")
        expected = canonical_json({"data": self.api.link_items, "hasMore": False})
        self.assertEqual(status, 0)
        self.assertEqual(stdout, expected)


class LinkMutationAndContentTests(CLITestCase):
    def test_add_and_upsert_forward_all_fields(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "add",
            "https://example.com/über?q=hello world",
            "--title",
            "Résumé",
            "--summary",
            "A summary",
            "--tag",
            "one",
            "--tag",
            "two",
            "--unread",
            "--starred",
            "--added-at",
            "2026-07-11T12:30:00+02:00",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["title"], "Résumé")
        call = next(item for item in self.api.calls if item[0] == "add_link")
        self.assertEqual(
            call[1],
            {
                "addedAt": "2026-07-11T12:30:00+02:00",
                "read": False,
                "starred": True,
                "summary": "A summary",
                "tags": ["one", "two"],
                "title": "Résumé",
                "url": "https://example.com/über?q=hello world",
            },
        )

        status, _, _ = self.invoke("links", "upsert", "https://example.com/upsert")
        self.assertEqual(status, 0)
        self.assertTrue(
            any(
                call[0] == "add_link" and call[1]["url"].endswith("upsert")
                for call in self.api.calls
            )
        )

    def test_add_stdin_and_jsonl_batches(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "add",
            "--stdin",
            "--tag",
            "batch",
            stdin_text="https://one.example/path\n\nhttps://two.example/path\r\n",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"], {"failed": 0, "succeeded": 2, "total": 2})
        self.assertEqual(
            [item["input"]["tags"] for item in payload["results"]],
            [["batch"], ["batch"]],
        )

        jsonl = (
            '{"url":"https://three.example","title":"Three","tags":["x","y"],"read":true}\n'
            '{"url":"https://four.example","starred":false,"addedAt":"2026-07-01T00:00:00Z"}\n'
        )
        status, payload, _, _ = self.invoke_json(
            "links", "add", "--stdin-jsonl", stdin_text=jsonl
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"]["total"], 2)
        self.assertEqual(payload["results"][0]["input"]["tags"], ["x", "y"])

    def test_add_batch_partial_failure_is_data_on_stdout(self) -> None:
        self.api.add_failures["https://bad.example"] = APIError(
            "http_error", "Server rejected fixture.", status=422
        )
        status, payload, stdout, stderr = self.invoke_json(
            "links",
            "add",
            "--stdin",
            stdin_text="https://ok.example\nhttps://bad.example\n",
        )
        self.assertEqual(status, 7)
        self.assertTrue(stdout)
        self.assertEqual(stderr, "")
        self.assertEqual(payload["results"][1]["error"]["code"], "http_error")
        self.assertEqual(payload["summary"]["failed"], 1)

    def test_update_single_stdin_and_jsonl(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "update",
            "link-1",
            "--title",
            "Changed",
            "--summary",
            "New summary",
            "--read",
            "--unstarred",
            "--add-tag",
            "new",
            "--remove-tag",
            "old",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["id"], "link-1")
        self.assertIn(
            (
                "update_link",
                "link-1",
                {
                    "addedTags": ["new"],
                    "read": True,
                    "removedTags": ["old"],
                    "starred": False,
                    "summary": "New summary",
                    "title": "Changed",
                },
            ),
            self.api.calls,
        )

        status, payload, _, _ = self.invoke_json(
            "links", "update", "--stdin", "--clear-tags", stdin_text="link-2\nlink-3\n"
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"]["total"], 2)
        self.assertEqual(payload["results"][0]["input"], ["link-2", {"tags": []}])

        jsonl = (
            '{"id":"link-4","title":"JSONL","tags":["replacement"]}\n'
            '{"id":"link-5","addedTags":["a"],"removedTags":["b"],"read":false}\n'
        )
        status, payload, _, _ = self.invoke_json(
            "links", "update", "--stdin-jsonl", stdin_text=jsonl
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"]["succeeded"], 2)

    def test_update_batch_partial_failure(self) -> None:
        self.api.update_failures["link-bad"] = AuthError(
            "authentication_failed", "Expired fixture token."
        )
        status, payload, _, _ = self.invoke_json(
            "links", "update", "link-1", "link-bad", "--starred"
        )
        self.assertEqual(status, 7)
        self.assertEqual(payload["summary"], {"failed": 1, "succeeded": 1, "total": 2})
        self.assertEqual(payload["results"][1]["error"]["exitCode"], 3)

    def test_every_article_content_format_and_auto_download_mode(self) -> None:
        for format_name in cli.CONTENT_FORMATS:
            with self.subTest(format=format_name):
                status, stdout, stderr = self.invoke(
                    "links",
                    "content",
                    "link-1",
                    "--format",
                    format_name,
                    "--no-auto-download",
                )
                self.assertEqual((status, stderr), (0, ""))
                self.assertEqual(stdout, self.api.content[format_name][1])
                self.assertIn(
                    ("article_content", "link-1", format_name, False), self.api.calls
                )

        status, payload, _, _ = self.invoke_json(
            "links", "content", "link-2", "--format", "markdown", "--auto-download"
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            payload,
            {
                "content": "# Hello\n\nMarkdown",
                "contentType": "text/markdown",
                "format": "markdown",
                "id": "link-2",
            },
        )
        self.assertIn(("article_content", "link-2", "markdown", True), self.api.calls)


class ListTagAndHighlightTests(CLITestCase):
    def test_lists_and_tags_render_in_all_output_modes(self) -> None:
        status, payload, _, _ = self.invoke_json("lists", "list")
        self.assertEqual(status, 0)
        self.assertEqual(payload, self.api.list_items)

        status, stdout, _ = self.invoke("lists", "list")
        self.assertEqual(status, 0)
        self.assertIn("unread\tUnread", stdout)

        status, payload, _, _ = self.invoke_json("tags", "list")
        self.assertEqual(status, 0)
        self.assertEqual(payload, self.api.tag_items)

        status, stdout, _ = self.invoke("tags", "list", "--output-format", "table")
        self.assertEqual(status, 0)
        self.assertIn("TAG", stdout)
        self.assertIn("research", stdout)

    def test_every_official_main_list_and_query_options(self) -> None:
        for list_name in cli.LIST_NAMES:
            with self.subTest(list=list_name):
                self.api.calls.clear()
                status, payload, _, _ = self.invoke_json(
                    "lists",
                    "query",
                    list_name,
                    "--search",
                    "query",
                    "--tag",
                    "one",
                    "--tag",
                    "two",
                    "--include-read",
                    "--limit",
                    "2",
                    "--all-pages",
                    "--max-items",
                    "3",
                )
                self.assertEqual(status, 0)
                self.assertEqual(len(payload["data"]), 3)
                calls = [call for call in self.api.calls if call[0] == "list_links"]
                self.assertEqual([call[1] for call in calls], [list_name, list_name])
                self.assertEqual(
                    calls[0][2],
                    [
                        ("search", "query"),
                        ("tag", "one"),
                        ("tag", "two"),
                        ("includeRead", True),
                        ("limit", 2),
                        ("offset", 0),
                    ],
                )

    def test_highlight_search_forwards_all_filters_sorts_and_pages(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "highlights",
            "search",
            "-q",
            "idea",
            "--link-id",
            "link/with space",
            "--content",
            "selected",
            "--note",
            "annotation",
            "--created-after",
            "2026-01-01T00:00:00Z",
            "--created-before",
            "2026-12-31T00:00:00Z",
            "--sort",
            "oldest",
            "--all-pages",
            "--limit",
            "2",
        )
        self.assertEqual(status, 0)
        self.assertEqual(len(payload["data"]), 5)
        calls = [call for call in self.api.calls if call[0] == "highlights"]
        self.assertEqual(
            [query_value(call[1], "offset", None) for call in calls], [0, 2, 4]
        )
        self.assertEqual(
            calls[0][1][:-2],
            [
                ("q", "idea"),
                ("linkID", "link/with space"),
                ("content", "selected"),
                ("note", "annotation"),
                ("createdAfter", "2026-01-01T00:00:00Z"),
                ("createdBefore", "2026-12-31T00:00:00Z"),
                ("sort", "oldest"),
            ],
        )

    def test_every_highlight_sort_is_accepted(self) -> None:
        for sort_name in cli.HIGHLIGHT_SORTS:
            with self.subTest(sort=sort_name):
                status, _, _ = self.invoke(
                    "highlights", "list", "--sort", sort_name, "--limit", "1"
                )
                self.assertEqual(status, 0)

    def test_highlight_update_single_stdin_jsonl_and_partial(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "highlights", "update", "highlight-1", "--note", "A note"
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["note"], "A note")

        status, payload, _, _ = self.invoke_json(
            "highlights",
            "update",
            "--stdin",
            "--clear-note",
            stdin_text="highlight-2\nhighlight-3\n",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"]["succeeded"], 2)
        self.assertTrue(
            all(item["input"][1] == {"note": ""} for item in payload["results"])
        )

        self.api.highlight_update_failures["highlight-bad"] = NotFoundError(
            "Missing highlight."
        )
        jsonl = (
            '{"id":"highlight-4","note":"jsonl"}\n{"id":"highlight-bad","note":"bad"}\n'
        )
        status, payload, _, _ = self.invoke_json(
            "highlights", "update", "--stdin-jsonl", stdin_text=jsonl
        )
        self.assertEqual(status, 7)
        self.assertEqual(payload["summary"], {"failed": 1, "succeeded": 1, "total": 2})

    def test_highlight_export_raw_and_json(self) -> None:
        status, stdout, stderr = self.invoke("highlights", "export", "link-1")
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(stdout, self.api.export_text)

        status, payload, _, _ = self.invoke_json("highlights", "export", "link-1")
        self.assertEqual(status, 0)
        self.assertEqual(
            payload,
            {
                "content": self.api.export_text,
                "contentType": "text/markdown",
                "format": "markdown",
                "linkID": "link-1",
            },
        )


class UtilityAndSystemCommandTests(CLITestCase):
    def test_no_argument_splash_and_json_default_view(self) -> None:
        status, stdout, stderr = self.invoke(tty=True)
        self.assertEqual((status, stderr), (0, ""))
        self.assertTrue(
            stdout.startswith(
                splash(color=True)
                + f"\n\nGoodLinksCTL {__version__} · Recent links\n\n"
            )
        )
        self.assertIn("\x1b[38;2;", stdout)
        query = next(call[1] for call in self.api.calls if call[0] == "links")
        self.assertEqual(query, [("sort", "newestSaved"), ("limit", 5), ("offset", 0)])

        self.api.calls.clear()
        status, stdout, stderr = self.invoke("--no-color", tty=True)
        self.assertEqual((status, stderr), (0, ""))
        self.assertTrue(
            stdout.startswith(
                splash(color=False)
                + f"\n\nGoodLinksCTL {__version__} · Recent links\n\n"
            )
        )
        self.assertNotIn("\x1b[", stdout)

        status, payload, stdout, stderr = self.invoke_json()
        self.assertEqual((status, stderr), (0, ""))
        self.assertNotIn("GoodLinksCTL", stdout)
        self.assertEqual(len(payload["data"]), 5)

    def test_completions_cover_all_commands_for_every_shell(self) -> None:
        signatures = {
            "bash": "complete -F",
            "fish": "complete -c",
            "zsh": "#compdef goodlinksctl",
        }
        for shell, signature in signatures.items():
            with self.subTest(shell=shell):
                status, stdout, stderr = self.invoke("completions", shell)
                self.assertEqual((status, stderr), (0, ""))
                self.assertIn(signature, stdout)
                for command in cli.TOP_LEVEL:
                    self.assertIn(command, stdout)
                for children in cli.SUBCOMMANDS.values():
                    for child in children:
                        self.assertIn(child, stdout)

    def test_schema_individual_and_all_are_canonical_json(self) -> None:
        for name, expected in cli.SCHEMAS.items():
            with self.subTest(schema=name):
                status, stdout, stderr = self.invoke("schema", name, "--json")
                self.assertEqual((status, stderr), (0, ""))
                self.assertEqual(stdout, canonical_json(expected))
                self.assertEqual(
                    json.loads(stdout)["$schema"],
                    "https://json-schema.org/draft/2020-12/schema",
                )

        status, stdout, _ = self.invoke("schema", "all", "--json")
        self.assertEqual(status, 0)
        self.assertEqual(stdout, canonical_json(cli.SCHEMAS))

    def test_auth_status_redacts_credentials_and_verify_errors(self) -> None:
        with mock.patch.object(cli, "keychain_get", return_value="keychain-secret"):
            status, payload, stdout, stderr = self.invoke_json(
                "auth", "status", "--verify"
            )
        self.assertEqual(status, 0)
        self.assertTrue(payload["verified"])
        self.assertEqual(payload["activeSource"], "environment")
        self.assertEqual(payload["token"], "redacted")
        self.assertNotIn("unit-test-token", stdout + stderr)
        self.assertNotIn("keychain-secret", stdout + stderr)

        self.api.links_failure = AuthError("authentication_failed", "Rejected.")
        with mock.patch.object(cli, "keychain_get", return_value=None):
            status, payload, _, _ = self.invoke_json("auth", "status", "--verify")
        self.assertEqual(status, 3)
        self.assertFalse(payload["verified"])
        self.assertEqual(payload["verificationError"]["code"], "authentication_failed")

        self.api.links_failure = None
        with mock.patch.object(cli, "keychain_get", return_value="keychain-secret"):
            status, payload, stdout, stderr = self.invoke_json(
                "auth",
                "status",
                "--verify",
                "--token-stdin",
                stdin_text="stdin-status-secret\n",
            )
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(payload["activeSource"], "stdin")
        self.assertTrue(payload["verified"])
        self.assertEqual(self.api.token, "stdin-status-secret")
        self.assertNotIn("stdin-status-secret", stdout + stderr)

    def test_setup_validates_then_stores_without_printing_token(self) -> None:
        with mock.patch.object(cli, "keychain_set") as keychain_set:
            status, payload, stdout, stderr = self.invoke_json(
                "setup", "--stdin", stdin_text="setup-secret\n"
            )
        self.assertEqual((status, stderr), (0, ""))
        keychain_set.assert_called_once_with("setup-secret")
        self.assertEqual(payload["credential"], "keychain")
        self.assertNotIn("setup-secret", stdout + stderr)
        self.assertIn(("links", [("limit", 1), ("offset", 0)]), self.api.calls)

    def test_doctor_is_deterministic_and_never_exposes_token(self) -> None:
        def path_exists(path: Path) -> bool:
            return str(path) == "/usr/bin/security"

        with (
            mock.patch.object(Path, "exists", autospec=True, side_effect=path_exists),
            mock.patch.object(
                cli.socket, "create_connection", return_value=nullcontext()
            ),
            mock.patch.object(
                cli,
                "resolve_credential",
                return_value=Credential("doctor-secret", "keychain"),
            ),
            mock.patch.object(
                cli.shutil, "which", return_value="/tmp/bin/goodlinksctl"
            ),
            mock.patch.object(
                cli.subprocess,
                "run",
                return_value=mock.Mock(
                    returncode=0,
                    stdout=f"GoodLinksCTL {__version__}\n",
                    stderr="",
                ),
            ),
        ):
            status, payload, stdout, stderr = self.invoke_json("doctor")
        self.assertEqual(status, 4)
        self.assertEqual(stderr, "")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["failures"], 1)
        self.assertEqual(
            [item["name"] for item in payload["checks"]],
            [
                "GoodLinks app",
                "Python runtime",
                "Keychain",
                "API server",
                "Credential",
                "Authentication",
                "Installed CLI",
                "Completions",
            ],
        )
        self.assertNotIn("doctor-secret", stdout + stderr)

    def test_doctor_uses_stdin_token_and_rejects_malformed_api_urls(self) -> None:
        def path_exists(path: Path) -> bool:
            return str(path) == "/usr/bin/security"

        with (
            mock.patch.object(Path, "exists", autospec=True, side_effect=path_exists),
            mock.patch.object(
                cli.socket, "create_connection", return_value=nullcontext()
            ),
            mock.patch.object(
                cli.shutil, "which", return_value="/tmp/bin/goodlinksctl"
            ),
            mock.patch.object(
                cli.subprocess,
                "run",
                return_value=mock.Mock(
                    returncode=0,
                    stdout=f"GoodLinksCTL {__version__}\n",
                    stderr="",
                ),
            ),
        ):
            status, payload, stdout, stderr = self.invoke_json(
                "doctor", "--token-stdin", stdin_text="doctor-stdin-secret\n"
            )
        self.assertEqual(stderr, "")
        self.assertEqual(status, 4)
        credential = next(
            item for item in payload["checks"] if item["name"] == "Credential"
        )
        self.assertIn("stdin", credential["detail"])
        self.assertEqual(self.api.token, "doctor-stdin-secret")
        self.assertNotIn("doctor-stdin-secret", stdout + stderr)

        for value in ("http://localhost:99999", "http://[::1"):
            with self.subTest(api_url=value):
                status, payload, stdout, stderr = self.invoke_json(
                    "doctor", "--api-url", value
                )
                self.assertEqual(status, 2)
                self.assertEqual(stdout, "")
                self.assertTrue(stderr)
                self.assertEqual(payload["error"]["code"], "invalid_api_url")

    def test_doctor_executes_installed_binary_and_rejects_stale_version(self) -> None:
        def path_exists(path: Path) -> bool:
            return str(path) == "/usr/bin/security"

        with (
            mock.patch.object(Path, "exists", autospec=True, side_effect=path_exists),
            mock.patch.object(
                cli.socket, "create_connection", return_value=nullcontext()
            ),
            mock.patch.object(
                cli.shutil, "which", return_value="/tmp/bin/goodlinksctl"
            ),
            mock.patch.object(
                cli.subprocess,
                "run",
                return_value=mock.Mock(
                    returncode=0, stdout="GoodLinksCTL 0.9.0\n", stderr=""
                ),
            ) as installed_run,
            mock.patch.dict(os.environ, {"GOODLINKSCTL_LIB_DIR": "/tmp/wrong-library"}),
        ):
            status, payload, _, _ = self.invoke_json("doctor")
        self.assertEqual(status, 4)
        installed_check = next(
            item for item in payload["checks"] if item["name"] == "Installed CLI"
        )
        self.assertEqual(installed_check["status"], "failure")
        call = installed_run.call_args
        self.assertEqual(call.args[0], ["/tmp/bin/goodlinksctl", "version"])
        self.assertNotIn("GOODLINKSCTL_LIB_DIR", call.kwargs["env"])
        self.assertEqual(call.kwargs["timeout"], 3)

    def test_doctor_enforces_the_minimum_goodlinks_version(self) -> None:
        def path_exists(path: Path) -> bool:
            return str(path) in {
                "/Applications/GoodLinks.app/Contents/Info.plist",
                "/usr/bin/security",
            }

        with (
            mock.patch.object(Path, "exists", autospec=True, side_effect=path_exists),
            mock.patch.object(Path, "open", mock.mock_open(read_data=b"plist")),
            mock.patch.object(
                cli.plistlib,
                "load",
                return_value={"CFBundleShortVersionString": "3.1.9"},
            ),
            mock.patch.object(
                cli.socket, "create_connection", return_value=nullcontext()
            ),
            mock.patch.object(
                cli,
                "resolve_credential",
                return_value=Credential("doctor-secret", "keychain"),
            ),
            mock.patch.object(cli.shutil, "which", return_value=None),
        ):
            status, payload, _, _ = self.invoke_json("doctor")
        self.assertEqual(status, 4)
        app_check = next(
            item for item in payload["checks"] if item["name"] == "GoodLinks app"
        )
        self.assertEqual(app_check["status"], "failure")
        self.assertIn("3.2 or later", app_check["detail"])

    def test_structured_auth_api_connection_and_not_found_errors(self) -> None:
        failures = [
            (
                AuthError("authentication_failed", "Bad token."),
                3,
                "authentication_failed",
            ),
            (APIConnectionError("api_unreachable", "Offline."), 4, "api_unreachable"),
            (NotFoundError("Gone."), 5, "not_found"),
            (APIError("http_error", "Server error.", status=500), 6, "http_error"),
        ]
        for failure, expected_status, expected_code in failures:
            with self.subTest(code=expected_code):
                self.api.links_failure = failure
                status, payload, stdout, stderr = self.invoke_json("links", "list")
                self.assertEqual(status, expected_status)
                self.assertEqual(stdout, "")
                self.assertTrue(stderr.endswith("\n"))
                self.assertEqual(payload["ok"], False)
                self.assertEqual(payload["error"]["code"], expected_code)
                self.assertEqual(payload["error"]["exitCode"], expected_status)


class _HTTPResponse:
    def __init__(
        self, status: int, body: bytes, content_type: str = "application/json"
    ) -> None:
        self.status = status
        self._body = body
        self.headers = mock.Mock()
        self.headers.get_content_type.return_value = content_type

    def read(self, amount: int = -1) -> bytes:
        return self._body if amount < 0 else self._body[:amount]

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_HTTPResponse":
        return self

    def __exit__(self, *_: Any) -> None:
        return None


class _Transport:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.requests: list[Any] = []

    def open(self, request: Any, timeout: float) -> Any:
        self.requests.append((request, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class APIEncodingAndErrorTests(TestCase):
    def test_path_and_repeated_query_values_are_encoded_without_loss(self) -> None:
        api = GoodLinksAPI("secret", base_url="http://localhost:9428/api/v1/")
        component = "id /? #é"
        self.assertEqual(
            api.encode_path_component(component), "id%20%2F%3F%20%23%C3%A9"
        )
        url = api.build_url(
            f"links/{api.encode_path_component(component)}",
            [
                ("tag", "Apple News"),
                ("tag", "AI/ML"),
                ("id", "one"),
                ("id", "two/two"),
                ("read", False),
            ],
        )
        self.assertEqual(
            url,
            "http://localhost:9428/api/v1/links/id%20%2F%3F%20%23%C3%A9"
            "?tag=Apple+News&tag=AI%2FML&id=one&id=two%2Ftwo&read=false",
        )

    def test_request_sends_bearer_and_canonical_utf8_json(self) -> None:
        transport = _Transport(_HTTPResponse(200, b'{"ok":true}'))
        api = GoodLinksAPI("super-secret", transport=transport)
        self.assertEqual(
            api.json_request("POST", "links", body={"title": "Café", "starred": False}),
            {"ok": True},
        )
        request, timeout = transport.requests[0]
        self.assertEqual(timeout, 15.0)
        self.assertEqual(request.get_header("Authorization"), "Bearer super-secret")
        self.assertEqual(request.data, b'{"title":"Caf\xc3\xa9","starred":false}')

    def test_http_statuses_map_to_stable_errors(self) -> None:
        cases = [
            (401, AuthError, "authentication_failed", 3),
            (404, NotFoundError, "not_found", 5),
            (422, APIError, "http_error", 6),
        ]
        for status, error_type, code, exit_code in cases:
            with self.subTest(status=status):
                body = b'{"error":"Server said no","details":{"field":"url"}}'
                error = urllib.error.HTTPError(
                    "http://localhost/api/v1/links",
                    status,
                    "failure",
                    {},
                    io.BytesIO(body),
                )
                api = GoodLinksAPI("secret", transport=_Transport(error))
                with self.assertRaises(error_type) as caught:
                    api.get_link("id/with space")
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(int(caught.exception.exit_code), exit_code)
                self.assertEqual(caught.exception.details["status"], status)
                self.assertEqual(
                    caught.exception.details["serverDetails"], {"field": "url"}
                )
                error.close()

    def test_invalid_json_and_network_failure_map_to_api_and_connection_errors(
        self,
    ) -> None:
        api = GoodLinksAPI(
            "secret", transport=_Transport(_HTTPResponse(200, b"not json"))
        )
        with self.assertRaises(APIError) as invalid:
            api.links([])
        self.assertEqual(invalid.exception.code, "invalid_response")

        reason = urllib.error.URLError("connection refused")
        api = GoodLinksAPI("secret", transport=_Transport(reason))
        with self.assertRaises(APIConnectionError) as offline:
            api.links([])
        self.assertEqual(offline.exception.code, "api_unreachable")
        self.assertNotIn("secret", str(offline.exception.as_dict()))


if __name__ == "__main__":
    import unittest

    unittest.main()

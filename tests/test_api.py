"""Unit tests for the dependency-free GoodLinks HTTP client."""

from __future__ import annotations

import io
import json
import socket
import sys
import threading
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from email.message import Message
from pathlib import Path
from typing import Any
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goodlinksctl.api import (  # noqa: E402
    DEFAULT_API_URL,
    MAX_ERROR_RESPONSE_BYTES,
    MAX_RESPONSE_BYTES,
    GoodLinksAPI,
    RejectRedirectHandler,
    Response,
    URLTransport,
    normalize_base_url,
)
from goodlinksctl.errors import (  # noqa: E402
    APIError,
    AuthError,
    ConnectionError as GoodLinksConnectionError,
    NotFoundError,
    UsageError,
)


class FakeResponse:
    def __init__(
        self,
        body: bytes = b"{}",
        *,
        status: int = 200,
        content_type: str = "application/json; charset=utf-8",
    ) -> None:
        self._body = body
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.entered = False
        self.exited = False

    def __enter__(self) -> "FakeResponse":
        self.entered = True
        return self

    def __exit__(self, *_: object) -> None:
        self.exited = True

    def read(self, amount: int = -1) -> bytes:
        return self._body if amount < 0 else self._body[:amount]

    def getcode(self) -> int:
        return self.status


class RecordingTransport:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[tuple[Any, float]] = []

    def open(self, request: Any, timeout: float) -> Any:
        self.calls.append((request, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


def http_error(
    code: int, body: bytes, *, content_type: str = "application/json"
) -> urllib.error.HTTPError:
    headers = Message()
    headers["Content-Type"] = content_type
    return urllib.error.HTTPError(
        "http://localhost:9428/api/v1/links",
        code,
        "failure",
        headers,
        io.BytesIO(body),
    )


class ResponseTests(TestCase):
    def test_json_decodes_utf8_and_preserves_unicode(self) -> None:
        response = Response(200, "application/json", '{"title":"Caffè ☕️"}'.encode())
        self.assertEqual(response.json(), {"title": "Caffè ☕️"})

    def test_json_maps_malformed_json_to_structured_api_error(self) -> None:
        with self.assertRaises(APIError) as raised:
            Response(200, "application/json", b"not json").json()
        self.assertEqual(raised.exception.code, "invalid_response")
        self.assertEqual(raised.exception.details, {"status": 200})

    def test_json_maps_invalid_utf8_to_structured_api_error(self) -> None:
        with self.assertRaises(APIError) as raised:
            Response(200, "application/json", b"\xff").json()
        self.assertEqual(raised.exception.code, "invalid_response")

    def test_text_decodes_utf8(self) -> None:
        self.assertEqual(Response(200, "text/plain", "naïve".encode()).text(), "naïve")

    def test_text_rejects_invalid_utf8(self) -> None:
        with self.assertRaises(APIError) as raised:
            Response(200, "text/plain", b"\x80").text()
        self.assertEqual(raised.exception.code, "invalid_response_encoding")
        self.assertEqual(raised.exception.details["status"], 200)


class URLTests(TestCase):
    def test_default_api_url_is_normalized_without_change(self) -> None:
        self.assertEqual(normalize_base_url(DEFAULT_API_URL), DEFAULT_API_URL)

    def test_host_only_url_gets_official_api_path(self) -> None:
        self.assertEqual(
            normalize_base_url(" http://localhost:9428/ "), DEFAULT_API_URL
        )

    def test_custom_path_is_preserved_and_trailing_slashes_removed(self) -> None:
        self.assertEqual(
            normalize_base_url("https://example.test:9443/custom/api///"),
            "https://example.test:9443/custom/api",
        )

    def test_plain_http_is_limited_to_loopback_hosts(self) -> None:
        for value in (
            "http://127.0.0.1:9428/api/v1",
            "http://[::1]:9428/api/v1",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_base_url(value), value)

        with self.assertRaises(UsageError) as raised:
            normalize_base_url("http://example.test/api/v1")
        self.assertEqual(raised.exception.code, "insecure_api_url")
        self.assertEqual(
            normalize_base_url("https://example.test/api/v1"),
            "https://example.test/api/v1",
        )

    def test_invalid_base_urls_are_rejected(self) -> None:
        invalid = [
            "localhost:9428",
            "ftp://localhost/api/v1",
            "http:///api/v1",
            "http://user:secret@localhost/api/v1",
            "http://localhost/api/v1?q=secret",
            "http://localhost/api/v1#fragment",
            "http://localhost:99999/api/v1",
            "http://[::1",
            "http://local host:9428/api/v1",
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(UsageError) as raised:
                normalize_base_url(value)
            self.assertEqual(raised.exception.code, "invalid_api_url")
            self.assertEqual(raised.exception.details, {})

    def test_invalid_base_url_does_not_echo_embedded_secrets(self) -> None:
        secret = "do-not-echo-this"
        for value in (
            f"http://user:{secret}@localhost/api/v1",
            f"http://localhost/api/v1?token={secret}",
            f"http://localhost/api/v1#{secret}",
        ):
            with self.subTest(value=value), self.assertRaises(UsageError) as raised:
                normalize_base_url(value)
            self.assertNotIn(secret, json.dumps(raised.exception.as_dict()))

    def test_path_component_encoding_escapes_reserved_characters_and_unicode(
        self,
    ) -> None:
        encoded = GoodLinksAPI.encode_path_component("folder/id ?#%/caffè")
        self.assertEqual(encoded, "folder%2Fid%20%3F%23%25%2Fcaff%C3%A8")

    def test_query_encoding_preserves_order_repeats_and_values(self) -> None:
        api = GoodLinksAPI("test-token")
        url = api.build_url(
            "/links",
            [
                ("tag", "ios & mac"),
                ("tag", "caffè/☕️"),
                ("id", "first/id"),
                ("id", "second ? id"),
                ("autoDownload", False),
            ],
        )
        split = urllib.parse.urlsplit(url)
        self.assertEqual(split.path, "/api/v1/links")
        self.assertEqual(
            urllib.parse.parse_qsl(split.query, keep_blank_values=True),
            [
                ("tag", "ios & mac"),
                ("tag", "caffè/☕️"),
                ("id", "first/id"),
                ("id", "second ? id"),
                ("autoDownload", "false"),
            ],
        )
        self.assertIn("tag=ios+%26+mac", split.query)
        self.assertIn("tag=caff%C3%A8%2F%E2%98%95%EF%B8%8F", split.query)


class RequestTests(TestCase):
    def test_url_transport_disables_ambient_proxies(self) -> None:
        opener = mock.Mock()
        with mock.patch(
            "goodlinksctl.api.urllib.request.build_opener", return_value=opener
        ) as build_opener:
            transport = URLTransport()

        proxy_handler, redirect_handler = build_opener.call_args.args
        self.assertIsInstance(proxy_handler, urllib.request.ProxyHandler)
        self.assertEqual(proxy_handler.proxies, {})
        self.assertIsInstance(redirect_handler, RejectRedirectHandler)

        request = urllib.request.Request("http://localhost:9428/api/v1/links")
        transport.open(request, 2.5)
        opener.open.assert_called_once_with(request, timeout=2.5)

    def test_redirect_is_rejected_without_forwarding_authorization(self) -> None:
        received_authorization: list[str | None] = []

        class SinkHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                received_authorization.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"data":[],"hasMore":false}')

            def log_message(self, _format: str, *args: Any) -> None:
                pass

        sink = HTTPServer(("127.0.0.1", 0), SinkHandler)

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(302)
                self.send_header(
                    "Location", f"http://127.0.0.1:{sink.server_port}/sink"
                )
                self.end_headers()

            def log_message(self, _format: str, *args: Any) -> None:
                pass

        redirect = HTTPServer(("127.0.0.1", 0), RedirectHandler)
        threads = [
            threading.Thread(target=server.serve_forever, daemon=True)
            for server in (sink, redirect)
        ]
        for thread in threads:
            thread.start()
        try:
            api = GoodLinksAPI(
                "dummy-audit-token",
                base_url=f"http://127.0.0.1:{redirect.server_port}/api/v1",
            )
            with self.assertRaises(APIError) as raised:
                api.links([])
            self.assertEqual(raised.exception.details["status"], 302)
            self.assertEqual(received_authorization, [])
        finally:
            for server in (sink, redirect):
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join(timeout=1)

    def test_constructor_rejects_nonpositive_timeout(self) -> None:
        for timeout in (0, -0.1, float("nan"), float("inf"), float("-inf")):
            with self.subTest(timeout=timeout), self.assertRaises(UsageError) as raised:
                GoodLinksAPI("token", timeout=timeout)
            self.assertEqual(raised.exception.code, "invalid_timeout")

    def test_get_request_sends_auth_accept_user_agent_and_timeout(self) -> None:
        response = FakeResponse(b'{"ok":true}')
        transport = RecordingTransport(response)
        api = GoodLinksAPI("private-test-token", timeout=2.5, transport=transport)

        result = api.request("GET", "links", query=[("search", "one & two")])

        self.assertEqual(result.json(), {"ok": True})
        self.assertEqual(len(transport.calls), 1)
        request, timeout = transport.calls[0]
        self.assertEqual(timeout, 2.5)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(
            request.full_url,
            "http://localhost:9428/api/v1/links?search=one+%26+two",
        )
        self.assertEqual(
            request.get_header("Authorization"), "Bearer private-test-token"
        )
        self.assertEqual(
            request.get_header("Accept"),
            "application/json, text/plain, text/html, text/markdown",
        )
        self.assertEqual(request.get_header("User-agent"), "GoodLinksCTL/1.0.0")
        self.assertIsNone(request.data)
        self.assertTrue(response.entered)
        self.assertTrue(response.exited)

    def test_json_request_serializes_compact_utf8_body(self) -> None:
        response = FakeResponse(b'{"id":"new"}', status=201)
        transport = RecordingTransport(response)
        api = GoodLinksAPI("token", transport=transport)
        body = {"url": "https://example.com/caffè", "tags": ["iOS", "A & B"]}

        result = api.json_request("POST", "links", body=body)

        self.assertEqual(result, {"id": "new"})
        request = transport.calls[0][0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            request.get_header("Content-type"), "application/json; charset=utf-8"
        )
        self.assertEqual(
            request.data,
            json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(),
        )
        self.assertNotIn(b"\\u", request.data)

    def test_raw_response_preserves_status_content_type_and_bytes(self) -> None:
        payload = b"<article>hello</article>"
        transport = RecordingTransport(
            FakeResponse(payload, content_type="text/html; charset=utf-8")
        )
        result = GoodLinksAPI("token", transport=transport).request(
            "GET", "links/1/content"
        )
        self.assertEqual(result.status, 200)
        self.assertEqual(result.content_type, "text/html")
        self.assertEqual(result.body, payload)

    def test_success_response_has_a_hard_byte_limit(self) -> None:
        response = FakeResponse(b"12345")
        with (
            mock.patch("goodlinksctl.api.MAX_RESPONSE_BYTES", 4),
            self.assertRaises(APIError) as raised,
        ):
            GoodLinksAPI("token", transport=RecordingTransport(response)).request(
                "GET", "links"
            )
        self.assertEqual(raised.exception.code, "response_too_large")
        self.assertEqual(raised.exception.details["maximumBytes"], 4)
        self.assertEqual(raised.exception.details["responseKind"], "successful")
        self.assertEqual(MAX_RESPONSE_BYTES, 64 * 1024 * 1024)

    def test_401_maps_to_auth_error_with_stable_details(self) -> None:
        error = http_error(
            401, b'{"error":"bad token","details":{"hint":"replace it"}}'
        )
        self.addCleanup(error.close)
        client_secret = "private-client-secret-401"
        api = GoodLinksAPI(client_secret, transport=RecordingTransport(error))
        with self.assertRaises(AuthError) as raised:
            api.request("GET", "links")
        self.assertEqual(raised.exception.code, "authentication_failed")
        self.assertEqual(raised.exception.details["status"], 401)
        self.assertEqual(raised.exception.details["serverError"], "bad token")
        self.assertEqual(
            raised.exception.details["serverDetails"], {"hint": "replace it"}
        )
        self.assertNotIn(client_secret, repr(raised.exception.details))

    def test_http_error_recursively_redacts_an_echoed_bearer(self) -> None:
        secret = "private-echoed-token"
        payload = json.dumps(
            {
                "error": f"rejected {secret}",
                "details": {"nested": [secret, {f"key-{secret}": f"x-{secret}-y"}]},
            }
        ).encode()
        error = http_error(401, payload)
        self.addCleanup(error.close)
        api = GoodLinksAPI(secret, transport=RecordingTransport(error))
        with self.assertRaises(AuthError) as raised:
            api.request("GET", "links")
        serialized = json.dumps(raised.exception.as_dict(), sort_keys=True)
        self.assertNotIn(secret, serialized)
        self.assertIn("[redacted]", serialized)

    def test_404_maps_to_not_found_using_server_message(self) -> None:
        error = http_error(404, b'{"error":"No such link"}')
        self.addCleanup(error.close)
        api = GoodLinksAPI(
            "token",
            transport=RecordingTransport(error),
        )
        with self.assertRaises(NotFoundError) as raised:
            api.request("GET", "links/missing%2Fid")
        self.assertEqual(raised.exception.code, "not_found")
        self.assertEqual(str(raised.exception), "No such link")
        self.assertEqual(raised.exception.details["path"], "/links/missing%2Fid")

    def test_other_http_error_maps_json_server_fields(self) -> None:
        error = http_error(422, b'{"error":"Invalid filter","details":["sort"]}')
        self.addCleanup(error.close)
        api = GoodLinksAPI(
            "token",
            transport=RecordingTransport(error),
        )
        with self.assertRaises(APIError) as raised:
            api.request("PATCH", "links/abc")
        self.assertEqual(raised.exception.code, "http_error")
        self.assertEqual(str(raised.exception), "Invalid filter")
        self.assertEqual(
            raised.exception.details,
            {
                "method": "PATCH",
                "path": "/links/abc",
                "status": 422,
                "serverError": "Invalid filter",
                "serverDetails": ["sort"],
            },
        )

    def test_non_json_http_error_uses_safe_fallback(self) -> None:
        error = http_error(500, b"<html>nope</html>")
        self.addCleanup(error.close)
        api = GoodLinksAPI("token", transport=RecordingTransport(error))
        with self.assertRaises(APIError) as raised:
            api.request("GET", "links")
        self.assertEqual(str(raised.exception), "GoodLinks returned HTTP 500.")
        self.assertNotIn("serverError", raised.exception.details)
        self.assertNotIn("serverDetails", raised.exception.details)

    def test_error_response_has_a_smaller_hard_byte_limit(self) -> None:
        error = http_error(500, b"12345")
        self.addCleanup(error.close)
        with (
            mock.patch("goodlinksctl.api.MAX_ERROR_RESPONSE_BYTES", 4),
            self.assertRaises(APIError) as raised,
        ):
            GoodLinksAPI("token", transport=RecordingTransport(error)).request(
                "GET", "links"
            )
        self.assertEqual(raised.exception.code, "response_too_large")
        self.assertEqual(raised.exception.details["maximumBytes"], 4)
        self.assertEqual(raised.exception.details["responseKind"], "error")
        self.assertEqual(MAX_ERROR_RESPONSE_BYTES, 1024 * 1024)

    def test_connection_failures_map_to_connection_error(self) -> None:
        failures = [
            urllib.error.URLError("connection refused"),
            TimeoutError("timed out"),
            socket.timeout("socket timed out"),
            ConnectionRefusedError("refused"),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                api = GoodLinksAPI("token", transport=RecordingTransport(failure))
                with self.assertRaises(GoodLinksConnectionError) as raised:
                    api.request("GET", "links")
                self.assertEqual(raised.exception.code, "api_unreachable")
                self.assertEqual(raised.exception.details["apiURL"], DEFAULT_API_URL)
                self.assertTrue(raised.exception.details["reason"])


class EndpointTests(TestCase):
    def setUp(self) -> None:
        self.api = GoodLinksAPI("token")

    def test_read_endpoints_use_documented_methods_paths_and_query(self) -> None:
        cases = [
            (
                "get_link",
                ("id/with space",),
                {},
                ("GET", "links/id%2Fwith%20space"),
                {},
            ),
            (
                "get_link_by_url",
                ("https://example.com/a?x=1&y=2",),
                {},
                ("GET", "links"),
                {"query": [("url", "https://example.com/a?x=1&y=2")]},
            ),
            ("current_link", (), {}, ("GET", "links/current"), {}),
            (
                "links",
                ([("tag", "one"), ("tag", "two")],),
                {},
                ("GET", "links"),
                {"query": [("tag", "one"), ("tag", "two")]},
            ),
            (
                "list_links",
                (
                    "smart/list ☕️",
                    [("limit", 10)],
                ),
                {},
                ("GET", "lists/smart%2Flist%20%E2%98%95%EF%B8%8F"),
                {"query": [("limit", 10)]},
            ),
            ("lists", (), {}, ("GET", "lists"), {}),
            ("tags", (), {}, ("GET", "tags"), {}),
            (
                "highlights",
                ([("linkID", "a"), ("linkID", "b")],),
                {},
                ("GET", "highlights"),
                {"query": [("linkID", "a"), ("linkID", "b")]},
            ),
        ]
        for name, args, kwargs, positional, expected_kwargs in cases:
            with (
                self.subTest(endpoint=name),
                mock.patch.object(
                    self.api, "json_request", return_value={"data": []}
                ) as request,
            ):
                getattr(self.api, name)(*args, **kwargs)
                request.assert_called_once_with(*positional, **expected_kwargs)

    def test_mutation_endpoints_use_documented_methods_and_bodies(self) -> None:
        cases = [
            (
                "add_link",
                ({"url": "https://example.com"},),
                ("POST", "links"),
                {"body": {"url": "https://example.com"}},
            ),
            (
                "update_link",
                ("link/id", {"starred": True}),
                ("PATCH", "links/link%2Fid"),
                {"body": {"starred": True}},
            ),
            (
                "update_highlight",
                ("high/id", {"note": "Caffè"}),
                ("PATCH", "highlights/high%2Fid"),
                {"body": {"note": "Caffè"}},
            ),
        ]
        for name, args, positional, expected_kwargs in cases:
            with (
                self.subTest(endpoint=name),
                mock.patch.object(
                    self.api, "json_request", return_value={"id": "result"}
                ) as request,
            ):
                getattr(self.api, name)(*args)
                request.assert_called_once_with(*positional, **expected_kwargs)

    def test_bulk_delete_repeats_id_query_parameters_in_order(self) -> None:
        with mock.patch.object(
            self.api,
            "request",
            return_value=Response(204, "application/octet-stream", b""),
        ) as request:
            self.api.delete_links(["first/id", "second id", "三"])
        request.assert_called_once_with(
            "DELETE",
            "links",
            query=[("id", "first/id"), ("id", "second id"), ("id", "三")],
        )

    def test_bulk_delete_rejects_unexpected_success_status(self) -> None:
        with mock.patch.object(
            self.api, "request", return_value=Response(200, "application/json", b"{}")
        ):
            with self.assertRaises(APIError) as raised:
                self.api.delete_links(["fixture"])
        self.assertEqual(raised.exception.code, "unexpected_status")
        self.assertEqual(raised.exception.details, {"expected": 204, "status": 200})

    def test_article_content_supports_every_documented_format_and_boolean_mode(
        self,
    ) -> None:
        raw = Response(200, "text/plain", b"article")
        for format_name in ("html", "plaintext", "markdown"):
            for auto_download in (True, False):
                with (
                    self.subTest(format=format_name, auto_download=auto_download),
                    mock.patch.object(self.api, "request", return_value=raw) as request,
                ):
                    result = self.api.article_content(
                        "link/id", format_name=format_name, auto_download=auto_download
                    )
                    self.assertIs(result, raw)
                    request.assert_called_once_with(
                        "GET",
                        "links/link%2Fid/content",
                        query=[
                            ("format", format_name),
                            ("autoDownload", auto_download),
                        ],
                    )

    def test_highlight_export_returns_raw_response(self) -> None:
        raw = Response(200, "text/markdown", b"# Highlights")
        with mock.patch.object(self.api, "request", return_value=raw) as request:
            result = self.api.export_highlights("link/id")
        self.assertIs(result, raw)
        request.assert_called_once_with("GET", "links/link%2Fid/highlights/export")


if __name__ == "__main__":
    import unittest

    unittest.main()

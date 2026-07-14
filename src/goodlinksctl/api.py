"""Dependency-free client for the official GoodLinks local HTTP API."""

from __future__ import annotations

import json
import ipaddress
import math
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable, Protocol

from . import __version__
from .errors import APIError, AuthError, ConnectionError, NotFoundError, UsageError


DEFAULT_API_URL = "http://localhost:9428/api/v1"
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
MAX_ERROR_RESPONSE_BYTES = 1024 * 1024


class Transport(Protocol):
    def open(self, request: urllib.request.Request, timeout: float) -> Any: ...


class RejectRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Keep bearer credentials on the explicitly configured API origin."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


class URLTransport:
    def __init__(self) -> None:
        # The official API is local and does not redirect. A private opener both
        # bypasses ambient proxy configuration and prevents urllib from carrying
        # the Authorization header to a redirect target.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), RejectRedirectHandler()
        )

    def open(self, request: urllib.request.Request, timeout: float) -> Any:
        return self.opener.open(request, timeout=timeout)


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    content_type: str
    body: bytes

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise APIError(
                "invalid_response",
                "GoodLinks returned invalid JSON.",
                status=self.status,
            ) from exc

    def text(self) -> str:
        try:
            return self.body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise APIError(
                "invalid_response_encoding",
                "GoodLinks returned content that is not valid UTF-8.",
                status=self.status,
            ) from exc


def _is_loopback_host(hostname: str) -> bool:
    if hostname.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def normalize_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    try:
        parsed = urllib.parse.urlsplit(value)
        parsed.port
    except ValueError as exc:
        raise UsageError(
            "invalid_api_url",
            "API URL must be a valid absolute HTTP or HTTPS URL.",
        ) from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UsageError(
            "invalid_api_url",
            "API URL must be an absolute HTTP or HTTPS URL.",
        )
    if (
        parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or any(character.isspace() for character in parsed.netloc)
    ):
        raise UsageError(
            "invalid_api_url",
            "API URL cannot contain credentials, a query, or a fragment.",
        )
    if parsed.scheme == "http" and not _is_loopback_host(parsed.hostname):
        raise UsageError(
            "insecure_api_url",
            "Plain HTTP is allowed only for a loopback GoodLinks API; use HTTPS for remote hosts.",
        )
    path = parsed.path.rstrip("/")
    if not path:
        path = "/api/v1"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _read_limited_response(
    stream: Any,
    maximum: int,
    *,
    response_kind: str,
    method: str,
    path: str,
    status: int,
) -> bytes:
    payload = stream.read(maximum + 1)
    if len(payload) > maximum:
        raise APIError(
            "response_too_large",
            f"GoodLinks returned a {response_kind} response larger than the {maximum}-byte client limit.",
            maximumBytes=maximum,
            method=method,
            path="/" + path.lstrip("/"),
            responseKind=response_kind,
            status=status,
        )
    return payload


def _error_payload(body: bytes) -> tuple[str | None, Any | None]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, None
    if not isinstance(payload, dict):
        return None, payload
    message = payload.get("error")
    return message if isinstance(message, str) else None, payload.get("details")


def _redact_secret(value: Any, secret: str) -> Any:
    if not secret:
        return value
    if isinstance(value, str):
        return value.replace(secret, "[redacted]")
    if isinstance(value, list):
        return [_redact_secret(item, secret) for item in value]
    if isinstance(value, dict):
        return {
            _redact_secret(key, secret)
            if isinstance(key, str)
            else key: _redact_secret(item, secret)
            for key, item in value.items()
        }
    return value


class GoodLinksAPI:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = DEFAULT_API_URL,
        timeout: float = 15.0,
        transport: Transport | None = None,
    ) -> None:
        self.token = token
        self.base_url = normalize_base_url(base_url)
        if not math.isfinite(timeout) or timeout <= 0:
            raise UsageError(
                "invalid_timeout",
                "Timeout must be a finite number greater than zero.",
                value=timeout,
            )
        self.timeout = timeout
        self.transport = transport or URLTransport()

    @staticmethod
    def encode_path_component(value: str) -> str:
        return urllib.parse.quote(value, safe="")

    def build_url(self, path: str, query: Iterable[tuple[str, Any]] = ()) -> str:
        encoded = urllib.parse.urlencode(
            [
                (key, str(value).lower() if isinstance(value, bool) else str(value))
                for key, value in query
            ]
        )
        return f"{self.base_url}/{path.lstrip('/')}" + (
            f"?{encoded}" if encoded else ""
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        query: Iterable[tuple[str, Any]] = (),
        body: dict[str, Any] | None = None,
    ) -> Response:
        data = None
        headers = {
            "Accept": "application/json, text/plain, text/html, text/markdown",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": f"GoodLinksCTL/{__version__}",
        }
        if body is not None:
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(
            self.build_url(path, query),
            data=data,
            headers=headers,
            method=method,
        )
        try:
            response = self.transport.open(request, self.timeout)
            with response:
                status = int(getattr(response, "status", response.getcode()))
                payload = _read_limited_response(
                    response,
                    MAX_RESPONSE_BYTES,
                    response_kind="successful",
                    method=method,
                    path=path,
                    status=status,
                )
                content_type = (
                    response.headers.get_content_type()
                    if response.headers
                    else "application/octet-stream"
                )
                return Response(status, content_type, payload)
        except urllib.error.HTTPError as exc:
            try:
                payload = _read_limited_response(
                    exc,
                    MAX_ERROR_RESPONSE_BYTES,
                    response_kind="error",
                    method=method,
                    path=path,
                    status=exc.code,
                )
            finally:
                exc.close()
            server_message, server_details = _error_payload(payload)
            server_message = _redact_secret(server_message, self.token)
            server_details = _redact_secret(server_details, self.token)
            details: dict[str, Any] = {
                "method": method,
                "path": "/" + path.lstrip("/"),
                "status": exc.code,
            }
            if server_message:
                details["serverError"] = server_message
            if server_details is not None:
                details["serverDetails"] = server_details
            if exc.code == 401:
                raise AuthError(
                    "authentication_failed",
                    "GoodLinks rejected the API token.",
                    **details,
                ) from exc
            if exc.code == 404:
                raise NotFoundError(
                    server_message or "The requested GoodLinks resource was not found.",
                    **details,
                ) from exc
            raise APIError(
                "http_error",
                server_message or f"GoodLinks returned HTTP {exc.code}.",
                **details,
            ) from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            ConnectionRefusedError,
        ) as exc:
            reason = getattr(exc, "reason", exc)
            raise ConnectionError(
                "api_unreachable",
                "Could not connect to the GoodLinks API server.",
                apiURL=self.base_url,
                reason=_redact_secret(str(reason), self.token),
            ) from exc

    def json_request(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.request(method, path, **kwargs).json()

    def get_link(self, link_id: str) -> dict[str, Any]:
        return self.json_request("GET", f"links/{self.encode_path_component(link_id)}")

    def get_link_by_url(self, url: str) -> dict[str, Any]:
        return self.json_request("GET", "links", query=[("url", url)])

    def current_link(self) -> dict[str, Any]:
        return self.json_request("GET", "links/current")

    def links(self, query: Iterable[tuple[str, Any]]) -> dict[str, Any]:
        return self.json_request("GET", "links", query=query)

    def list_links(
        self, list_name: str, query: Iterable[tuple[str, Any]]
    ) -> dict[str, Any]:
        return self.json_request(
            "GET", f"lists/{self.encode_path_component(list_name)}", query=query
        )

    def add_link(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.json_request("POST", "links", body=body)

    def update_link(self, link_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.json_request(
            "PATCH", f"links/{self.encode_path_component(link_id)}", body=body
        )

    def delete_links(self, link_ids: list[str]) -> None:
        response = self.request(
            "DELETE", "links", query=[("id", item) for item in link_ids]
        )
        if response.status != 204:
            raise APIError(
                "unexpected_status",
                "GoodLinks returned an unexpected status for delete.",
                expected=204,
                status=response.status,
            )

    def article_content(
        self, link_id: str, *, format_name: str, auto_download: bool
    ) -> Response:
        return self.request(
            "GET",
            f"links/{self.encode_path_component(link_id)}/content",
            query=[("format", format_name), ("autoDownload", auto_download)],
        )

    def lists(self) -> list[dict[str, Any]]:
        return self.json_request("GET", "lists")

    def tags(self) -> list[str]:
        return self.json_request("GET", "tags")

    def highlights(self, query: Iterable[tuple[str, Any]]) -> dict[str, Any]:
        return self.json_request("GET", "highlights", query=query)

    def update_highlight(
        self, highlight_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        return self.json_request(
            "PATCH", f"highlights/{self.encode_path_component(highlight_id)}", body=body
        )

    def export_highlights(self, link_id: str) -> Response:
        return self.request(
            "GET", f"links/{self.encode_path_component(link_id)}/highlights/export"
        )

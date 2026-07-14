"""GoodLinksCTL command-line interface."""

from __future__ import annotations

import argparse
import difflib
import getpass
import json
import math
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, NoReturn, Sequence, TextIO

from . import __version__
from .api import DEFAULT_API_URL, GoodLinksAPI, normalize_base_url
from .auth import (
    TOKEN_ENV,
    Credential,
    keychain_delete,
    keychain_get,
    keychain_set,
    resolve_credential,
    validate_token,
)
from .completion import GENERATORS, SUBCOMMANDS, TOP_LEVEL
from .errors import (
    APIError,
    CLIError,
    ConfirmationError,
    ExitCode,
    IOErrorCLI,
    UsageError,
)
from .jsonutil import canonical_json, sanitize_terminal, sanitize_tty_stream
from .output import (
    color_enabled,
    human_error,
    render_highlights,
    render_links,
    render_lists,
    render_tags,
    splash,
    table,
)
from .pagination import PageResult, collect_pages
from .schemas import SCHEMAS


LIST_NAMES = ["unread", "read", "starred", "untagged", "highlighted", "all"]
LINK_SORTS = [
    "newestSaved",
    "oldestSaved",
    "newestRead",
    "oldestRead",
    "shortest",
    "longest",
    "titleA",
    "titleZ",
]
HIGHLIGHT_SORTS = ["newest", "oldest", "linkID", "content", "note"]
CONTENT_FORMATS = ["html", "plaintext", "markdown"]
OUTPUT_FORMATS = ["table", "plain", "json"]
DEFAULT_ALL_PAGES_MAX_ITEMS = 100_000
MAX_BATCH_ITEMS = 10_000
MAX_STDIN_BYTES = 16 * 1024 * 1024
MINIMUM_GOODLINKS_VERSION = (3, 2)


class Parser(argparse.ArgumentParser):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        if sys.version_info >= (3, 14):
            kwargs.setdefault("suggest_on_error", True)
        super().__init__(*args, **kwargs)
        if hasattr(self, "suggest_on_error"):
            self.suggest_on_error = True

    def error(self, message: str) -> NoReturn:
        raise UsageError("invalid_arguments", message)


class Formatter(
    argparse.RawDescriptionHelpFormatter, argparse.ArgumentDefaultsHelpFormatter
):
    pass


@dataclass(slots=True)
class GlobalOptions:
    api_url: str
    no_color: bool
    output_format: str | None
    timeout: float
    token_stdin: bool
    version: bool


@dataclass(slots=True)
class Result:
    data: Any = None
    kind: str = "value"
    exit_code: int = 0
    raw: str | None = None


@dataclass(slots=True)
class Context:
    options: GlobalOptions
    stdin: TextIO
    stdout: TextIO
    stderr: TextIO
    api_factory: Callable[..., GoodLinksAPI] = GoodLinksAPI
    _credential: Credential | None = None
    _api: GoodLinksAPI | None = None

    @property
    def output_format(self) -> str:
        if self.options.output_format:
            return self.options.output_format
        return "table" if getattr(self.stdout, "isatty", lambda: False)() else "plain"

    @property
    def json(self) -> bool:
        return self.output_format == "json"

    def credential(self) -> Credential:
        if self._credential is None:
            stdin_token = None
            if self.options.token_stdin:
                stdin_token = self.stdin.read()
            self._credential = resolve_credential(stdin_token=stdin_token)
        return self._credential

    def api(self) -> GoodLinksAPI:
        if self._api is None:
            credential = self.credential()
            self._api = self.api_factory(
                credential.token,
                base_url=self.options.api_url,
                timeout=self.options.timeout,
            )
        return self._api


def _description(text: str) -> str:
    return textwrap.dedent(text).strip()


def _bool_value(value: str) -> bool:
    normalized = value.lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise argparse.ArgumentTypeError("expected true or false")


def _add_pagination(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--limit", type=int, default=20, help="Items per API page (1–1000)."
    )
    parser.add_argument(
        "--offset", type=int, default=0, help="Items to skip before the first result."
    )
    parser.add_argument(
        "--all-pages",
        action="store_true",
        help="Follow offset pagination until hasMore is false.",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=argparse.SUPPRESS,
        help=(
            "Stop all-pages collection after this many items "
            f"(default: {DEFAULT_ALL_PAGES_MAX_ITEMS} with --all-pages)."
        ),
    )


def _add_link_search_filters(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--search", help="Search title, summary, content, URL, and author."
    )
    parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="Filter by tag; repeat for OR matching.",
    )
    parser.add_argument(
        "--starred",
        type=_bool_value,
        metavar="BOOL",
        help="Filter by starred state (true/false).",
    )
    parser.add_argument(
        "--read",
        type=_bool_value,
        metavar="BOOL",
        help="Filter by read state (true/false).",
    )
    parser.add_argument(
        "--tagged",
        type=_bool_value,
        metavar="BOOL",
        help="Filter by whether links have tags.",
    )
    parser.add_argument(
        "--highlighted",
        type=_bool_value,
        metavar="BOOL",
        help="Filter by whether links have highlights.",
    )
    parser.add_argument(
        "--word-count-min", type=int, help="Minimum article word count."
    )
    parser.add_argument(
        "--word-count-max", type=int, help="Maximum article word count."
    )
    parser.add_argument(
        "--added-after", help="Only links added after this ISO-8601 timestamp."
    )
    parser.add_argument(
        "--added-before", help="Only links added before this ISO-8601 timestamp."
    )
    parser.add_argument(
        "--read-after", help="Only links read after this ISO-8601 timestamp."
    )
    parser.add_argument(
        "--read-before", help="Only links read before this ISO-8601 timestamp."
    )
    parser.add_argument(
        "--sort",
        choices=LINK_SORTS,
        default="newestSaved",
        help="Official link sort order.",
    )
    _add_pagination(parser)


def _add_add_fields(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--title", help="Title (maximum 200 characters).")
    parser.add_argument("--summary", help="Summary (maximum 400 characters).")
    parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="Tag to set; repeat for multiple tags.",
    )
    read = parser.add_mutually_exclusive_group()
    read.add_argument(
        "--read",
        dest="read_state",
        action="store_const",
        const=True,
        help="Mark the link read.",
    )
    read.add_argument(
        "--unread",
        dest="read_state",
        action="store_const",
        const=False,
        help="Mark the link unread.",
    )
    star = parser.add_mutually_exclusive_group()
    star.add_argument(
        "--starred",
        dest="starred_state",
        action="store_const",
        const=True,
        help="Star the link.",
    )
    star.add_argument(
        "--unstarred",
        dest="starred_state",
        action="store_const",
        const=False,
        help="Do not star the link.",
    )
    parser.add_argument(
        "--added-at",
        help="Create-time ISO-8601 timestamp; ignored by server on upsert.",
    )


def _add_update_fields(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--title", help="Replacement title (maximum 200 characters).")
    parser.add_argument(
        "--summary", help="Replacement summary (maximum 400 characters)."
    )
    read = parser.add_mutually_exclusive_group()
    read.add_argument(
        "--read",
        dest="read_state",
        action="store_const",
        const=True,
        help="Mark links read.",
    )
    read.add_argument(
        "--unread",
        dest="read_state",
        action="store_const",
        const=False,
        help="Mark links unread.",
    )
    star = parser.add_mutually_exclusive_group()
    star.add_argument(
        "--starred",
        dest="starred_state",
        action="store_const",
        const=True,
        help="Star links.",
    )
    star.add_argument(
        "--unstarred",
        dest="starred_state",
        action="store_const",
        const=False,
        help="Unstar links.",
    )
    parser.add_argument(
        "--add-tag", action="append", default=[], help="Add a tag; repeat as needed."
    )
    parser.add_argument(
        "--remove-tag",
        action="append",
        default=[],
        help="Remove a tag; repeat as needed.",
    )
    replace = parser.add_mutually_exclusive_group()
    replace.add_argument(
        "--tag",
        action="append",
        dest="replace_tags",
        help="Replace all tags; repeat for multiple tags.",
    )
    replace.add_argument(
        "--clear-tags",
        action="store_true",
        help="Replace all tags with an empty array.",
    )


def build_parser() -> Parser:
    parser = Parser(
        prog="goodlinksctl",
        formatter_class=Formatter,
        description=_description(
            """
            GoodLinksCTL controls the official GoodLinks local API for people and agents.

            With no command, it shows the GoodLinks logo and your five most recently saved links.
            Tokens resolve in this order: --token-stdin, GOODLINKS_TOKEN, macOS Keychain.
            """
        ),
        epilog=_description(
            """
            Examples:
              goodlinksctl
              goodlinksctl --json links list --all-pages --limit 250
              goodlinksctl links get --url 'https://example.com/article'
              printf '%s\\n' "$TOKEN" | goodlinksctl setup --stdin
              goodlinksctl doctor --json

            Run `goodlinksctl help COMMAND ...` for command-specific help.
            """
        ),
    )
    parser.add_argument(
        "--api-url",
        help=f"GoodLinks API base URL (default: {DEFAULT_API_URL}; env: GOODLINKS_API_URL).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        help="HTTP timeout in seconds (default: 15; env: GOODLINKS_TIMEOUT).",
    )
    parser.add_argument(
        "--output-format",
        choices=OUTPUT_FORMATS,
        help="Human table/plain or canonical JSON output.",
    )
    parser.add_argument(
        "--json", action="store_true", help="Shorthand for --output-format json."
    )
    parser.add_argument(
        "--no-color", action="store_true", help="Disable 24-bit ANSI color."
    )
    parser.add_argument(
        "--token-stdin",
        action="store_true",
        help="Use a one-shot token read from stdin; do not store it.",
    )
    parser.add_argument(
        "--version", action="version", version=f"GoodLinksCTL {__version__}"
    )

    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    links = commands.add_parser(
        "links",
        formatter_class=Formatter,
        help="List, get, add/upsert, update, delete, and export links.",
        description="Read and mutate links through every official GoodLinks link endpoint.",
    )
    links_sub = links.add_subparsers(
        dest="links_command", required=True, metavar="ACTION"
    )
    link_list = links_sub.add_parser(
        "list",
        aliases=["search"],
        formatter_class=Formatter,
        help="List or search links with official filters and sorting.",
        description="Search the whole library. Repeated --tag values use the API's documented OR semantics.",
        epilog="Example: goodlinksctl --json links list --tag apple --tag ai --read false --all-pages",
    )
    _add_link_search_filters(link_list)
    link_list.set_defaults(handler="links_list")

    link_get = links_sub.add_parser(
        "get",
        formatter_class=Formatter,
        help="Get links by ID or URL; accepts safe batches.",
        description="Address one or more links by ID, repeated --url, or newline-delimited IDs on stdin.",
        epilog="Examples:\n  goodlinksctl links get ID\n  goodlinksctl --json links get --url URL\n  printf 'ID1\\nID2\\n' | goodlinksctl links get --stdin --json",
    )
    link_get.add_argument("ids", nargs="*", help="One or more link IDs.")
    link_get.add_argument(
        "--url", action="append", default=[], help="Exact saved URL; repeat to batch."
    )
    link_get.add_argument(
        "--stdin",
        action="store_true",
        help="Read newline-delimited link IDs from stdin.",
    )
    link_get.set_defaults(handler="links_get")

    current = links_sub.add_parser(
        "current",
        formatter_class=Formatter,
        help="Get the currently selected GoodLinks link.",
        description="Return the link currently selected in the GoodLinks app.",
    )
    current.set_defaults(handler="links_current")

    add = links_sub.add_parser(
        "add",
        aliases=["upsert"],
        formatter_class=Formatter,
        help="Add a link or upsert an existing URL.",
        description="POST links. Existing URLs are updated exactly as documented by GoodLinks.",
        epilog=_description(
            """
            Examples:
              goodlinksctl links add 'https://example.com' --title Example --tag research
              printf 'https://one.example\\nhttps://two.example\\n' | goodlinksctl links add --stdin
              goodlinksctl links add --stdin-jsonl < links.jsonl
            JSONL accepts only: url, title, summary, tags, read, starred, addedAt.
            """
        ),
    )
    add.add_argument("url", nargs="?", help="HTTP or HTTPS URL to add/upsert.")
    inputs = add.add_mutually_exclusive_group()
    inputs.add_argument(
        "--stdin", action="store_true", help="Read newline-delimited URLs from stdin."
    )
    inputs.add_argument(
        "--stdin-jsonl",
        action="store_true",
        help="Read one add/upsert JSON object per line.",
    )
    _add_add_fields(add)
    add.set_defaults(handler="links_add")

    update = links_sub.add_parser(
        "update",
        formatter_class=Formatter,
        help="Update one or more links.",
        description="PATCH link metadata. Batch IDs are updated independently with partial-failure reporting.",
        epilog=_description(
            """
            Examples:
              goodlinksctl links update ID --starred --add-tag research
              goodlinksctl links update ID1 ID2 --read
              goodlinksctl links update --stdin-jsonl < updates.jsonl
            JSONL requires id and accepts title, summary, starred, read, addedTags,
            removedTags, and tags. `tags` overrides addedTags/removedTags on the server.
            """
        ),
    )
    update.add_argument("ids", nargs="*", help="One or more link IDs.")
    update_inputs = update.add_mutually_exclusive_group()
    update_inputs.add_argument(
        "--stdin",
        action="store_true",
        help="Read IDs from stdin and apply the shared flags.",
    )
    update_inputs.add_argument(
        "--stdin-jsonl",
        action="store_true",
        help="Read one {id,...fields} object per line.",
    )
    _add_update_fields(update)
    update.set_defaults(handler="links_update")

    delete = links_sub.add_parser(
        "delete",
        formatter_class=Formatter,
        help="Bulk-delete links with preflight and confirmation safeguards.",
        description="Move links to GoodLinks trash. Every ID is preflighted before the official bulk DELETE call.",
        epilog=_description(
            """
            Safety:
              --yes is required unless --dry-run is used.
              If any ID fails preflight, nothing is deleted by default.
              --allow-partial deletes only IDs that passed preflight and exits 7.
            """
        ),
    )
    delete.add_argument("ids", nargs="*", help="Link IDs to delete.")
    delete.add_argument(
        "--stdin",
        action="store_true",
        help="Read additional newline-delimited IDs from stdin.",
    )
    delete.add_argument(
        "--yes",
        action="store_true",
        help="Confirm moving the preflighted links to trash.",
    )
    delete.add_argument(
        "--dry-run",
        action="store_true",
        help="Preflight and print the deletion plan without deleting.",
    )
    delete.add_argument(
        "--allow-partial",
        action="store_true",
        help="Delete valid IDs even if other IDs fail preflight.",
    )
    delete.set_defaults(handler="links_delete")

    content = links_sub.add_parser(
        "content",
        formatter_class=Formatter,
        help="Export article content as HTML, plaintext, or Markdown.",
        description="GET article content in every format supported by the official API.",
        epilog="Example: goodlinksctl links content ID --format markdown --no-auto-download --save article.md",
    )
    content.add_argument("id", help="Link ID.")
    content.add_argument(
        "--format",
        choices=CONTENT_FORMATS,
        default="html",
        help="Article export format.",
    )
    content.add_argument(
        "--auto-download",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Allow GoodLinks to download uncached article content.",
    )
    content.add_argument(
        "--save", metavar="PATH", help="Write content to a file instead of stdout."
    )
    content.add_argument(
        "--force", action="store_true", help="Overwrite an existing --save path."
    )
    content.set_defaults(handler="links_content")

    lists = commands.add_parser(
        "lists",
        formatter_class=Formatter,
        help="List visible lists or query an official main list.",
        description="Read GoodLinks lists without inventing mutation or arbitrary-list query semantics.",
    )
    lists_sub = lists.add_subparsers(
        dest="lists_command", required=True, metavar="ACTION"
    )
    lists_list = lists_sub.add_parser(
        "list",
        formatter_class=Formatter,
        help="List every visible GoodLinks list.",
        description="GET /lists.",
    )
    lists_list.set_defaults(handler="lists_list")
    lists_query = lists_sub.add_parser(
        "query",
        formatter_class=Formatter,
        help="Query unread/read/starred/untagged/highlighted/all.",
        description="Query one of the six documented main lists with filters and offset pagination.",
        epilog="Example: goodlinksctl --json lists query starred --include-read --tag apple --all-pages",
    )
    lists_query.add_argument(
        "list", choices=LIST_NAMES, help="Official main-list identifier."
    )
    lists_query.add_argument(
        "--search", help="Search title, summary, content, URL, and author."
    )
    lists_query.add_argument(
        "--tag",
        action="append",
        default=[],
        help="Filter by tag; repeat for OR matching.",
    )
    lists_query.add_argument(
        "--include-read",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Include read links where relevant.",
    )
    _add_pagination(lists_query)
    lists_query.set_defaults(handler="lists_query")

    tags = commands.add_parser(
        "tags",
        formatter_class=Formatter,
        help="List tags.",
        description="Read tags attached to at least one link.",
    )
    tags_sub = tags.add_subparsers(dest="tags_command", required=True, metavar="ACTION")
    tags_list = tags_sub.add_parser(
        "list",
        formatter_class=Formatter,
        help="List all attached tags.",
        description="GET /tags.",
    )
    tags_list.set_defaults(handler="tags_list")

    highlights = commands.add_parser(
        "highlights",
        formatter_class=Formatter,
        help="Search, update, and export highlights.",
        description="Use every highlight surface documented by the GoodLinks API.",
    )
    highlights_sub = highlights.add_subparsers(
        dest="highlights_command", required=True, metavar="ACTION"
    )
    highlights_list = highlights_sub.add_parser(
        "list",
        aliases=["search"],
        formatter_class=Formatter,
        help="Search and filter highlights.",
        description="Search highlight content and notes with documented filters, sorts, and pagination.",
        epilog="Example: goodlinksctl --json highlights list --link-id ID --sort oldest --all-pages",
    )
    highlights_list.add_argument(
        "--query", "-q", help="Search highlight content and notes."
    )
    highlights_list.add_argument("--link-id", help="Filter by exact parent link ID.")
    highlights_list.add_argument("--content", help="Filter by content containing text.")
    highlights_list.add_argument("--note", help="Filter by note containing text.")
    highlights_list.add_argument(
        "--created-after", help="Only highlights created after this ISO-8601 timestamp."
    )
    highlights_list.add_argument(
        "--created-before",
        help="Only highlights created before this ISO-8601 timestamp.",
    )
    highlights_list.add_argument(
        "--sort",
        choices=HIGHLIGHT_SORTS,
        default="newest",
        help="Official highlight sort order.",
    )
    _add_pagination(highlights_list)
    highlights_list.set_defaults(handler="highlights_list")

    highlight_update = highlights_sub.add_parser(
        "update",
        formatter_class=Formatter,
        help="Set or clear highlight notes.",
        description="PATCH the only documented mutable highlight field: note.",
        epilog="Examples:\n  goodlinksctl highlights update ID --note 'Key idea'\n  goodlinksctl highlights update ID --clear-note\n  goodlinksctl highlights update --stdin-jsonl < notes.jsonl",
    )
    highlight_update.add_argument("ids", nargs="*", help="Highlight IDs.")
    highlight_input = highlight_update.add_mutually_exclusive_group()
    highlight_input.add_argument(
        "--stdin",
        action="store_true",
        help="Read IDs and apply the shared note operation.",
    )
    highlight_input.add_argument(
        "--stdin-jsonl", action="store_true", help="Read one {id,note} object per line."
    )
    note_group = highlight_update.add_mutually_exclusive_group()
    note_group.add_argument("--note", help="Replacement note.")
    note_group.add_argument(
        "--clear-note", action="store_true", help="Set the note to an empty string."
    )
    highlight_update.set_defaults(handler="highlights_update")

    highlight_export = highlights_sub.add_parser(
        "export",
        formatter_class=Formatter,
        help="Export a link's highlights using GoodLinks' configured template.",
        description="GET the server-generated Markdown highlight export for a link.",
        epilog="Example: goodlinksctl highlights export LINK_ID --save highlights.md",
    )
    highlight_export.add_argument("link_id", help="Parent link ID.")
    highlight_export.add_argument(
        "--save", metavar="PATH", help="Write Markdown to a file instead of stdout."
    )
    highlight_export.add_argument(
        "--force", action="store_true", help="Overwrite an existing --save path."
    )
    highlight_export.set_defaults(handler="highlights_export")

    auth = commands.add_parser(
        "auth",
        formatter_class=Formatter,
        help="Manage the API token in Keychain.",
        description="Inspect, set, or delete the persistent Keychain credential.",
    )
    auth_sub = auth.add_subparsers(dest="auth_command", required=True, metavar="ACTION")
    auth_status = auth_sub.add_parser(
        "status",
        formatter_class=Formatter,
        help="Show credential sources without revealing tokens.",
        description="Report environment and Keychain state; never print the token.",
    )
    auth_status.add_argument(
        "--verify", action="store_true", help="Make an authenticated API request."
    )
    auth_status.set_defaults(handler="auth_status")
    auth_set = auth_sub.add_parser(
        "set",
        formatter_class=Formatter,
        help="Validate and save a token to Keychain.",
        description="Read a token securely from stdin or a no-echo TTY prompt, validate it, then save it.",
    )
    auth_set.add_argument(
        "--stdin", action="store_true", help="Read the token from stdin."
    )
    auth_set.set_defaults(handler="setup")
    auth_delete = auth_sub.add_parser(
        "delete",
        formatter_class=Formatter,
        help="Delete the Keychain token.",
        description="Remove only GoodLinksCTL's Keychain item; environment variables are untouched.",
    )
    auth_delete.add_argument(
        "--yes", action="store_true", help="Confirm Keychain credential deletion."
    )
    auth_delete.set_defaults(handler="auth_delete")

    setup = commands.add_parser(
        "setup",
        formatter_class=Formatter,
        help="Validate and store the API token securely.",
        description="Read a token from stdin or a no-echo prompt, verify it against GoodLinks, then store it in Keychain.",
        epilog="Example: pbpaste | goodlinksctl setup --stdin",
    )
    setup.add_argument(
        "--stdin", action="store_true", help="Read the token from stdin."
    )
    setup.set_defaults(handler="setup")

    doctor = commands.add_parser(
        "doctor",
        formatter_class=Formatter,
        help="Check app, server, auth, runtime, and installation health.",
        description="Run non-destructive checks and provide exact fixes. Tokens are always redacted.",
    )
    doctor.set_defaults(handler="doctor")

    completion = commands.add_parser(
        "completions",
        formatter_class=Formatter,
        help="Generate zsh, bash, or fish completions.",
        description="Print a completion script for the selected shell.",
    )
    completion.add_argument(
        "shell", choices=sorted(GENERATORS), help="Shell completion format."
    )
    completion.set_defaults(handler="completions")

    schema = commands.add_parser(
        "schema",
        formatter_class=Formatter,
        help="Print machine-readable JSON Schemas.",
        description="Print a bundled draft 2020-12 schema for resources and stable CLI envelopes.",
    )
    schema.add_argument(
        "name", choices=[*sorted(SCHEMAS), "all"], help="Schema to print."
    )
    schema.set_defaults(handler="schema")

    help_parser = commands.add_parser(
        "help",
        formatter_class=Formatter,
        help="Show help for a command path.",
        description="Show top-level or nested command help.",
    )
    help_parser.add_argument(
        "path", nargs="*", help="Command path, such as `links delete`."
    )
    help_parser.set_defaults(handler="help")

    version = commands.add_parser(
        "version",
        formatter_class=Formatter,
        help="Print the GoodLinksCTL version.",
        description="Print the installed CLI version.",
    )
    version.set_defaults(handler="version")
    return parser


def _parse_timeout(value: str, *, source: str) -> float:
    try:
        timeout = float(value)
    except ValueError as exc:
        raise UsageError(
            "invalid_timeout", f"{source} must be a number.", value=value
        ) from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise UsageError(
            "invalid_timeout",
            "Timeout must be a finite number greater than zero.",
            value=value,
        )
    return timeout


def _extract_global_options(argv: Sequence[str]) -> tuple[list[str], GlobalOptions]:
    remaining: list[str] = []
    api_url = os.environ.get("GOODLINKS_API_URL", DEFAULT_API_URL)
    timeout_text = os.environ.get("GOODLINKS_TIMEOUT", "15")
    timeout = _parse_timeout(timeout_text, source="GOODLINKS_TIMEOUT")
    output_format: str | None = None
    no_color = False
    token_stdin = False
    version = False
    index = 0
    after_separator = False
    while index < len(argv):
        value = argv[index]
        if value == "--":
            after_separator = True
            remaining.append(value)
            index += 1
            continue
        if after_separator:
            remaining.append(value)
            index += 1
            continue
        if value == "--json":
            output_format = "json"
        elif value == "--no-color":
            no_color = True
        elif value == "--token-stdin":
            token_stdin = True
        elif value == "--version":
            version = True
        elif value in {"--api-url", "--timeout", "--output-format"}:
            if index + 1 >= len(argv):
                raise UsageError(
                    "missing_option_value", f"{value} requires a value.", option=value
                )
            option_value = argv[index + 1]
            index += 1
            if value == "--api-url":
                api_url = option_value
            elif value == "--timeout":
                timeout = _parse_timeout(option_value, source="--timeout")
            else:
                output_format = option_value
        elif any(
            value.startswith(prefix + "=")
            for prefix in ("--api-url", "--timeout", "--output-format")
        ):
            option, option_value = value.split("=", 1)
            if option == "--api-url":
                api_url = option_value
            elif option == "--timeout":
                timeout = _parse_timeout(option_value, source="--timeout")
            else:
                output_format = option_value
        else:
            remaining.append(value)
        index += 1
    if output_format is not None and output_format not in OUTPUT_FORMATS:
        raise UsageError(
            "invalid_output_format",
            f"Unknown output format `{output_format}`.",
            allowed=OUTPUT_FORMATS,
        )
    api_url = normalize_base_url(api_url)
    return remaining, GlobalOptions(
        api_url, no_color, output_format, timeout, token_stdin, version
    )


def _suggest_spelling(argv: Sequence[str]) -> None:
    if not argv or argv[0].startswith("-"):
        return
    command = argv[0]
    if command not in TOP_LEVEL:
        suggestion = difflib.get_close_matches(command, TOP_LEVEL, n=1, cutoff=0.55)
        details = {"value": command}
        if suggestion:
            details["suggestion"] = suggestion[0]
        raise UsageError("unknown_command", f"Unknown command `{command}`.", **details)
    children = SUBCOMMANDS.get(command)
    if (
        children
        and len(argv) > 1
        and not argv[1].startswith("-")
        and argv[1] not in children
    ):
        value = argv[1]
        suggestion = difflib.get_close_matches(value, children, n=1, cutoff=0.5)
        details = {"command": command, "value": value}
        if suggestion:
            details["suggestion"] = suggestion[0]
        raise UsageError(
            "unknown_subcommand", f"Unknown {command} action `{value}`.", **details
        )


def _validate_iso8601(value: str, field: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise UsageError(
            "invalid_timestamp",
            f"{field} must be an ISO-8601 timestamp with a UTC offset.",
            field=field,
            value=value,
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise UsageError(
            "invalid_timestamp",
            f"{field} must be an ISO-8601 timestamp with a UTC offset.",
            field=field,
            value=value,
        )


def _validate_url(value: str) -> None:
    try:
        parsed = urllib.parse.urlsplit(value)
        parsed.port
    except ValueError as exc:
        raise UsageError(
            "invalid_url",
            "Link URL must be a valid absolute HTTP or HTTPS URL.",
            value=value,
        ) from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UsageError(
            "invalid_url",
            "Link URL must be an absolute HTTP or HTTPS URL.",
            value=value,
        )
    if len(value) > 2000:
        raise UsageError(
            "url_too_long", "Link URL cannot exceed 2000 characters.", length=len(value)
        )


def _validate_id(value: str, *, field: str = "id") -> str:
    if not value.strip() or any(
        ord(character) < 0x20 or ord(character) == 0x7F for character in value
    ):
        raise UsageError(
            "invalid_id",
            f"{field} must be a non-empty identifier without control characters.",
            field=field,
        )
    return value


def _validate_text(value: Any, field: str, maximum: int | None) -> None:
    if not isinstance(value, str):
        raise UsageError("invalid_field", f"{field} must be a string.", field=field)
    if maximum is not None and len(value) > maximum:
        raise UsageError(
            "field_too_long",
            f"{field} cannot exceed {maximum} characters.",
            field=field,
            length=len(value),
            maximum=maximum,
        )


def _validate_tags(tags: Any, field: str = "tags") -> None:
    if not isinstance(tags, list):
        raise UsageError(
            "invalid_field", f"{field} must be an array of strings.", field=field
        )
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip() or len(tag) > 100:
            raise UsageError(
                "invalid_tag",
                "Each tag must be a non-empty string no longer than 100 characters.",
                field=field,
            )


def _validate_add_body(body: dict[str, Any]) -> dict[str, Any]:
    allowed = {"url", "title", "summary", "tags", "read", "starred", "addedAt"}
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise UsageError(
            "unsupported_fields",
            "Add input contains unsupported fields.",
            fields=unknown,
        )
    url = body.get("url")
    if not isinstance(url, str):
        raise UsageError("url_required", "Add input requires a string `url` field.")
    _validate_url(url)
    if "title" in body:
        _validate_text(body["title"], "title", 200)
    if "summary" in body:
        _validate_text(body["summary"], "summary", 400)
    if "tags" in body:
        _validate_tags(body["tags"])
    for field in ("read", "starred"):
        if field in body and not isinstance(body[field], bool):
            raise UsageError(
                "invalid_field", f"{field} must be a boolean.", field=field
            )
    if "addedAt" in body:
        _validate_text(body["addedAt"], "addedAt", None)
        _validate_iso8601(body["addedAt"], "addedAt")
    return body


def _validate_update_body(body: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "title",
        "summary",
        "starred",
        "read",
        "addedTags",
        "removedTags",
        "tags",
    }
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise UsageError(
            "unsupported_fields",
            "Update input contains unsupported fields.",
            fields=unknown,
        )
    if not body:
        raise UsageError("empty_update", "Provide at least one link field to update.")
    if "title" in body:
        _validate_text(body["title"], "title", 200)
    if "summary" in body:
        _validate_text(body["summary"], "summary", 400)
    for field in ("read", "starred"):
        if field in body and not isinstance(body[field], bool):
            raise UsageError(
                "invalid_field", f"{field} must be a boolean.", field=field
            )
    for field in ("addedTags", "removedTags", "tags"):
        if field in body:
            _validate_tags(body[field], field)
    return body


def _count_stdin_bytes(line: str, line_number: int, total: int) -> int:
    line_bytes = len(line.encode("utf-8"))
    if line_bytes > 1_048_576:
        raise UsageError(
            "stdin_line_too_long", "A stdin line exceeds 1 MiB.", line=line_number
        )
    total += line_bytes
    if total > MAX_STDIN_BYTES:
        raise UsageError(
            "stdin_too_large",
            "Stdin input exceeds the 16 MiB batch limit; split it into smaller batches.",
            maximumBytes=MAX_STDIN_BYTES,
        )
    return total


def _check_batch_count(count: int) -> None:
    if count > MAX_BATCH_ITEMS:
        raise UsageError(
            "stdin_too_many_items",
            f"Stdin contains more than {MAX_BATCH_ITEMS} items; split it into smaller batches.",
            maximumItems=MAX_BATCH_ITEMS,
        )


def _read_lines(stream: TextIO) -> list[str]:
    values: list[str] = []
    total_bytes = 0
    for line_number, line in enumerate(stream, 1):
        total_bytes = _count_stdin_bytes(line, line_number, total_bytes)
        value = line.rstrip("\r\n")
        if value:
            values.append(value)
            _check_batch_count(len(values))
    return values


def _read_jsonl(stream: TextIO) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    total_bytes = 0
    for line_number, line in enumerate(stream, 1):
        total_bytes = _count_stdin_bytes(line, line_number, total_bytes)
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise UsageError(
                "invalid_jsonl",
                "stdin contains invalid JSONL.",
                line=line_number,
                column=exc.colno,
            ) from exc
        if not isinstance(value, dict):
            raise UsageError(
                "invalid_jsonl", "Each JSONL line must be an object.", line=line_number
            )
        values.append(value)
        _check_batch_count(len(values))
    return values


def _reject_token_and_data_stdin(ctx: Context, args: argparse.Namespace) -> None:
    if not ctx.options.token_stdin:
        return
    if any(bool(getattr(args, field, False)) for field in ("stdin", "stdin_jsonl")):
        raise UsageError(
            "stdin_conflict",
            "--token-stdin cannot be combined with command data from stdin. Use GOODLINKS_TOKEN instead.",
        )


def _link_query(args: argparse.Namespace) -> list[tuple[str, Any]]:
    query: list[tuple[str, Any]] = []
    mapping = [
        ("search", "search"),
        ("starred", "starred"),
        ("read", "read"),
        ("tagged", "tagged"),
        ("highlighted", "highlighted"),
        ("word_count_min", "wordCountMin"),
        ("word_count_max", "wordCountMax"),
        ("added_after", "addedAfter"),
        ("added_before", "addedBefore"),
        ("read_after", "readAfter"),
        ("read_before", "readBefore"),
        ("sort", "sort"),
    ]
    for tag in args.tag:
        query.append(("tag", tag))
    for attribute, name in mapping:
        value = getattr(args, attribute, None)
        if value is not None:
            query.append((name, value))
    for field in ("added_after", "added_before", "read_after", "read_before"):
        value = getattr(args, field, None)
        if value:
            _validate_iso8601(value, field.replace("_", "-"))
    minimum = getattr(args, "word_count_min", None)
    maximum = getattr(args, "word_count_max", None)
    if minimum is not None and minimum < 0:
        raise UsageError("invalid_word_count", "--word-count-min cannot be negative.")
    if maximum is not None and maximum < 0:
        raise UsageError("invalid_word_count", "--word-count-max cannot be negative.")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise UsageError(
            "invalid_word_count_range",
            "--word-count-min cannot exceed --word-count-max.",
        )
    return query


def _fetch_page(
    fetch: Callable[[list[tuple[str, Any]]], dict[str, Any]],
    base_query: list[tuple[str, Any]],
    args: argparse.Namespace,
) -> PageResult:
    max_items = getattr(args, "max_items", None)
    if args.all_pages and max_items is None:
        max_items = DEFAULT_ALL_PAGES_MAX_ITEMS
    return collect_pages(
        lambda limit, offset: fetch(
            [*base_query, ("limit", limit), ("offset", offset)]
        ),
        limit=args.limit,
        offset=args.offset,
        all_pages=args.all_pages,
        max_items=max_items,
    )


def _batch(
    items: Iterable[Any], operation: Callable[[Any], Any], *, input_key: str
) -> Result:
    results: list[dict[str, Any]] = []
    succeeded = 0
    failed = 0
    for item in items:
        try:
            data = operation(item)
            results.append({input_key: item, "ok": True, "data": data})
            succeeded += 1
        except CLIError as exc:
            results.append(
                {input_key: item, "ok": False, "error": exc.as_dict()["error"]}
            )
            failed += 1
    payload = {
        "ok": failed == 0,
        "results": results,
        "summary": {
            "failed": failed,
            "succeeded": succeeded,
            "total": succeeded + failed,
        },
    }
    return Result(payload, "batch", int(ExitCode.PARTIAL) if failed else 0)


def _link_add_body(args: argparse.Namespace, url: str) -> dict[str, Any]:
    body: dict[str, Any] = {"url": url}
    if args.title is not None:
        body["title"] = args.title
    if args.summary is not None:
        body["summary"] = args.summary
    if args.tag:
        body["tags"] = args.tag
    if args.read_state is not None:
        body["read"] = args.read_state
    if args.starred_state is not None:
        body["starred"] = args.starred_state
    if args.added_at is not None:
        body["addedAt"] = args.added_at
    return _validate_add_body(body)


def _link_update_body(args: argparse.Namespace) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if args.title is not None:
        body["title"] = args.title
    if args.summary is not None:
        body["summary"] = args.summary
    if args.read_state is not None:
        body["read"] = args.read_state
    if args.starred_state is not None:
        body["starred"] = args.starred_state
    if args.add_tag:
        body["addedTags"] = args.add_tag
    if args.remove_tag:
        body["removedTags"] = args.remove_tag
    if args.replace_tags is not None:
        body["tags"] = args.replace_tags
    elif args.clear_tags:
        body["tags"] = []
    return _validate_update_body(body)


def _save_text(text: str, path_value: str | None, force: bool) -> dict[str, Any] | None:
    if path_value is None:
        return None
    path = Path(path_value).expanduser()
    try:
        if not force:
            with path.open("x", encoding="utf-8", newline="") as handle:
                handle.write(text)
        else:
            temporary_name: str | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    newline="",
                    dir=path.parent,
                    prefix=f".{path.name}.",
                    delete=False,
                ) as handle:
                    temporary_name = handle.name
                    handle.write(text)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary_name, path)
                temporary_name = None
            finally:
                if temporary_name is not None:
                    try:
                        Path(temporary_name).unlink()
                    except FileNotFoundError:
                        pass
    except FileExistsError as exc:
        raise IOErrorCLI(
            "file_exists",
            f"Refusing to overwrite `{path}` without --force.",
            path=str(path),
        ) from exc
    except OSError as exc:
        raise IOErrorCLI(
            "write_failed",
            f"Could not write `{path}`.",
            path=str(path),
            reason=str(exc),
        ) from exc
    return {"bytes": len(text.encode("utf-8")), "path": str(path.resolve())}


def handle_links_list(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    query = _link_query(args)
    page = _fetch_page(ctx.api().links, query, args)
    return Result(page.as_dict(include_meta=args.all_pages), "links-page")


def handle_links_get(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    _reject_token_and_data_stdin(ctx, args)
    ids = list(args.ids)
    if args.stdin:
        ids.extend(_read_lines(ctx.stdin))
    urls = list(args.url)
    if not ids and not urls:
        raise UsageError("target_required", "Provide a link ID, --url, or --stdin.")
    for link_id in ids:
        _validate_id(link_id, field="link ID")
    for url in urls:
        _validate_url(url)
    targets = [("id", item) for item in ids] + [("url", item) for item in urls]
    if len(targets) == 1:
        kind, value = targets[0]
        data = (
            ctx.api().get_link(value)
            if kind == "id"
            else ctx.api().get_link_by_url(value)
        )
        return Result(data, "link")

    def operation(target: tuple[str, str]) -> Any:
        kind, value = target
        return (
            ctx.api().get_link(value)
            if kind == "id"
            else ctx.api().get_link_by_url(value)
        )

    result = _batch(targets, operation, input_key="target")
    for item in result.data["results"]:
        kind, value = item.pop("target")
        item["target"] = {"type": kind, "value": value}
    return result


def handle_links_current(ctx: Context, _: argparse.Namespace, __: Parser) -> Result:
    return Result(ctx.api().current_link(), "link")


def handle_links_add(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    _reject_token_and_data_stdin(ctx, args)
    if args.stdin_jsonl:
        bodies = [_validate_add_body(item) for item in _read_jsonl(ctx.stdin)]
    elif args.stdin:
        bodies = [_link_add_body(args, url) for url in _read_lines(ctx.stdin)]
    elif args.url:
        bodies = [_link_add_body(args, args.url)]
    else:
        raise UsageError("url_required", "Provide a URL, --stdin, or --stdin-jsonl.")
    if not bodies:
        raise UsageError("empty_stdin", "No add inputs were read from stdin.")
    if len(bodies) == 1 and not (args.stdin or args.stdin_jsonl):
        return Result(ctx.api().add_link(bodies[0]), "link")
    return _batch(bodies, ctx.api().add_link, input_key="input")


def handle_links_update(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    _reject_token_and_data_stdin(ctx, args)
    operations: list[tuple[str, dict[str, Any]]] = []
    if args.stdin_jsonl:
        for item in _read_jsonl(ctx.stdin):
            link_id = item.pop("id", None)
            if not isinstance(link_id, str) or not link_id:
                raise UsageError(
                    "id_required", "Each update JSONL object requires a string `id`."
                )
            _validate_id(link_id, field="link ID")
            operations.append((link_id, _validate_update_body(item)))
    else:
        ids = list(args.ids)
        if args.stdin:
            ids.extend(_read_lines(ctx.stdin))
        if not ids:
            raise UsageError(
                "id_required", "Provide one or more IDs, --stdin, or --stdin-jsonl."
            )
        for link_id in ids:
            _validate_id(link_id, field="link ID")
        body = _link_update_body(args)
        operations = [(item, body) for item in ids]
    if not operations:
        raise UsageError("empty_stdin", "No update inputs were read from stdin.")
    if (
        len(operations) == 1
        and not (args.stdin or args.stdin_jsonl)
        and len(args.ids) == 1
    ):
        link_id, body = operations[0]
        return Result(ctx.api().update_link(link_id, body), "link")
    return _batch(
        operations,
        lambda item: ctx.api().update_link(item[0], item[1]),
        input_key="input",
    )


def handle_links_delete(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    _reject_token_and_data_stdin(ctx, args)
    ids = list(args.ids)
    if args.stdin:
        ids.extend(_read_lines(ctx.stdin))
    if not ids:
        raise UsageError("id_required", "Provide at least one link ID or --stdin.")
    for link_id in ids:
        _validate_id(link_id, field="link ID")
    if not args.yes and not args.dry_run:
        raise ConfirmationError(
            "Deleting links requires --yes. Use --dry-run to preflight without deleting.",
            count=len(ids),
        )

    preflight: list[dict[str, Any]] = []
    valid: set[str] = set()
    checked: dict[str, dict[str, Any]] = {}
    for link_id in ids:
        if link_id in checked:
            original = checked[link_id]
            duplicate = {"id": link_id, "ok": original["ok"], "duplicate": True}
            if not original["ok"]:
                duplicate["error"] = original["error"]
            preflight.append(duplicate)
            continue
        try:
            link = ctx.api().get_link(link_id)
            valid.add(link_id)
            item = {
                "id": link_id,
                "ok": True,
                "title": link.get("title"),
                "url": link.get("url"),
            }
        except CLIError as exc:
            item = {"id": link_id, "ok": False, "error": exc.as_dict()["error"]}
        checked[link_id] = item
        preflight.append(item)
    failed = sum(1 for item in preflight if not item["ok"])
    ordered_valid: list[str] = []
    emitted: set[str] = set()
    for item in ids:
        if item in valid and item not in emitted:
            ordered_valid.append(item)
            emitted.add(item)
    if args.dry_run:
        return Result(
            {
                "dryRun": True,
                "ok": failed == 0,
                "preflight": preflight,
                "summary": {
                    "failed": failed,
                    "ready": len(ordered_valid),
                    "total": len(ids),
                },
            },
            "delete",
            int(ExitCode.PARTIAL) if failed else 0,
        )
    if failed and not args.allow_partial:
        return Result(
            {
                "deleted": [],
                "ok": False,
                "preflight": preflight,
                "reason": "Preflight failed; nothing was deleted.",
                "summary": {
                    "failed": failed,
                    "ready": len(ordered_valid),
                    "total": len(ids),
                },
            },
            "delete",
            int(ExitCode.PARTIAL),
        )
    if not ordered_valid:
        return Result(
            {
                "deleted": [],
                "ok": False,
                "preflight": preflight,
                "reason": "No IDs passed preflight; nothing was deleted.",
                "summary": {"failed": failed, "ready": 0, "total": len(ids)},
            },
            "delete",
            int(ExitCode.PARTIAL),
        )
    ctx.api().delete_links(ordered_valid)
    return Result(
        {
            "deleted": ordered_valid,
            "ok": failed == 0,
            "preflight": preflight,
            "summary": {
                "deleted": len(ordered_valid),
                "failed": failed,
                "total": len(ids),
            },
        },
        "delete",
        int(ExitCode.PARTIAL) if failed else 0,
    )


def handle_links_content(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    _validate_id(args.id, field="link ID")
    response = ctx.api().article_content(
        args.id,
        format_name=args.format,
        auto_download=args.auto_download,
    )
    content = response.text()
    saved = _save_text(content, args.save, args.force)
    if saved:
        return Result(
            {
                **saved,
                "contentType": response.content_type,
                "format": args.format,
                "id": args.id,
                "ok": True,
            },
            "saved",
        )
    if ctx.json:
        return Result(
            {
                "content": content,
                "contentType": response.content_type,
                "format": args.format,
                "id": args.id,
            }
        )
    return Result(raw=content, kind="raw")


def handle_lists_list(ctx: Context, _: argparse.Namespace, __: Parser) -> Result:
    return Result(ctx.api().lists(), "lists")


def handle_lists_query(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    query: list[tuple[str, Any]] = []
    if args.search is not None:
        query.append(("search", args.search))
    query.extend(("tag", tag) for tag in args.tag)
    if args.include_read:
        query.append(("includeRead", True))
    page = _fetch_page(
        lambda values: ctx.api().list_links(args.list, values), query, args
    )
    return Result(page.as_dict(include_meta=args.all_pages), "links-page")


def handle_tags_list(ctx: Context, _: argparse.Namespace, __: Parser) -> Result:
    return Result(ctx.api().tags(), "tags")


def handle_highlights_list(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    if args.link_id is not None:
        _validate_id(args.link_id, field="link ID")
    query: list[tuple[str, Any]] = []
    mapping = [
        ("query", "q"),
        ("link_id", "linkID"),
        ("content", "content"),
        ("note", "note"),
        ("created_after", "createdAfter"),
        ("created_before", "createdBefore"),
        ("sort", "sort"),
    ]
    for attribute, name in mapping:
        value = getattr(args, attribute)
        if value is not None:
            query.append((name, value))
    for field in ("created_after", "created_before"):
        value = getattr(args, field)
        if value:
            _validate_iso8601(value, field.replace("_", "-"))
    page = _fetch_page(ctx.api().highlights, query, args)
    return Result(page.as_dict(include_meta=args.all_pages), "highlights-page")


def handle_highlights_update(
    ctx: Context, args: argparse.Namespace, _: Parser
) -> Result:
    _reject_token_and_data_stdin(ctx, args)
    operations: list[tuple[str, dict[str, Any]]] = []
    if args.stdin_jsonl:
        for item in _read_jsonl(ctx.stdin):
            unknown = sorted(set(item) - {"id", "note"})
            if unknown:
                raise UsageError(
                    "unsupported_fields",
                    "Highlight update contains unsupported fields.",
                    fields=unknown,
                )
            highlight_id = item.get("id")
            note = item.get("note")
            if not isinstance(highlight_id, str) or not highlight_id:
                raise UsageError(
                    "id_required", "Each highlight JSONL object requires a string `id`."
                )
            _validate_id(highlight_id, field="highlight ID")
            if not isinstance(note, str):
                raise UsageError(
                    "note_required",
                    "Each highlight JSONL object requires a string `note`.",
                )
            operations.append((highlight_id, {"note": note}))
    else:
        ids = list(args.ids)
        if args.stdin:
            ids.extend(_read_lines(ctx.stdin))
        if not ids:
            raise UsageError(
                "id_required", "Provide highlight IDs, --stdin, or --stdin-jsonl."
            )
        for highlight_id in ids:
            _validate_id(highlight_id, field="highlight ID")
        if args.note is None and not args.clear_note:
            raise UsageError("note_required", "Provide --note or --clear-note.")
        note = "" if args.clear_note else args.note
        operations = [(item, {"note": note}) for item in ids]
    if not operations:
        raise UsageError(
            "empty_stdin", "No highlight update inputs were read from stdin."
        )
    if (
        len(operations) == 1
        and not (args.stdin or args.stdin_jsonl)
        and len(args.ids) == 1
    ):
        highlight_id, body = operations[0]
        return Result(ctx.api().update_highlight(highlight_id, body), "highlight")
    return _batch(
        operations,
        lambda item: ctx.api().update_highlight(item[0], item[1]),
        input_key="input",
    )


def handle_highlights_export(
    ctx: Context, args: argparse.Namespace, _: Parser
) -> Result:
    _validate_id(args.link_id, field="link ID")
    response = ctx.api().export_highlights(args.link_id)
    content = response.text()
    saved = _save_text(content, args.save, args.force)
    if saved:
        return Result(
            {
                **saved,
                "contentType": response.content_type,
                "format": "markdown",
                "linkID": args.link_id,
                "ok": True,
            },
            "saved",
        )
    if ctx.json:
        return Result(
            {
                "content": content,
                "contentType": response.content_type,
                "format": "markdown",
                "linkID": args.link_id,
            }
        )
    return Result(raw=content, kind="raw")


def handle_setup(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    if ctx.options.token_stdin:
        raise UsageError(
            "stdin_conflict",
            "Use `setup --stdin`, not global --token-stdin, when saving a token.",
        )
    if args.stdin or not getattr(ctx.stdin, "isatty", lambda: False)():
        token = ctx.stdin.read()
    else:
        token = getpass.getpass("GoodLinks API token: ")
    token = validate_token(token)
    api = ctx.api_factory(
        token, base_url=ctx.options.api_url, timeout=ctx.options.timeout
    )
    api.links([("limit", 1), ("offset", 0)])
    keychain_set(token)
    return Result(
        {
            "apiURL": api.base_url,
            "credential": "keychain",
            "message": "API token validated and saved to macOS Keychain.",
            "ok": True,
        },
        "message",
    )


def handle_auth_status(ctx: Context, args: argparse.Namespace, _: Parser) -> Result:
    environment_set = bool(os.environ.get(TOKEN_ENV))
    keychain_set_value = bool(keychain_get())
    active: str | None
    if ctx.options.token_stdin:
        active = ctx.credential().source
    else:
        active = (
            "environment"
            if environment_set
            else "keychain"
            if keychain_set_value
            else None
        )
    payload: dict[str, Any] = {
        "activeSource": active,
        "environment": {"name": TOKEN_ENV, "set": environment_set},
        "keychain": {"set": keychain_set_value},
        "ok": active is not None,
        "token": "redacted" if active else None,
    }
    if args.verify:
        try:
            ctx.api().links([("limit", 1), ("offset", 0)])
            payload["verified"] = True
        except CLIError as exc:
            payload["verified"] = False
            payload["verificationError"] = exc.as_dict()["error"]
            return Result(payload, "value", int(exc.exit_code))
    return Result(payload)


def handle_auth_delete(_: Context, args: argparse.Namespace, __: Parser) -> Result:
    if not args.yes:
        raise ConfirmationError("Deleting the Keychain token requires --yes.")
    deleted = keychain_delete()
    return Result(
        {
            "deleted": deleted,
            "message": "Keychain token deleted."
            if deleted
            else "No Keychain token was present.",
            "ok": True,
        },
        "message",
    )


def _doctor_check(
    name: str, status: str, detail: str, fix: str | None = None
) -> dict[str, Any]:
    return {"detail": detail, "fix": fix, "name": name, "status": status}


def _goodlinks_version(value: Any) -> tuple[int, ...] | None:
    match = re.match(r"^\s*(\d+)\.(\d+)(?:\.(\d+))?", str(value))
    if match is None:
        return None
    return tuple(int(part) for part in match.groups(default="0"))


def handle_doctor(ctx: Context, _: argparse.Namespace, __: Parser) -> Result:
    checks: list[dict[str, Any]] = []
    app_path = Path("/Applications/GoodLinks.app")
    plist_path = app_path / "Contents/Info.plist"
    if plist_path.exists():
        try:
            with plist_path.open("rb") as handle:
                version = plistlib.load(handle).get(
                    "CFBundleShortVersionString", "unknown"
                )
            parsed_version = _goodlinks_version(version)
            if parsed_version is None:
                checks.append(
                    _doctor_check(
                        "GoodLinks app",
                        "warning",
                        f"Installed at {app_path}, but version `{version}` could not be parsed.",
                        "Confirm GoodLinks 3.2 or later is installed.",
                    )
                )
            elif parsed_version < MINIMUM_GOODLINKS_VERSION:
                checks.append(
                    _doctor_check(
                        "GoodLinks app",
                        "failure",
                        f"Installed at {app_path} (version {version}); GoodLinks 3.2 or later is required.",
                        "Update GoodLinks to version 3.2 or later.",
                    )
                )
            else:
                checks.append(
                    _doctor_check(
                        "GoodLinks app",
                        "ok",
                        f"Installed at {app_path} (version {version}).",
                    )
                )
        except (OSError, plistlib.InvalidFileException) as exc:
            checks.append(
                _doctor_check(
                    "GoodLinks app",
                    "warning",
                    f"App found, but version could not be read: {exc}",
                )
            )
    else:
        checks.append(
            _doctor_check(
                "GoodLinks app",
                "failure",
                "GoodLinks is not installed in /Applications.",
                "Install GoodLinks 3.2 or later.",
            )
        )

    checks.append(
        _doctor_check(
            "Python runtime",
            "ok" if sys.version_info >= (3, 11) else "failure",
            f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} at {sys.executable}.",
            None if sys.version_info >= (3, 11) else "Install Python 3.11 or later.",
        )
    )
    checks.append(
        _doctor_check(
            "Keychain",
            "ok" if Path("/usr/bin/security").exists() else "failure",
            "macOS security CLI is available."
            if Path("/usr/bin/security").exists()
            else "macOS security CLI is missing.",
        )
    )

    parsed = urllib.parse.urlsplit(ctx.options.api_url)
    host = parsed.hostname or "localhost"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection(
            (host, port), timeout=min(ctx.options.timeout, 3.0)
        ):
            pass
        checks.append(
            _doctor_check("API server", "ok", f"Reachable at {ctx.options.api_url}.")
        )
    except OSError as exc:
        checks.append(
            _doctor_check(
                "API server",
                "failure",
                f"Cannot connect to {host}:{port}: {exc}",
                "Open GoodLinks Settings → API and enable the API server.",
            )
        )

    credential: Credential | None = None
    try:
        credential = ctx.credential()
        checks.append(
            _doctor_check(
                "Credential",
                "ok",
                f"Token source: {credential.source}; value redacted.",
            )
        )
    except CLIError:
        checks.append(
            _doctor_check(
                "Credential",
                "failure",
                "No API token is available.",
                "Copy the token in GoodLinks Settings → API, then run `pbpaste | goodlinksctl setup --stdin`.",
            )
        )
    if credential is not None:
        try:
            api = ctx.api_factory(
                credential.token,
                base_url=ctx.options.api_url,
                timeout=ctx.options.timeout,
            )
            payload = api.links([("limit", 1), ("offset", 0)])
            if not isinstance(payload, dict) or "data" not in payload:
                raise APIError(
                    "invalid_response",
                    "Authenticated request returned an unexpected payload.",
                )
            checks.append(
                _doctor_check(
                    "Authentication", "ok", "Authenticated GoodLinks request succeeded."
                )
            )
        except CLIError as exc:
            checks.append(
                _doctor_check(
                    "Authentication",
                    "failure",
                    f"{exc.code}: {exc.message}",
                    "Run `goodlinksctl setup --stdin` with the current GoodLinks API token.",
                )
            )

    executable = shutil.which("goodlinksctl")
    if executable:
        environment = os.environ.copy()
        environment.pop("GOODLINKSCTL_LIB_DIR", None)
        try:
            installed_process = subprocess.run(
                [executable, "version"],
                text=True,
                capture_output=True,
                check=False,
                timeout=3,
                env=environment,
            )
            expected_version = f"GoodLinksCTL {__version__}\n"
            installed_ok = (
                installed_process.returncode == 0
                and installed_process.stdout == expected_version
                and not installed_process.stderr
            )
            detail = (
                f"Resolved to {executable}; installed version {__version__} verified."
                if installed_ok
                else f"Resolved to {executable}, but its version check failed."
            )
        except (OSError, subprocess.TimeoutExpired):
            installed_ok = False
            detail = f"Resolved to {executable}, but it could not be executed."
        checks.append(
            _doctor_check(
                "Installed CLI",
                "ok" if installed_ok else "failure",
                detail,
                None
                if installed_ok
                else "Reinstall from GitHub with `uv tool install --force git+https://github.com/viticci/GoodLinksCTL.git`.",
            )
        )
    else:
        checks.append(
            _doctor_check(
                "Installed CLI",
                "warning",
                "goodlinksctl is not currently resolvable through PATH.",
                "Install from GitHub with `uv tool install git+https://github.com/viticci/GoodLinksCTL.git`.",
            )
        )

    completion_paths = {
        "bash": Path.home() / ".local/share/bash-completion/completions/goodlinksctl",
        "fish": Path.home()
        / ".local/share/fish/vendor_completions.d/goodlinksctl.fish",
        "zsh": Path.home() / ".local/share/zsh/site-functions/_goodlinksctl",
    }
    installed_completions = sorted(
        name for name, path in completion_paths.items() if path.exists()
    )
    checks.append(
        _doctor_check(
            "Completions",
            "ok",
            f"Installed for {', '.join(installed_completions)}."
            if installed_completions
            else "Not installed (optional for GitHub tool installs).",
        )
    )

    failures = sum(item["status"] == "failure" for item in checks)
    warnings = sum(item["status"] == "warning" for item in checks)
    payload = {
        "checks": checks,
        "context": {
            "apiURL": ctx.options.api_url,
            "cliVersion": __version__,
            "platform": sys.platform,
        },
        "failures": failures,
        "ok": failures == 0,
        "warnings": warnings,
    }
    return Result(payload, "doctor", int(ExitCode.CONNECTION) if failures else 0)


def handle_completions(_: Context, args: argparse.Namespace, __: Parser) -> Result:
    return Result(raw=GENERATORS[args.shell](), kind="raw")


def handle_schema(_: Context, args: argparse.Namespace, __: Parser) -> Result:
    data = SCHEMAS if args.name == "all" else SCHEMAS[args.name]
    return Result(data)


def _subparser_for(
    root: argparse.ArgumentParser, path: Sequence[str]
) -> argparse.ArgumentParser:
    current = root
    for component in path:
        subparsers = next(
            (
                action
                for action in current._actions
                if isinstance(action, argparse._SubParsersAction)
            ),
            None,
        )
        if subparsers is None or component not in subparsers.choices:
            candidates = sorted(subparsers.choices) if subparsers is not None else []
            suggestion = difflib.get_close_matches(
                component, candidates, n=1, cutoff=0.5
            )
            details: dict[str, Any] = {"path": list(path), "value": component}
            if suggestion:
                details["suggestion"] = suggestion[0]
            raise UsageError(
                "unknown_help_path",
                f"Unknown help path component `{component}`.",
                **details,
            )
        current = subparsers.choices[component]
    return current


def handle_help(ctx: Context, args: argparse.Namespace, root: Parser) -> Result:
    target = _subparser_for(root, args.path)
    target.print_help(ctx.stdout)
    return Result(kind="none")


def handle_version(_: Context, __: argparse.Namespace, ___: Parser) -> Result:
    return Result(raw=f"GoodLinksCTL {__version__}\n", kind="raw")


HANDLERS: dict[str, Callable[[Context, argparse.Namespace, Parser], Result]] = {
    "auth_delete": handle_auth_delete,
    "auth_status": handle_auth_status,
    "completions": handle_completions,
    "doctor": handle_doctor,
    "help": handle_help,
    "highlights_export": handle_highlights_export,
    "highlights_list": handle_highlights_list,
    "highlights_update": handle_highlights_update,
    "links_add": handle_links_add,
    "links_content": handle_links_content,
    "links_current": handle_links_current,
    "links_delete": handle_links_delete,
    "links_get": handle_links_get,
    "links_list": handle_links_list,
    "links_update": handle_links_update,
    "lists_list": handle_lists_list,
    "lists_query": handle_lists_query,
    "schema": handle_schema,
    "setup": handle_setup,
    "tags_list": handle_tags_list,
    "version": handle_version,
}


def _emit_batch_human(payload: dict[str, Any]) -> str:
    rows = []
    for item in payload["results"]:
        target = item.get("target", item.get("input", ""))
        if isinstance(target, (dict, list, tuple)):
            target_text = json.dumps(target, ensure_ascii=False, sort_keys=True)
        else:
            target_text = str(target)
        if item["ok"]:
            data = item.get("data")
            detail = (
                data.get("title") or data.get("id") or "ok"
                if isinstance(data, dict)
                else "ok"
            )
            rows.append(["ok", target_text, detail])
        else:
            error = item["error"]
            rows.append(["error", target_text, f"{error['code']}: {error['message']}"])
    summary = payload["summary"]
    return (
        table(["STATUS", "INPUT", "RESULT"], rows)
        + f"\n\n{summary['succeeded']} succeeded, {summary['failed']} failed."
    )


def _emit_result(ctx: Context, result: Result) -> None:
    if result.kind == "none":
        return
    if result.kind == "raw":
        raw = result.raw or ""
        if getattr(ctx.stdout, "isatty", lambda: False)():
            raw = sanitize_tty_stream(raw)
        ctx.stdout.write(raw)
        return
    if ctx.json:
        ctx.stdout.write(canonical_json(result.data))
        return
    if result.kind == "link":
        ctx.stdout.write(render_links([result.data], ctx.output_format) + "\n")
    elif result.kind == "links-page":
        ctx.stdout.write(render_links(result.data["data"], ctx.output_format) + "\n")
        if "meta" in result.data:
            meta = result.data["meta"]
            ctx.stdout.write(
                f"\nFetched {len(result.data['data'])} links across {meta['pagesFetched']} page(s).\n"
            )
    elif result.kind == "highlight":
        ctx.stdout.write(render_highlights([result.data], ctx.output_format) + "\n")
    elif result.kind == "highlights-page":
        ctx.stdout.write(
            render_highlights(result.data["data"], ctx.output_format) + "\n"
        )
        if "meta" in result.data:
            meta = result.data["meta"]
            ctx.stdout.write(
                f"\nFetched {len(result.data['data'])} highlights across {meta['pagesFetched']} page(s).\n"
            )
    elif result.kind == "lists":
        ctx.stdout.write(render_lists(result.data, ctx.output_format) + "\n")
    elif result.kind == "tags":
        ctx.stdout.write(render_tags(result.data, ctx.output_format) + "\n")
    elif result.kind == "batch":
        ctx.stdout.write(_emit_batch_human(result.data) + "\n")
    elif result.kind == "doctor":
        rows = [
            [item["status"], item["name"], item["detail"]]
            for item in result.data["checks"]
        ]
        ctx.stdout.write(table(["STATUS", "CHECK", "DETAIL"], rows) + "\n")
        ctx.stdout.write(
            f"\n{result.data['failures']} failure(s), {result.data['warnings']} warning(s).\n"
        )
    elif result.kind == "delete":
        rows = []
        for item in result.data.get("preflight", []):
            if item["ok"]:
                rows.append(
                    [
                        "ready",
                        item["id"],
                        item.get("title")
                        or ("duplicate" if item.get("duplicate") else ""),
                    ]
                )
            else:
                rows.append(["error", item["id"], item["error"]["message"]])
        ctx.stdout.write(table(["STATUS", "ID", "DETAIL"], rows) + "\n")
        if result.data.get("dryRun"):
            ctx.stdout.write("\nDry run: nothing was deleted.\n")
        elif result.data.get("deleted"):
            ctx.stdout.write(
                f"\nMoved {len(result.data['deleted'])} link(s) to GoodLinks trash.\n"
            )
        elif result.data.get("reason"):
            ctx.stdout.write(f"\n{result.data['reason']}\n")
    elif result.kind == "saved":
        ctx.stdout.write(
            f"Saved {result.data['bytes']} bytes to {sanitize_terminal(result.data['path'])}\n"
        )
    elif result.kind == "message":
        ctx.stdout.write(str(result.data.get("message", "OK")) + "\n")
    else:
        ctx.stdout.write(
            canonical_json(result.data)
            if isinstance(result.data, (dict, list))
            else f"{result.data}\n"
        )


def _default_view(ctx: Context) -> Result:
    page = collect_pages(
        lambda limit, offset: ctx.api().links(
            [("sort", "newestSaved"), ("limit", limit), ("offset", offset)]
        ),
        limit=5,
        offset=0,
        all_pages=False,
    )
    return Result(page.as_dict(include_meta=False), "links-page")


def run(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    api_factory: Callable[..., GoodLinksAPI] = GoodLinksAPI,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    options: GlobalOptions | None = None
    json_requested = (
        "--json" in argv
        or any(value == "--output-format=json" for value in argv)
        or any(
            argv[index] == "--output-format"
            and index + 1 < len(argv)
            and argv[index + 1] == "json"
            for index in range(len(argv))
        )
    )
    try:
        clean_argv, options = _extract_global_options(argv)
        ctx = Context(options, stdin, stdout, stderr, api_factory)
        parser = build_parser()
        if options.version:
            stdout.write(f"GoodLinksCTL {__version__}\n")
            return 0
        if not clean_argv:
            if not ctx.json:
                stdout.write(
                    splash(
                        color=color_enabled(no_color=options.no_color, stream=stdout)
                    )
                    + f"\n\nGoodLinksCTL {__version__} · Recent links\n\n"
                )
            result = _default_view(ctx)
            _emit_result(ctx, result)
            return result.exit_code
        _suggest_spelling(clean_argv)
        args = parser.parse_args(clean_argv)
        handler = HANDLERS[args.handler]
        result = handler(ctx, args, parser)
        _emit_result(ctx, result)
        return result.exit_code
    except CLIError as exc:
        json_mode = (
            options is not None and options.output_format == "json"
        ) or json_requested
        if json_mode:
            stderr.write(canonical_json(exc.as_dict()))
        else:
            stderr.write(human_error(exc.code, exc.message, exc.details) + "\n")
        return int(exc.exit_code)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        error = CLIError("interrupted", "Operation interrupted.", ExitCode.IO)
        if (options is not None and options.output_format == "json") or json_requested:
            stderr.write(canonical_json(error.as_dict()))
        else:
            stderr.write(human_error(error.code, error.message, {}) + "\n")
        return int(error.exit_code)


def entrypoint() -> None:
    raise SystemExit(run())

#!/usr/bin/env python3
"""Opt-in live GoodLinksCTL verification with guarded scratch mutations."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class CLI:
    executable: str

    def call(
        self, *args: str, allow_failure: bool = False
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [self.executable, "--json", *args],
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode and not allow_failure:
            raise RuntimeError(
                f"command failed ({result.returncode}): {self.executable} {' '.join(args)}\n{result.stderr}"
            )
        return result

    def json(self, *args: str) -> Any:
        result = self.call(*args)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"command did not return JSON: {' '.join(args)}"
            ) from exc


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def read_only_suite(cli: CLI, expected_links: int) -> dict[str, Any]:
    page = cli.json("links", "list", "--limit", "37", "--all-pages")
    links = page["data"]
    require(
        len(links) == expected_links,
        f"expected {expected_links} links, found {len(links)}",
    )
    ids = [item["id"] for item in links]
    require(
        len(set(ids)) == expected_links, "full pagination returned duplicate link IDs"
    )
    require(page["hasMore"] is False, "full pagination did not terminate")

    addressed = cli.json("links", "get", *ids)
    require(
        addressed["summary"]["failed"] == 0,
        "one or more links could not be addressed by ID",
    )
    require(
        addressed["summary"]["succeeded"] == expected_links,
        "ID batch did not address every link",
    )
    by_url = cli.json("links", "get", "--url", links[0]["url"])
    require(
        by_url["id"] == links[0]["id"], "get-by-URL did not return the expected link"
    )

    for sort in (
        "newestSaved",
        "oldestSaved",
        "newestRead",
        "oldestRead",
        "shortest",
        "longest",
        "titleA",
        "titleZ",
    ):
        cli.json("links", "list", "--sort", sort, "--limit", "3")
    for field in ("starred", "read", "tagged", "highlighted"):
        for value in ("true", "false"):
            cli.json("links", "list", f"--{field}", value, "--limit", "3")
    cli.json("links", "list", "--search", "http", "--limit", "3")
    cli.json(
        "links",
        "list",
        "--word-count-min",
        "0",
        "--word-count-max",
        "1000000",
        "--limit",
        "3",
    )
    cli.json(
        "links",
        "list",
        "--added-after",
        "1970-01-01T00:00:00Z",
        "--added-before",
        "2100-01-01T00:00:00Z",
        "--limit",
        "3",
    )
    cli.json(
        "links",
        "list",
        "--read-after",
        "1970-01-01T00:00:00Z",
        "--read-before",
        "2100-01-01T00:00:00Z",
        "--limit",
        "3",
    )

    visible_lists = cli.json("lists", "list")
    list_ids = [item["id"] for item in visible_lists]
    require(
        set(list_ids)
        == {"unread", "read", "starred", "untagged", "highlighted", "all"},
        "unexpected visible main-list IDs",
    )
    for list_id in list_ids:
        command = ["lists", "query", list_id, "--limit", "11", "--all-pages"]
        if list_id in {"starred", "untagged", "highlighted"}:
            command.append("--include-read")
        cli.json(*command)

    tags = cli.json("tags", "list")
    if tags:
        repeated = ["links", "list", "--limit", "3"]
        for tag in tags[:2]:
            repeated.extend(["--tag", tag])
        cli.json(*repeated)
        cli.json("lists", "query", "all", "--tag", tags[0], "--limit", "3")

    highlights_page = cli.json("highlights", "list", "--limit", "17", "--all-pages")
    highlights = highlights_page["data"]
    for sort in ("newest", "oldest", "linkID", "content", "note"):
        cli.json("highlights", "list", "--sort", sort, "--limit", "3")
    if highlights:
        sample = highlights[0]
        cli.json("highlights", "list", "--link-id", sample["linkID"], "--limit", "3")
        cli.json(
            "highlights", "list", "--query", sample["content"][:12], "--limit", "3"
        )
        cli.json(
            "highlights", "list", "--content", sample["content"][:12], "--limit", "3"
        )
        if sample.get("note"):
            cli.json(
                "highlights", "list", "--note", sample["note"][:12], "--limit", "3"
            )
        cli.json(
            "highlights",
            "list",
            "--created-after",
            "1970-01-01T00:00:00Z",
            "--created-before",
            "2100-01-01T00:00:00Z",
            "--limit",
            "3",
        )

    content_lengths: dict[str, int] = {}
    content_id: str | None = None
    for link in links:
        probe = cli.call(
            "links",
            "content",
            link["id"],
            "--format",
            "html",
            "--no-auto-download",
            allow_failure=True,
        )
        if probe.returncode == 0:
            content_id = link["id"]
            payload = json.loads(probe.stdout)
            content_lengths["html"] = len(payload["content"].encode("utf-8"))
            break
    require(
        content_id is not None,
        "no cached article content was available for format verification",
    )
    assert content_id is not None
    for format_name in ("plaintext", "markdown"):
        payload = cli.json(
            "links",
            "content",
            content_id,
            "--format",
            format_name,
            "--no-auto-download",
        )
        content_lengths[format_name] = len(payload["content"].encode("utf-8"))
        require(
            content_lengths[format_name] > 0, f"{format_name} content export was empty"
        )

    unread = cli.json("links", "list", "--read", "false", "--limit", "1000")["data"]
    migration_shape = sum(not item.get("highlighted", False) for item in unread)
    current = cli.call("links", "current", allow_failure=True)
    require(current.returncode in {0, 5}, "current returned an unexpected exit code")
    return {
        "addressedByID": addressed["summary"]["succeeded"],
        "cachedContentBytes": content_lengths,
        "current": "selected" if current.returncode == 0 else "not-selected",
        "highlightCount": len(highlights),
        "linkCount": len(links),
        "migrationShapeCount": migration_shape,
        "paginationPages": page["meta"]["pagesFetched"],
        "tagCount": len(tags),
    }


def mutation_suite(
    cli: CLI, expected_links: int, interactive_highlight: bool
) -> dict[str, Any]:
    baseline_links = cli.json("links", "list", "--limit", "37", "--all-pages")["data"]
    baseline_ids = {item["id"] for item in baseline_links}
    require(
        len(baseline_ids) == expected_links, "mutation suite baseline count changed"
    )
    baseline_tags = set(cli.json("tags", "list"))
    baseline_highlights = {
        item["id"]
        for item in cli.json("highlights", "list", "--limit", "19", "--all-pages")[
            "data"
        ]
    }
    nonce = uuid.uuid4().hex
    title = f"[GoodLinksCTL Scratch] {nonce}"
    updated_title = f"[GoodLinksCTL Scratch Updated] {nonce}"
    scratch_tag = f"goodlinksctl/scratch/{nonce}"
    second_tag = f"goodlinksctl/scratch-extra/{nonce}"
    urls = [
        f"https://example.com/?goodlinksctl-scratch={nonce}",
        f"https://example.org/?goodlinksctl-scratch={nonce}",
    ]
    fixture_ids: list[str] = []
    highlight_verified = False
    note_filter_indexed: bool | None = None
    cleanup_verified = False
    try:
        first = cli.json(
            "links",
            "add",
            urls[0],
            "--title",
            title,
            "--summary",
            "Disposable GoodLinksCTL live-smoke fixture.",
            "--tag",
            scratch_tag,
            "--unread",
            "--unstarred",
        )
        require(
            first["id"] not in baseline_ids,
            "unique scratch URL unexpectedly resolved to an existing link",
        )
        fixture_ids.append(first["id"])
        upsert = cli.json("links", "upsert", urls[0], "--title", title)
        require(upsert["id"] == first["id"], "upsert did not preserve the fixture ID")
        by_url = cli.json("links", "get", "--url", urls[0])
        require(
            by_url["id"] == first["id"], "scratch fixture could not be addressed by URL"
        )

        updated = cli.json(
            "links",
            "update",
            first["id"],
            "--title",
            updated_title,
            "--summary",
            "Disposable fixture after PATCH verification.",
            "--read",
            "--starred",
            "--add-tag",
            second_tag,
        )
        require(
            updated["title"] == updated_title
            and updated["starred"]
            and updated["readAt"],
            "link field update did not persist",
        )
        require(
            second_tag in (updated.get("tags") or []),
            "addedTags update did not persist",
        )
        removed = cli.json("links", "update", first["id"], "--remove-tag", second_tag)
        require(
            second_tag not in (removed.get("tags") or []),
            "removedTags update did not persist",
        )
        replaced = cli.json(
            "links", "update", first["id"], "--tag", scratch_tag, "--tag", second_tag
        )
        require(
            set(replaced.get("tags") or []) == {scratch_tag, second_tag},
            "tags replacement did not persist",
        )
        cleared = cli.json("links", "update", first["id"], "--clear-tags")
        require(
            not (cleared.get("tags") or []),
            "empty tags replacement did not clear fixture tags",
        )

        second = cli.json(
            "links",
            "add",
            urls[1],
            "--title",
            f"{title} bulk-delete peer",
            "--tag",
            scratch_tag,
        )
        require(
            second["id"] not in baseline_ids,
            "second scratch URL unexpectedly resolved to an existing link",
        )
        fixture_ids.append(second["id"])

        for format_name in ("html", "plaintext", "markdown"):
            payload = cli.json("links", "content", first["id"], "--format", format_name)
            require(
                payload["contentType"].startswith("text/"),
                f"scratch {format_name} response was not text",
            )

        if interactive_highlight:
            print(
                canonical_pause_message(
                    title=updated_title, link_id=first["id"], url=urls[0]
                ),
                flush=True,
            )
            input()
            current = cli.json("links", "current")
            require(
                current["id"] == first["id"],
                "GoodLinks current link is not the scratch fixture",
            )
            scratch_highlights = cli.json(
                "highlights", "list", "--link-id", first["id"], "--limit", "1000"
            )["data"]
            require(
                scratch_highlights, "no highlight was created on the scratch fixture"
            )
            for item in scratch_highlights:
                require(
                    item["id"] not in baseline_highlights,
                    "scratch query returned a pre-existing highlight",
                )
            highlight_id = scratch_highlights[0]["id"]
            note = f"GoodLinksCTL scratch note {nonce}"
            patched = cli.json("highlights", "update", highlight_id, "--note", note)
            require(patched["note"] == note, "highlight note update did not persist")
            search_matched = False
            for _ in range(20):
                searched = cli.json(
                    "highlights",
                    "list",
                    "--link-id",
                    first["id"],
                    "--note",
                    note,
                    "--limit",
                    "20",
                )
                if any(item["id"] == highlight_id for item in searched["data"]):
                    search_matched = True
                    break
                time.sleep(0.25)
            note_filter_indexed = search_matched
            refreshed = cli.json(
                "highlights", "list", "--link-id", first["id"], "--limit", "20"
            )["data"]
            require(
                any(
                    item["id"] == highlight_id and item.get("note") == note
                    for item in refreshed
                ),
                "highlight note update was not visible in a fresh collection read",
            )
            for filter_option in ("--query", "--content"):
                content_search = cli.json(
                    "highlights",
                    "list",
                    "--link-id",
                    first["id"],
                    filter_option,
                    "documentation",
                    "--limit",
                    "20",
                )["data"]
                require(
                    any(item["id"] == highlight_id for item in content_search),
                    f"scratch highlight was not searchable with {filter_option}",
                )
            require(
                patched["id"] == highlight_id,
                "highlight update returned an unexpected ID",
            )
            export = cli.json("highlights", "export", first["id"])
            require(export["content"], "highlight export was empty")
            cleared_note = cli.json(
                "highlights", "update", highlight_id, "--clear-note"
            )
            require(
                cleared_note.get("note") in {None, ""},
                "highlight clear-note did not persist",
            )
            highlight_verified = True
    finally:
        safe_ids = [item for item in fixture_ids if item not in baseline_ids]
        if safe_ids:
            cleanup = cli.call(
                "links", "delete", *safe_ids, "--yes", allow_failure=True
            )
            if cleanup.returncode != 0:
                print(cleanup.stderr, file=sys.stderr)
                raise RuntimeError("scratch cleanup failed")
        final_links = cli.json("links", "list", "--limit", "37", "--all-pages")["data"]
        final_ids = {item["id"] for item in final_links}
        final_tags = set(cli.json("tags", "list"))
        final_highlights = {
            item["id"]
            for item in cli.json("highlights", "list", "--limit", "19", "--all-pages")[
                "data"
            ]
        }
        cleanup_verified = (
            final_ids == baseline_ids
            and final_tags == baseline_tags
            and final_highlights == baseline_highlights
        )
        require(
            cleanup_verified,
            "post-cleanup library, tag, or highlight IDs differ from baseline",
        )
    return {
        "cleanupVerified": cleanup_verified,
        "fixturesCreated": len(fixture_ids),
        "highlightMutationVerified": highlight_verified,
        "noteFilterIndexedAfterPatch": note_filter_indexed,
        "linkMutationsVerified": True,
    }


def canonical_pause_message(*, title: str, link_id: str, url: str) -> str:
    return (
        "PAUSED_FOR_SCRATCH_HIGHLIGHT\n"
        f"title={title}\n"
        f"id={link_id}\n"
        f"url={url}\n"
        "Select this scratch link in GoodLinks, create one highlight, then press Return here."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cli", default="goodlinksctl", help="Installed CLI path to verify."
    )
    parser.add_argument(
        "--expected-links",
        type=int,
        default=194,
        help="Required baseline library count.",
    )
    parser.add_argument(
        "--mutations",
        action="store_true",
        help="Create, verify, and clean scratch fixtures.",
    )
    parser.add_argument(
        "--interactive-highlight",
        action="store_true",
        help="Pause for a scratch highlight, then verify highlight update/export.",
    )
    args = parser.parse_args()
    if args.interactive_highlight and not args.mutations:
        parser.error("--interactive-highlight requires --mutations")
    cli = CLI(args.cli)
    report: dict[str, Any] = {"readOnly": read_only_suite(cli, args.expected_links)}
    if args.mutations:
        report["mutations"] = mutation_suite(
            cli, args.expected_links, args.interactive_highlight
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

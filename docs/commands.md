# Command reference

GoodLinksCTL follows this shape:

```text
goodlinksctl [GLOBAL OPTIONS] COMMAND [ACTION] [OPTIONS]
```

Global options may appear before or after the command, up to a literal `--` separator. Run `goodlinksctl help PATH...` or append `--help` for the live parser help.

## Global options

| Option | Meaning |
| --- | --- |
| `--api-url URL` | API base URL. Default: `http://localhost:9428/api/v1`. Environment: `GOODLINKS_API_URL`. A host URL with no path gains `/api/v1`. Plain HTTP is limited to loopback hosts; remote origins require HTTPS. |
| `--timeout SECONDS` | Positive HTTP timeout. Default: `15`. Environment: `GOODLINKS_TIMEOUT`. |
| `--output-format table\|plain\|json` | Select explicit output. The implicit default is table on a TTY and plain when redirected. |
| `--json` | Alias for `--output-format json`. |
| `--no-color` | Disable 24-bit ANSI color. |
| `--token-stdin` | Read a one-shot API token from stdin without storing it. |
| `--version` | Print the version and exit. |
| `-h`, `--help` | Show parser help. |

Credential precedence is `--token-stdin`, `GOODLINKS_TOKEN`, then macOS Keychain. `--token-stdin` cannot be combined with `--stdin` or `--stdin-jsonl` on a data command because both need the same stream.

## No argument

```sh
goodlinksctl
goodlinksctl --json
```

The human view prints the GoodLinks logo, CLI name and five newest saved links. JSON mode emits only the collection object, without splash text.

## Shared collection options

`links list`, `lists query`, and `highlights list` use offset pagination:

| Option | Meaning |
| --- | --- |
| `--limit N` | API page size, 1 through 1000. Default: 20. |
| `--offset N` | Nonnegative starting offset. Default: 0. |
| `--all-pages` | Fetch successive pages until `hasMore` is false, up to 100,000 items by default. |
| `--max-items N` | Set a lower item ceiling for an all-pages run. Maximum: 100,000. |

Without `--all-pages`, exactly one API page is fetched. With it, JSON adds `meta.pageSize`, `meta.pagesFetched`, and `meta.startOffset`. If an item ceiling stops collection early, `hasMore` can remain true.

## `links`

### `links list` / `links search`

```sh
goodlinksctl links list [FILTERS] [PAGINATION]
```

Searches the whole library. `links search` is an exact alias.

| Option | Meaning |
| --- | --- |
| `--search TEXT` | Search title, summary, content, URL, and author. |
| `--tag TAG` | Filter by tag. Repeat values use the API's OR behavior. |
| `--starred BOOL` | Filter starred state. |
| `--read BOOL` | Filter read state. |
| `--tagged BOOL` | Filter whether a link has tags. |
| `--highlighted BOOL` | Filter whether a link has highlights. |
| `--word-count-min N` | Minimum nonnegative article word count. |
| `--word-count-max N` | Maximum nonnegative article word count. |
| `--added-after TIME` | Added after an ISO-8601 timestamp. |
| `--added-before TIME` | Added before an ISO-8601 timestamp. |
| `--read-after TIME` | Read after an ISO-8601 timestamp. |
| `--read-before TIME` | Read before an ISO-8601 timestamp. |
| `--sort ORDER` | `newestSaved`, `oldestSaved`, `newestRead`, `oldestRead`, `shortest`, `longest`, `titleA`, or `titleZ`. Default: `newestSaved`. |

Boolean filter values accept `true`, `false`, `1`, `0`, `yes`, or `no`, case-insensitively.

```sh
goodlinksctl --json links list \
  --search shortcuts \
  --tag apple \
  --tag automation \
  --read false \
  --all-pages
```

### `links get`

```sh
goodlinksctl links get [ID ...] [--url URL ...] [--stdin]
```

Gets exact links by path ID or saved URL. `--url` is repeatable. `--stdin` reads newline-delimited IDs; blank lines are ignored.

A single command-line target returns a link object. Multiple targets, or any stdin mode, return a batch envelope with an entry for each target and exit 7 if any lookup fails.

```sh
goodlinksctl links get LINK_ID
goodlinksctl links get --url 'https://example.com/article'
printf '%s\n' LINK_ID_1 LINK_ID_2 | goodlinksctl --json links get --stdin
```

### `links current`

```sh
goodlinksctl links current
```

Returns the link currently selected in the GoodLinks app. Selection semantics belong to GoodLinks.

### `links add` / `links upsert`

```sh
goodlinksctl links add [URL] [FIELDS]
goodlinksctl links add --stdin [FIELDS]
goodlinksctl links add --stdin-jsonl
```

Posts a link. GoodLinks upserts an existing URL according to the official API contract. `links upsert` is an exact alias.

| Option | Meaning |
| --- | --- |
| `--stdin` | Read newline-delimited URLs and apply shared command-line fields. |
| `--stdin-jsonl` | Read one complete add object per nonblank line. |
| `--title TEXT` | Title, at most 200 characters. |
| `--summary TEXT` | Summary, at most 400 characters. |
| `--tag TAG` | Tag to set; repeat for multiple tags. |
| `--read` / `--unread` | Set initial read state. |
| `--starred` / `--unstarred` | Set initial starred state. |
| `--added-at TIME` | ISO-8601 create time. GoodLinks ignores it when the URL is an upsert. |

JSONL accepts only these keys:

```json
{"url":"https://example.com","title":"Example","summary":"Optional","tags":["research"],"read":false,"starred":true,"addedAt":"2025-01-15T09:00:00Z"}
```

`url` is required and must be an absolute HTTP or HTTPS URL. `tags` must be an array of nonempty strings, each no longer than 100 characters. Shared command-line fields do not merge into JSONL objects.

### `links update`

```sh
goodlinksctl links update ID [ID ...] FIELDS
goodlinksctl links update --stdin FIELDS
goodlinksctl links update --stdin-jsonl
```

Patches one or more links independently.

| Option | Meaning |
| --- | --- |
| `--stdin` | Read newline-delimited IDs and apply shared fields. |
| `--stdin-jsonl` | Read one complete `{id,...fields}` object per nonblank line. |
| `--title TEXT` | Replacement title, at most 200 characters. |
| `--summary TEXT` | Replacement summary, at most 400 characters. |
| `--read` / `--unread` | Set read state. |
| `--starred` / `--unstarred` | Set starred state. |
| `--add-tag TAG` | Add a tag; repeat as needed. |
| `--remove-tag TAG` | Remove a tag; repeat as needed. |
| `--tag TAG` | Replace the full tag array; repeat for multiple replacement tags. |
| `--clear-tags` | Replace the full tag array with `[]`. |

`--tag` and `--clear-tags` are mutually exclusive. At least one field is required.

JSONL requires a nonempty string `id` and accepts only `title`, `summary`, `starred`, `read`, `addedTags`, `removedTags`, and `tags`. `tags` is the server's full replacement field and takes precedence over additive/removal arrays according to GoodLinks.

```json
{"id":"LINK_ID","starred":true,"addedTags":["favorite"]}
```

An explicit single ID returns one link. Multiple IDs and stdin modes return a batch envelope and exit 7 if any patch fails.

### `links delete`

```sh
goodlinksctl links delete ID [ID ...] [--stdin] (--dry-run | --yes) [--allow-partial]
```

Moves links to GoodLinks trash through the official bulk delete endpoint. Every distinct ID is fetched before deletion.

| Option | Meaning |
| --- | --- |
| `--stdin` | Read additional newline-delimited IDs. |
| `--dry-run` | Print the exact preflight plan and delete nothing. |
| `--yes` | Confirm deletion. Required when `--dry-run` is absent. |
| `--allow-partial` | If preflight has failures, delete only IDs that passed and exit 7. |

Without `--allow-partial`, any preflight failure prevents the full delete. A dry run with any failed ID also exits 7.

### `links content`

```sh
goodlinksctl links content ID [--format FORMAT] [--auto-download | --no-auto-download] [--save PATH] [--force]
```

Exports downloaded article content.

| Option | Meaning |
| --- | --- |
| `--format html\|plaintext\|markdown` | Server content format. Default: `html`. |
| `--auto-download` / `--no-auto-download` | Allow or prevent GoodLinks from downloading uncached content. Default: enabled. |
| `--save PATH` | Write to a UTF-8 file instead of stdout. |
| `--force` | Permit overwriting the save path. |

In JSON mode without `--save`, content is wrapped with `content`, `contentType`, `format`, and `id`. Human modes emit raw content.

## `lists`

### `lists list`

```sh
goodlinksctl lists list
```

Returns every visible list from `GET /lists`. GoodLinksCTL does not invent list mutations.

### `lists query`

```sh
goodlinksctl lists query LIST [OPTIONS] [PAGINATION]
```

`LIST` must be `unread`, `read`, `starred`, `untagged`, `highlighted`, or `all`.

| Option | Meaning |
| --- | --- |
| `--search TEXT` | Search title, summary, content, URL, and author. |
| `--tag TAG` | Filter by tag; repeat for OR behavior. |
| `--include-read` / `--no-include-read` | Include read links where GoodLinks supports it. Default: false. |

The shared pagination options apply.

## `tags`

### `tags list`

```sh
goodlinksctl tags list
```

Returns tags currently attached to at least one link. The official API exposes no tag mutation endpoint; tags change through link add/update.

## `highlights`

### `highlights list` / `highlights search`

```sh
goodlinksctl highlights list [FILTERS] [PAGINATION]
```

`highlights search` is an exact alias.

| Option | Meaning |
| --- | --- |
| `--query TEXT`, `-q TEXT` | Search highlight content and notes. |
| `--link-id ID` | Filter by exact parent link ID. |
| `--content TEXT` | Filter content containing text. |
| `--note TEXT` | Filter notes containing text. |
| `--created-after TIME` | Created after an ISO-8601 timestamp. |
| `--created-before TIME` | Created before an ISO-8601 timestamp. |
| `--sort ORDER` | `newest`, `oldest`, `linkID`, `content`, or `note`. Default: `newest`. |

### `highlights update`

```sh
goodlinksctl highlights update ID [ID ...] (--note TEXT | --clear-note)
goodlinksctl highlights update --stdin (--note TEXT | --clear-note)
goodlinksctl highlights update --stdin-jsonl
```

The only documented mutable highlight field is `note`.

| Option | Meaning |
| --- | --- |
| `--stdin` | Read newline-delimited IDs and apply the shared note operation. |
| `--stdin-jsonl` | Read one `{id,note}` object per nonblank line. |
| `--note TEXT` | Replacement note. |
| `--clear-note` | Set the note to an empty string. |

JSONL requires exactly string `id` and string `note` fields. Batch behavior matches link updates.

### `highlights export`

```sh
goodlinksctl highlights export LINK_ID [--save PATH] [--force]
```

Returns the server-generated Markdown export using the template configured in GoodLinks. `--save` writes a file; `--force` permits overwrite. JSON without `--save` wraps the export with its content type, format, and parent link ID.

## Authentication and health

### `setup` / `auth set`

```sh
goodlinksctl setup [--stdin]
goodlinksctl auth set [--stdin]
```

These are equivalent. A TTY gets a no-echo prompt; `--stdin` or redirected stdin reads the stream. The command validates the token with an authenticated link request before storing it in macOS Keychain. Global `--token-stdin` is rejected here because it is a one-shot credential option.

### `auth status`

```sh
goodlinksctl auth status [--verify]
```

Reports whether `GOODLINKS_TOKEN` and the Keychain item exist, the active source, and the literal word `redacted`; it never prints the value. `--verify` makes an authenticated request and returns that failure's stable exit code if verification fails.

### `auth delete`

```sh
goodlinksctl auth delete --yes
```

Deletes only GoodLinksCTL's Keychain item. It does not alter `GOODLINKS_TOKEN`.

### `doctor`

```sh
goodlinksctl doctor
goodlinksctl doctor --json
```

Checks that GoodLinks 3.2 or later is installed, plus the Python runtime, Keychain CLI, API socket, credential, authenticated request, installed launcher, and completion snapshots. It is read-only and always redacts the token. Any failure makes doctor exit 4; warnings alone do not.

## Release and discovery commands

### `completions`

```sh
goodlinksctl completions zsh
goodlinksctl completions bash
goodlinksctl completions fish
```

Prints the selected completion script to stdout. The installer deploys committed snapshots generated by these commands.

### `schema`

```sh
goodlinksctl schema batch-result
goodlinksctl schema error
goodlinksctl schema highlight
goodlinksctl schema link
goodlinksctl schema all
```

Prints canonical draft 2020-12 JSON Schema. `all` returns an object keyed by schema name.

### `help`

```sh
goodlinksctl help
goodlinksctl help links delete
```

Shows top-level or nested parser help. Unknown path components return a structured usage error and a suggestion when one is close.

### `version`

```sh
goodlinksctl version
goodlinksctl --version
```

Prints `GoodLinksCTL VERSION`.

## Batch input and result rules

Newline input ignores blank lines. Batch stdin accepts at most 10,000 nonblank items and 16 MiB in total; each physical line is limited to 1 MiB. JSONL requires one JSON object per nonblank line; arrays and scalar lines are rejected before any operation starts.

HTTP success responses are limited to 64 MiB and HTTP error bodies to 1 MiB.

Independent batch operations return:

```json
{
  "ok": false,
  "results": [
    {"input": "...", "ok": true, "data": {}},
    {"input": "...", "ok": false, "error": {"code": "not_found", "exitCode": 5, "message": "..."}}
  ],
  "summary": {"failed": 1, "succeeded": 1, "total": 2}
}
```

The process exits 7 when any item fails, while retaining successful item results.

## Exit codes

| Code | Class |
| ---: | --- |
| 0 | Success |
| 2 | Usage or local validation |
| 3 | Credential missing, invalid, or rejected |
| 4 | API server connection failure |
| 5 | Resource not found |
| 6 | HTTP/API/response failure |
| 7 | Partial batch or preflight failure |
| 8 | Required destructive confirmation missing |
| 9 | Local file I/O or interruption |

With `--json`, structured errors go to stderr and successful data goes to stdout. This separation is safe for pipelines.

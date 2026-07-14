# GoodLinksCTL

GoodLinksCTL is an unofficial, dependency-free macOS command-line client for the
[official GoodLinks local API](https://goodlinks.app/api/). It provides readable
terminal output for people and stable JSON, schemas, batch input, and exit codes
for scripts and agents.

GoodLinksCTL is an independent open-source project. It is not affiliated with,
endorsed by, or supported by GoodLinks or its developer.

The runtime uses only the Python 3.11 standard library. Persistent credentials
live in macOS Keychain; environment and stdin overrides are available for
automation.

## Install

Requirements:

- macOS with GoodLinks 3.2 or later
- the API Server enabled in GoodLinks Settings > API
- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/) for the recommended installation

Install the latest version directly from GitHub:

```sh
uv tool install git+https://github.com/viticci/GoodLinksCTL.git
pbpaste | goodlinksctl setup --stdin
goodlinksctl doctor
```

If `goodlinksctl` is not found, run `uv tool update-shell` once and open a new
terminal.

To install from a checkout instead, including committed zsh, bash, and fish
completion files:

```sh
git clone https://github.com/viticci/GoodLinksCTL.git
cd GoodLinksCTL
./install.sh
```

See the [installation guide](https://github.com/viticci/GoodLinksCTL/blob/main/docs/installation.md)
and [authentication guide](https://github.com/viticci/GoodLinksCTL/blob/main/docs/authentication.md)
for updates, shell completions, custom prefixes, secure one-shot credentials,
and removal.

## Start here

Running with no command shows the logo and the five most recently saved links:

```sh
goodlinksctl
```

Common reads:

```sh
goodlinksctl links list --search shortcuts --tag apple
goodlinksctl --json links list --all-pages --limit 250
goodlinksctl links get LINK_ID
goodlinksctl links get --url 'https://example.com/article'
goodlinksctl lists query unread --all-pages
goodlinksctl highlights list --link-id LINK_ID
```

Mutations and safe batches:

```sh
goodlinksctl links add 'https://example.com' --tag research
goodlinksctl links update LINK_ID --starred --add-tag favorite
printf '%s\n' LINK_ID_1 LINK_ID_2 | goodlinksctl links update --stdin --read
goodlinksctl links delete LINK_ID --dry-run
goodlinksctl links delete LINK_ID --yes
```

Exports:

```sh
goodlinksctl links content LINK_ID --format markdown --save article.md
goodlinksctl highlights export LINK_ID --save highlights.md
```

`search` aliases `links list` and `highlights list`; `upsert` aliases
`links add`.

## Output and automation

The default output is a table on a TTY and plain text when redirected. Select a
mode explicitly with `--output-format table`, `--output-format plain`, or
`--json`. Global options can appear before or after a command.

JSON is pretty-printed UTF-8 with sorted keys and a trailing newline. Collection
responses retain the API's `data` and `hasMore` fields; `--all-pages` adds local
pagination metadata and stops at 100,000 items by default. Errors use a stable
envelope on stderr:

```json
{
  "error": {
    "code": "token_missing",
    "exitCode": 3,
    "message": "No GoodLinks API token is configured. Run `goodlinksctl setup --stdin`."
  },
  "ok": false
}
```

Inspect bundled JSON Schemas without opening the checkout:

```sh
goodlinksctl schema link
goodlinksctl schema highlight
goodlinksctl schema error
goodlinksctl schema batch-result
goodlinksctl schema all
```

## Safety limits

- `links delete` preflights every ID and requires `--yes`; `--dry-run` never
  deletes.
- A failed preflight blocks the entire delete unless `--allow-partial` is
  explicit.
- Batch add, get, update, and highlight update report every item and exit 7 on
  any partial failure.
- Batch stdin accepts at most 10,000 items and 16 MiB in total; each physical
  line is limited to 1 MiB.
- `--all-pages` collects at most 100,000 items by default. Use `--max-items` to
  choose a lower limit.
- HTTP success bodies are limited to 64 MiB and error bodies to 1 MiB.
- `--save` refuses to overwrite a file unless `--force` is present.
- `--token-stdin` cannot share stdin with batch data. Use `GOODLINKS_TOKEN` for
  that case.
- Plain HTTP API URLs are accepted only for loopback hosts. Remote API origins
  require HTTPS.
- The checkout uninstaller preserves the Keychain token unless
  `--purge-credentials` is explicit.

## Reference

- [Complete command reference](https://github.com/viticci/GoodLinksCTL/blob/main/docs/commands.md)
- [API contract and endpoint mapping](https://github.com/viticci/GoodLinksCTL/blob/main/docs/api-contract.md)
- [Authentication and credential precedence](https://github.com/viticci/GoodLinksCTL/blob/main/docs/authentication.md)
- [Architecture](https://github.com/viticci/GoodLinksCTL/blob/main/docs/architecture.md)
- [Installation and removal](https://github.com/viticci/GoodLinksCTL/blob/main/docs/installation.md)
- [Agent skill](https://github.com/viticci/GoodLinksCTL/blob/main/SKILL.md)

Every command has nested help and typo suggestions:

```sh
goodlinksctl help links delete
goodlinksctl links list --help
```

## Development

```sh
make check
```

`make check` compiles the code, checks shell syntax, runs pinned Ruff and mypy
versions through `uvx`, verifies version/help/completion/schema release surfaces,
and runs the standard-library test suite. `make completions` deliberately
refreshes committed snapshots after a command-tree change.

See [CONTRIBUTING.md](https://github.com/viticci/GoodLinksCTL/blob/main/CONTRIBUTING.md)
for the contribution workflow and [SECURITY.md](https://github.com/viticci/GoodLinksCTL/blob/main/SECURITY.md)
for private vulnerability reporting.

## License

GoodLinksCTL is available under the MIT License. See
[LICENSE](https://github.com/viticci/GoodLinksCTL/blob/main/LICENSE).

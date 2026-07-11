# GoodLinksCTL

GoodLinksCTL is a dependency-free macOS CLI for the [official GoodLinks local API](https://goodlinks.app/api/). It gives people a useful no-argument view, readable tables, plain output, and a GoodLinks-inspired RGB splash. Agents get canonical pretty UTF-8 JSON, stable errors, schemas, batch input, and predictable exit codes.

It uses only Python 3.11's standard library. The token stays out of config files: persistent credentials live in macOS Keychain, with environment and stdin overrides for automation.

## Install

Requirements:

- macOS with GoodLinks 3.2 or later
- the API Server enabled in GoodLinks Settings > API
- Python 3.11 or later

From the repository:

```sh
./install.sh
pbpaste | ~/.local/bin/goodlinksctl setup --stdin
~/.local/bin/goodlinksctl doctor
```

The installer puts the launcher in `~/.local/bin`, the Python package in `~/.local/share/goodlinksctl`, and zsh, bash, and fish completion snapshots under `~/.local/share`. It never reads or changes the API token.

Add `~/.local/bin` to `PATH` if necessary:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

See [Installation](docs/installation.md) and [Authentication](docs/authentication.md) for custom prefixes, shell setup, secure one-shot credentials, and removal.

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

`search` aliases `links list` and `highlights list`; `upsert` aliases `links add`.

## People and agents

The default output is a table on a TTY and plain text when redirected. Select a mode explicitly with `--output-format table`, `--output-format plain`, or `--json`. Global options can appear before or after a command.

JSON is pretty-printed UTF-8 with sorted keys and a trailing newline. Collection responses retain the API's `data` and `hasMore` fields; `--all-pages` also adds local pagination metadata. Errors are written to stderr as a stable envelope:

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

## Safety

- `links delete` preflights every ID and requires `--yes`; `--dry-run` never deletes.
- A failed preflight blocks the entire delete unless `--allow-partial` is explicit.
- Batch add, get, update, and highlight update report every item and exit 7 on any partial failure.
- `--save` refuses to overwrite a file unless `--force` is present.
- `--token-stdin` cannot share stdin with batch data. Use `GOODLINKS_TOKEN` for that case.
- The uninstaller preserves the Keychain token unless `--purge-credentials` is explicit.

## Reference

- [Complete command reference](docs/commands.md)
- [API contract and endpoint mapping](docs/api-contract.md)
- [Authentication and credential precedence](docs/authentication.md)
- [Architecture](docs/architecture.md)
- [Installation and removal](docs/installation.md)
- [Agent skill](SKILL.md)

Every command has nested help and typo suggestions:

```sh
goodlinksctl help links delete
goodlinksctl links list --help
```

## Development

```sh
make check
```

`make check` compiles the code, checks shell syntax, runs Ruff and mypy through `uvx`, verifies version/help/completion/schema release surfaces, and runs the full standard-library test suite. The runtime remains dependency-free; development checks require [uv](https://docs.astral.sh/uv/). `make completions` deliberately refreshes committed snapshots after a command-tree change.

The release version appears in `VERSION`, `pyproject.toml`, and `src/goodlinksctl/__init__.py`; keep all three identical.

GoodLinksCTL is private software by Federico Viticci. All rights reserved.

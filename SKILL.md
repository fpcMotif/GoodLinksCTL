---
name: goodlinksctl
description: Read, search, export, and safely mutate Federico's local GoodLinks library through the official GoodLinks API. Use for GoodLinks links, lists, tags, article content, and highlights.
---

# GoodLinksCTL

Use the installed `goodlinksctl` command. It talks only to the local GoodLinks API and requires the GoodLinks app's API Server to be enabled.

## First checks

Run:

```sh
goodlinksctl doctor --json
goodlinksctl auth status --verify --json
```

If no credential is configured, ask Federico to copy the token from GoodLinks Settings > API and pipe it into:

```sh
pbpaste | goodlinksctl setup --stdin
```

Never print the token, put it in a command argument, write it to a file, or include it in logs. Persistent storage belongs in macOS Keychain. For a one-shot call, pass it through stdin with global `--token-stdin`; for a command that also consumes stdin, use `GOODLINKS_TOKEN` instead.

## Agent defaults

- Add `--json` for reads, mutations, doctor, and auth checks.
- Use `--all-pages` when the request covers the whole library. Choose a practical `--limit`, and use `--max-items` only when the user asked for a cap.
- Address existing records by exact IDs returned by GoodLinksCTL. Use `links get --url` when an exact saved URL is the known identifier.
- Repeated `--tag` filters are OR conditions because that is the official API behavior.
- Treat exit 7 as a partial result. Inspect every element in `results` or `preflight`; do not report the batch as successful.
- Use `goodlinksctl schema NAME` when a consumer needs a machine-readable contract.

## Read workflows

Whole library:

```sh
goodlinksctl --json links list --all-pages --limit 250
```

Search and filter:

```sh
goodlinksctl --json links list \
  --search 'shortcuts' \
  --tag apple \
  --read false \
  --sort newestSaved \
  --all-pages
```

Get exact records:

```sh
goodlinksctl --json links get LINK_ID
goodlinksctl --json links get --url 'https://example.com/article'
printf '%s\n' LINK_ID_1 LINK_ID_2 | goodlinksctl --json links get --stdin
```

Lists, tags, and highlights:

```sh
goodlinksctl --json lists list
goodlinksctl --json lists query unread --all-pages
goodlinksctl --json tags list
goodlinksctl --json highlights list --link-id LINK_ID --all-pages
```

Exports go to stdout unless `--save` is provided:

```sh
goodlinksctl links content LINK_ID --format markdown --save article.md
goodlinksctl highlights export LINK_ID --save highlights.md
```

Do not add `--force` unless replacing that exact path is intended.

## Mutation workflows

Create or upsert:

```sh
goodlinksctl --json links add 'https://example.com' --title Example --tag research
```

Batch add accepts newline-delimited URLs with shared flags or JSONL with per-item fields:

```sh
printf '%s\n' 'https://one.example' 'https://two.example' \
  | goodlinksctl --json links add --stdin --tag research

goodlinksctl --json links add --stdin-jsonl < links.jsonl
```

Update only fields the user requested:

```sh
goodlinksctl --json links update LINK_ID --starred --add-tag favorite
goodlinksctl --json links update --stdin-jsonl < updates.jsonl
goodlinksctl --json highlights update HIGHLIGHT_ID --note 'Key idea'
```

For testing, create records with an unmistakable `GoodLinksCTL Scratch` title and a unique URL. Record their IDs, verify each mutation by fetching those IDs, and delete only those IDs.

## Delete protocol

Deletion moves links to GoodLinks trash. Never infer IDs from titles, positions, or stale output.

1. Resolve the exact IDs with a fresh read.
2. Run the identical set through `--dry-run`.
3. Check that every preflight row is the intended link and that `summary.failed` is zero.
4. Run again with `--yes`.
5. Verify the response and that those IDs are no longer addressable.

```sh
goodlinksctl --json links delete LINK_ID --dry-run
goodlinksctl --json links delete LINK_ID --yes
```

Do not use `--allow-partial` unless the user explicitly accepts deleting the valid subset when another ID fails preflight.

## Errors

Stable exit codes:

| Exit | Meaning |
| ---: | --- |
| 0 | Success |
| 2 | Usage or validation error |
| 3 | Missing or rejected credential |
| 4 | API server or connection failure |
| 5 | Resource not found |
| 6 | GoodLinks/API response failure |
| 7 | Partial batch or preflight failure |
| 8 | Destructive confirmation required |
| 9 | Local I/O or interrupted operation |

JSON errors are on stderr as `{ "ok": false, "error": { ... } }`. Preserve stderr and the process exit status; do not turn a nonzero command into success because stdout contains partial data.

Use `goodlinksctl help COMMAND ...` for the live command surface. The full written reference is in `docs/commands.md`.

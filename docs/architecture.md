# Architecture

GoodLinksCTL is a small Python 3.11 application built entirely on the standard library. It has no daemon, database, background task, analytics, or network dependency beyond the GoodLinks API on the configured host.

## Design goals

- Cover every official local API surface without fabricating server behavior.
- Be pleasant at a terminal: useful no-argument output, RGB identity, readable tables, plain pipelines, nested help, and typo suggestions.
- Be deterministic for agents: canonical JSON, schemas, stable exit codes, stderr errors, batch item results, and explicit pagination.
- Keep credentials out of files and command arguments.
- Make destructive operations visibly harder than reads.
- Support an isolated `uv` tool install and an inspectable checkout installation
  under `~/.local`.

## Package map

| Path | Responsibility |
| --- | --- |
| `src/goodlinksctl/cli.py` | Parser, validation, handlers, batch workflows, doctor, rendering dispatch, and process boundary. |
| `src/goodlinksctl/api.py` | URL construction, bearer-authenticated HTTP transport, official endpoint methods, and HTTP error translation. |
| `src/goodlinksctl/auth.py` | Credential validation, precedence, and macOS Keychain persistence. |
| `src/goodlinksctl/pagination.py` | Offset-page validation and safe `hasMore` collection. |
| `src/goodlinksctl/output.py` | Splash, terminal-safe tables/plain output, and human errors. |
| `src/goodlinksctl/jsonutil.py` | Canonical UTF-8 JSON and control-character sanitization. |
| `src/goodlinksctl/errors.py` | Stable error envelope and exit-code taxonomy. |
| `src/goodlinksctl/schemas.py` | In-process draft 2020-12 schemas. |
| `src/goodlinksctl/completion.py` | Completion generators derived from the public command tree. |
| `bin/goodlinksctl` | Thin source-tree/installed launcher. |
| `completions/` | Committed zsh, bash, and fish generator snapshots. |
| `schemas/` | Committed schema snapshots. |
| `install.sh`, `uninstall.sh` | Managed local installation lifecycle. |
| `tests/` | Standard-library unit and integration-style CLI tests. |

The API transport is injected into the CLI context for tests, so parser and handler behavior can be exercised without reading a real token or touching a user's library.

## Request path

```text
argv
  -> global option extraction
  -> argparse command tree and local validation
  -> credential resolver
  -> GoodLinksAPI URL/body encoder
  -> urllib transport
  -> API response or typed CLIError
  -> human renderer or canonical JSON
  -> stdout/stderr plus stable exit status
```

Global option extraction lets `--json`, `--api-url`, `--timeout`, `--no-color`, and `--token-stdin` appear at a useful point in the command. A literal `--` stops extraction and leaves subsequent arguments to the command parser.

## HTTP boundary

`GoodLinksAPI` owns every official endpoint. Path components use percent encoding with no safe characters; query construction preserves order and repeated keys. JSON request bodies use UTF-8 and compact separators. Response rendering never has access to the bearer header.

Plain HTTP is allowed only for loopback hosts; remote origins require HTTPS.
The transport limits successful response bodies to 64 MiB and HTTP error bodies
to 1 MiB before decoding them.

The client distinguishes:

- authentication rejection (exit 3);
- transport unavailability (exit 4);
- resource absence (exit 5);
- other HTTP or malformed response failures (exit 6).

This keeps retry policy and user action clear to a caller.

## Output boundary

TTY output defaults to tables; redirected output defaults to plain text. `--json` always wins when requested. Before human rendering, untrusted server strings are sanitized so control characters cannot manipulate the terminal.

Canonical JSON uses:

- `ensure_ascii=False` for real UTF-8;
- two-space indentation;
- sorted keys;
- one trailing newline.

Structured errors use the same encoding on stderr. Raw article and highlight content remain raw in human modes; JSON wraps raw content so the output stays valid JSON.

## Pagination

GoodLinks supplies offset pages with `data` and `hasMore`. A normal collection command fetches one page. `--all-pages` repeatedly requests the next offset, advancing by the number of returned items rather than assuming a full page. This matters when a server returns fewer than `limit` while still reporting more results.

The collector fails if `hasMore` is true on an empty page, preventing an infinite loop. All-pages collection has a default 100,000-item ceiling. `--max-items` can choose a lower limit without pretending the server is exhausted.

## Batch behavior

Get, add, link update, and highlight update can perform independent operations. Each item produces either `data` or its structured error. The aggregate exits 7 when any item fails, while retaining all successful results.

Batch validation that applies to the complete input, such as malformed JSONL or an unsupported field, happens before API operations. Per-record API failures happen during the batch and are reported per item. Batch stdin is limited to 10,000 items and 16 MiB in total, with a 1 MiB limit per physical line.

Bulk delete is different because the API has one repeated-ID call. The CLI first fetches every distinct target. A failed preflight blocks deletion unless `--allow-partial` is explicit; confirmation remains required independently.

## Credential boundary

The persistent token is one macOS generic-password item. Resolution produces a token and a source label, but renderers see only the label. Setup validates the token against GoodLinks before writing and verifies the Keychain readback with a constant-time comparison.

The installer never imports the auth module, invokes `security`, or migrates credentials. The uninstaller touches the Keychain item only under explicit `--purge-credentials`.

## Checkout installation layout

The optional `install.sh` path uses these managed locations by default:

```text
~/.local/bin/goodlinksctl
~/.local/bin/.goodlinksctl-lib-dir
~/.local/share/goodlinksctl/
~/.local/share/zsh/site-functions/_goodlinksctl
~/.local/share/bash-completion/completions/goodlinksctl
~/.local/share/fish/vendor_completions.d/goodlinksctl.fish
```

The package directory contains `.goodlinksctl-managed`. The installer refuses to replace the destination if that marker is absent. It stages a fresh package, strips bytecode, rotates the prior managed directory, installs the launcher/completions, and executes the installed launcher for version verification.

The launcher resolves libraries in this order:

1. `GOODLINKSCTL_LIB_DIR` for development/debugging;
2. its adjacent `.goodlinksctl-lib-dir` marker;
3. `src` relative to a repository checkout;
4. the default `~/.local/share/goodlinksctl` path.

Failure to locate a package is a local I/O-class exit 9.

## Version and generated surfaces

The release version must match in `VERSION`, `pyproject.toml`, and `src/goodlinksctl/__init__.py`. `make version-check` enforces the runtime pair; release review should include all three.

Completions and schemas are both executable CLI output and committed snapshots. `make completions` refreshes completions. `make completions-check` performs a byte-for-byte generator diff; `make schemas-check` parses and compares schema output semantically, allowing harmless JSON whitespace differences.

## Test boundary

`make check` is the release gate. It covers:

- Python and shell syntax;
- Ruff lint/format checks and mypy type checks through `uvx`;
- version identity;
- help availability for every command path;
- generated completion equality;
- generated schema equality;
- the complete standard-library test suite.

Live API verification is a separate smoke phase because it depends on GoodLinks and a real credential. Live mutation tests require explicit authorization, must use uniquely named scratch records, and must clean up only the IDs created by that run.

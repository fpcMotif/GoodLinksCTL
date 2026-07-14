# Authentication

GoodLinksCTL uses the bearer token shown in GoodLinks Settings > API. The app's API Server must be enabled.

Never paste the token into a command argument, issue, log, README, or plaintext config file.

## Persistent setup

Copy the token in GoodLinks, then run:

```sh
pbpaste | goodlinksctl setup --stdin
```

`goodlinksctl auth set --stdin` is equivalent. The command:

1. reads the token without echoing it;
2. rejects empty values and control characters;
3. makes an authenticated request to the configured API URL;
4. stores the exact token in macOS Keychain only after validation;
5. reads it back and compares it without printing it.

Without `--stdin`, an interactive terminal uses a no-echo prompt. Redirected stdin is read automatically.

The Keychain identity is documented so installation and removal stay auditable:

| Field | Value |
| --- | --- |
| Service | `net.macstories.goodlinksctl.api-token` |
| Account | `default` |
| Label | `GoodLinksCTL API Token` |

GoodLinksCTL talks to Keychain through `/usr/bin/security`. The token is not stored in this repository or under `~/.local`.

## Credential precedence

For an API command, resolution is strict:

1. global `--token-stdin`
2. `GOODLINKS_TOKEN`
3. the GoodLinksCTL Keychain item

The first available source wins.

### One-shot stdin token

```sh
printf '%s' "$TOKEN" | goodlinksctl --token-stdin --json links list --limit 1
```

The value is used only for that process and is not stored. Because stdin carries the credential, this mode cannot be combined with command `--stdin` or `--stdin-jsonl` data.

### Environment override

```sh
GOODLINKS_TOKEN="$TOKEN" goodlinksctl --json links list --limit 1
```

Use the environment when automation already injects a secret or the command needs stdin for batch data. Avoid exporting the token into a long-lived shell when a single-process assignment will do.

### Keychain default

After setup, ordinary commands need no auth flag:

```sh
goodlinksctl --json links list --limit 1
```

## Inspect and verify

```sh
goodlinksctl auth status
goodlinksctl auth status --verify --json
```

Status reports whether the environment variable and Keychain item are set and which source would be active. The `token` field is either `redacted` or `null`; the value is never returned.

`--verify` performs a small authenticated request. On failure, JSON includes `verificationError` and the command returns that failure's stable exit code.

`goodlinksctl doctor --json` also checks Keychain availability, API reachability, credential presence, and authenticated access without mutating data.

## API URL and timeout

Defaults:

```text
GOODLINKS_API_URL=http://localhost:9428/api/v1
GOODLINKS_TIMEOUT=15
```

Plain HTTP is accepted only for loopback hosts such as `localhost`,
`127.0.0.1`, and `::1`. A non-loopback API origin must use HTTPS. This keeps a
bearer token out of unencrypted network traffic.

Override per command:

```sh
goodlinksctl --api-url http://localhost:9428 --timeout 30 doctor --json
```

The bare server URL gains `/api/v1`. Base URLs with embedded user info, query strings, or fragments are rejected so credentials cannot accidentally move into a URL.

## Rotation

When GoodLinks changes the token, copy the new value and run setup again. The validated value replaces the same Keychain item atomically from the CLI's perspective:

```sh
pbpaste | goodlinksctl setup --stdin
goodlinksctl auth status --verify --json
```

Do not delete the existing token first; setup validates the replacement before storing it.

## Removal

Delete only the persistent credential:

```sh
goodlinksctl auth delete --yes
```

Uninstalling the CLI preserves the token by default:

```sh
./uninstall.sh
```

Delete the installed files and the Keychain item only when both are intended:

```sh
./uninstall.sh --purge-credentials
```

Neither operation can remove a `GOODLINKS_TOKEN` value owned by the calling shell or automation environment.

## Failure behavior

| Condition | Code | Exit |
| --- | --- | ---: |
| No source available | `token_missing` | 3 |
| Empty/control-character token | `empty_token` / `invalid_token` | 3 |
| GoodLinks rejects token | `authentication_failed` | 3 |
| Keychain read/write/delete error | `keychain_*` | 3 |
| API server unavailable | `api_unreachable` | 4 |

With `--json`, the structured error is written to stderr. It contains diagnostic status and paths where useful, never the token or Authorization header.

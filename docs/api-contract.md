# GoodLinks API contract

The [official GoodLinks local API documentation](https://goodlinks.app/api/) is the source of truth. GoodLinksCTL maps CLI operations to that contract and does not add server-side semantics.

## Transport

- Default API base: `http://localhost:9428/api/v1`
- Authentication: `Authorization: Bearer TOKEN`
- Request bodies: UTF-8 JSON
- Client runtime: Python standard-library HTTP stack
- Default timeout: 15 seconds

Passing `--api-url http://localhost:9428` adds `/api/v1`. A URL that already contains an API path is used after removing its trailing slash. Credentials, query strings, and fragments are rejected in a base URL.

All path components and query values are URL encoded. Repeated `tag` and `id` query keys remain repeated instead of being joined or overwritten.

## Endpoint mapping

| CLI | Method and path |
| --- | --- |
| `links list` / `links search` | `GET /links` |
| `links get ID` | `GET /links/{id}` |
| `links get --url URL` | `GET /links?url={url}` |
| `links current` | `GET /links/current` |
| `links add` / `links upsert` | `POST /links` |
| `links update` | `PATCH /links/{id}` |
| `links delete` | `DELETE /links?id={id}&id={id}` |
| `links content` | `GET /links/{id}/content` |
| `lists list` | `GET /lists` |
| `lists query LIST` | `GET /lists/{list}` |
| `tags list` | `GET /tags` |
| `highlights list` / `highlights search` | `GET /highlights` |
| `highlights update` | `PATCH /highlights/{id}` |
| `highlights export LINK_ID` | `GET /links/{linkID}/highlights/export` |

The delete client requires HTTP 204. Other JSON endpoints decode the server's JSON response. Content and highlight export decode server text as UTF-8 and retain the response content type in JSON/save receipts.

## Link collection query

GoodLinksCTL passes these official names:

| CLI option | Query key |
| --- | --- |
| `--search` | `search` |
| repeated `--tag` | repeated `tag` |
| `--starred` | `starred` |
| `--read` | `read` |
| `--tagged` | `tagged` |
| `--highlighted` | `highlighted` |
| `--word-count-min` | `wordCountMin` |
| `--word-count-max` | `wordCountMax` |
| `--added-after` | `addedAfter` |
| `--added-before` | `addedBefore` |
| `--read-after` | `readAfter` |
| `--read-before` | `readBefore` |
| `--sort` | `sort` |
| `--limit` | `limit` |
| `--offset` | `offset` |

Official link sort values are `newestSaved`, `oldestSaved`, `newestRead`, `oldestRead`, `shortest`, `longest`, `titleA`, and `titleZ`.

Pagination expects an object containing `data` as an array and `hasMore` as a boolean. `--all-pages` is client-side iteration: the next offset advances by the number of records actually returned. GoodLinksCTL stops and reports `pagination_stalled` if the server says more results exist but returns an empty page.

## Link bodies

`POST /links` accepts only fields documented by GoodLinks and exposed by the CLI:

```json
{
  "url": "https://example.com",
  "title": "Example",
  "summary": "Optional summary",
  "tags": ["research"],
  "read": false,
  "starred": true,
  "addedAt": "2026-07-11T10:00:00+02:00"
}
```

`url` is required. GoodLinks performs URL upsert behavior; `addedAt` is ignored by the server for an existing URL.

`PATCH /links/{id}` accepts any nonempty subset of:

```json
{
  "title": "Replacement",
  "summary": "Replacement summary",
  "read": true,
  "starred": false,
  "addedTags": ["favorite"],
  "removedTags": ["later"],
  "tags": ["complete", "replacement"]
}
```

`tags` is the official full replacement field. GoodLinks defines its interaction with `addedTags` and `removedTags`; the CLI passes the fields without simulating tag updates locally.

## Article content

`GET /links/{id}/content` receives:

- `format`: `html`, `plaintext`, or `markdown`
- `autoDownload`: `true` or `false`

The CLI default is `format=html&autoDownload=true`. It does not transform one format into another.

## Lists and tags

`GET /lists` returns visible list metadata. GoodLinksCTL queries only the six documented main list identifiers: `unread`, `read`, `starred`, `untagged`, `highlighted`, and `all`.

List query keys are `search`, repeated `tag`, `includeRead=true` when requested, `limit`, and `offset`. The CLI does not expose arbitrary list lookup, list mutation, or tag mutation because those are not official API surfaces.

## Highlights

`GET /highlights` query mapping:

| CLI option | Query key |
| --- | --- |
| `--query`, `-q` | `q` |
| `--link-id` | `linkID` |
| `--content` | `content` |
| `--note` | `note` |
| `--created-after` | `createdAfter` |
| `--created-before` | `createdBefore` |
| `--sort` | `sort` |
| `--limit` | `limit` |
| `--offset` | `offset` |

Official highlight sort values are `newest`, `oldest`, `linkID`, `content`, and `note`.

The only mutable highlight field is `note`:

```json
{"note":"Replacement note"}
```

An empty string clears it. Highlight export is returned by GoodLinks as Markdown using the app's configured template; GoodLinksCTL does not re-render it.

GoodLinksCTL forwards highlight filters exactly as documented and does not add client-side matching. During the 3.3.4 live verification, a note written by `PATCH /highlights/{id}` was immediately visible when listing the parent link's highlights, while the documented `note=` filter returned no match after a five-second retry window. The same scratch highlight remained searchable through `q=` and `content=`. This is recorded as server behavior rather than hidden behind different CLI semantics.

## Error translation

HTTP 401 becomes exit 3 with code `authentication_failed`. HTTP 404 becomes exit 5 with code `not_found`. Other HTTP failures become exit 6 with code `http_error`. A server JSON error and details are copied into nested diagnostic fields when available, but the CLI never includes the bearer token.

Connection refusal, DNS/socket failures, and timeouts become exit 4 with code `api_unreachable`. Invalid JSON or UTF-8 responses become exit 6.

The CLI adds local validation, pagination, formatting, batch envelopes, and safety preflight. These are client behaviors; they do not imply extra GoodLinks endpoints or atomicity beyond the official API.

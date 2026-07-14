"""Machine-readable schemas for GoodLinksCTL output and API resources."""

from __future__ import annotations

from typing import Any


LINK_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://raw.githubusercontent.com/viticci/GoodLinksCTL/main/schemas/link.schema.json",
    "title": "GoodLinks Link",
    "type": "object",
    "additionalProperties": True,
    "required": ["id", "url", "starred", "highlighted", "addedAt", "modifiedAt"],
    "properties": {
        "id": {"type": "string"},
        "url": {"type": "string", "format": "uri"},
        "title": {"type": ["string", "null"]},
        "summary": {"type": ["string", "null"]},
        "author": {"type": ["string", "null"]},
        "tags": {"type": ["array", "null"], "items": {"type": "string"}},
        "wordCount": {"type": ["integer", "null"]},
        "starred": {"type": "boolean"},
        "highlighted": {"type": "boolean"},
        "addedAt": {"type": "string", "format": "date-time"},
        "modifiedAt": {"type": "string", "format": "date-time"},
        "readAt": {"type": ["string", "null"], "format": "date-time"},
    },
}

HIGHLIGHT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://raw.githubusercontent.com/viticci/GoodLinksCTL/main/schemas/highlight.schema.json",
    "title": "GoodLinks Highlight",
    "type": "object",
    "additionalProperties": True,
    "required": ["id", "linkID", "content", "markdownContent", "createdAt"],
    "properties": {
        "id": {"type": "string"},
        "linkID": {"type": "string"},
        "content": {"type": "string"},
        "markdownContent": {"type": "string"},
        "note": {"type": ["string", "null"]},
        "createdAt": {"type": "string", "format": "date-time"},
    },
}

ERROR_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://raw.githubusercontent.com/viticci/GoodLinksCTL/main/schemas/error.schema.json",
    "title": "GoodLinksCTL Error",
    "type": "object",
    "required": ["ok", "error"],
    "properties": {
        "ok": {"const": False},
        "error": {
            "type": "object",
            "required": ["code", "exitCode", "message"],
            "properties": {
                "code": {"type": "string"},
                "exitCode": {"type": "integer", "minimum": 1},
                "message": {"type": "string"},
                "details": {"type": "object"},
            },
        },
    },
}

BATCH_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://raw.githubusercontent.com/viticci/GoodLinksCTL/main/schemas/batch-result.schema.json",
    "title": "GoodLinksCTL Batch Result",
    "type": "object",
    "required": ["ok", "results", "summary"],
    "properties": {
        "ok": {"type": "boolean"},
        "results": {"type": "array", "items": {"type": "object"}},
        "summary": {
            "type": "object",
            "required": ["failed", "succeeded", "total"],
            "properties": {
                "failed": {"type": "integer", "minimum": 0},
                "succeeded": {"type": "integer", "minimum": 0},
                "total": {"type": "integer", "minimum": 0},
            },
        },
    },
}

SCHEMAS = {
    "batch-result": BATCH_SCHEMA,
    "error": ERROR_SCHEMA,
    "highlight": HIGHLIGHT_SCHEMA,
    "link": LINK_SCHEMA,
}

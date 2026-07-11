"""Secure GoodLinks API credential resolution and Keychain persistence."""

from __future__ import annotations

import hmac
import os
import subprocess
from dataclasses import dataclass

from .errors import AuthError


KEYCHAIN_SERVICE = "net.macstories.goodlinksctl.api-token"
KEYCHAIN_ACCOUNT = "default"
TOKEN_ENV = "GOODLINKS_TOKEN"


@dataclass(frozen=True, slots=True)
class Credential:
    token: str
    source: str


def _run_security(
    args: list[str], *, input_text: str | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["/usr/bin/security", *args],
            input=input_text,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise AuthError(
            "keychain_unavailable", "macOS Keychain is unavailable.", reason=str(exc)
        ) from exc


def keychain_get() -> str | None:
    result = _run_security(
        ["find-generic-password", "-a", KEYCHAIN_ACCOUNT, "-s", KEYCHAIN_SERVICE, "-w"]
    )
    if result.returncode == 44:
        return None
    if result.returncode != 0:
        raise AuthError(
            "keychain_read_failed",
            "Could not read the GoodLinks API token from Keychain.",
            securityStatus=result.returncode,
        )
    token = result.stdout.rstrip("\r\n")
    return token or None


def keychain_set(token: str) -> None:
    token = validate_token(token)
    # `security add-generic-password ... -w` silently stores an empty password when
    # stdin is not a TTY. Interactive mode accepts the command through a private
    # pipe, keeping the secret out of argv, shell history, logs, and files.
    escaped = token.replace("\\", "\\\\").replace('"', '\\"')
    command = (
        f'add-generic-password -a "{KEYCHAIN_ACCOUNT}" -s "{KEYCHAIN_SERVICE}" '
        f'-l "GoodLinksCTL API Token" -U -w "{escaped}"\n'
    )
    result = _run_security(["-i"], input_text=command)
    if result.returncode != 0:
        raise AuthError(
            "keychain_write_failed",
            "Could not save the GoodLinks API token to Keychain.",
            securityStatus=result.returncode,
        )
    persisted = keychain_get()
    if persisted is None or not hmac.compare_digest(
        persisted.encode("utf-8"), token.encode("utf-8")
    ):
        # Never leave behind a credential that setup cannot read back exactly.
        keychain_delete()
        raise AuthError(
            "keychain_verification_failed",
            "Keychain did not preserve the GoodLinks API token exactly.",
        )


def keychain_delete() -> bool:
    result = _run_security(
        ["delete-generic-password", "-a", KEYCHAIN_ACCOUNT, "-s", KEYCHAIN_SERVICE]
    )
    if result.returncode == 44:
        return False
    if result.returncode != 0:
        raise AuthError(
            "keychain_delete_failed",
            "Could not delete the GoodLinks API token from Keychain.",
            securityStatus=result.returncode,
        )
    return True


def validate_token(token: str) -> str:
    token = token.strip()
    if not token:
        raise AuthError("empty_token", "The GoodLinks API token is empty.")
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in token):
        raise AuthError(
            "invalid_token", "The GoodLinks API token contains control characters."
        )
    return token


def resolve_credential(*, stdin_token: str | None = None) -> Credential:
    if stdin_token is not None:
        return Credential(validate_token(stdin_token), "stdin")
    environment = os.environ.get(TOKEN_ENV)
    if environment:
        return Credential(validate_token(environment), "environment")
    token = keychain_get()
    if token:
        return Credential(validate_token(token), "keychain")
    raise AuthError(
        "token_missing",
        "No GoodLinks API token is configured. Run `goodlinksctl setup --stdin`.",
        acceptedSources=["stdin", TOKEN_ENV, "keychain"],
    )

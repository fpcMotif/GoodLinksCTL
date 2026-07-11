"""Unit tests for credential precedence and secure Keychain invocation."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goodlinksctl import auth  # noqa: E402
from goodlinksctl.errors import AuthError  # noqa: E402


def completed(
    returncode: int = 0, *, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


class SecurityRunnerTests(TestCase):
    def test_security_uses_absolute_binary_and_capture_without_shell(self) -> None:
        with mock.patch(
            "goodlinksctl.auth.subprocess.run", return_value=completed()
        ) as run:
            result = auth._run_security(
                ["verb", "--flag"], input_text="secret-on-stdin\n"
            )
        self.assertEqual(result.returncode, 0)
        run.assert_called_once_with(
            ["/usr/bin/security", "verb", "--flag"],
            input="secret-on-stdin\n",
            text=True,
            capture_output=True,
            check=False,
        )

    def test_security_os_error_maps_without_leaking_input(self) -> None:
        secret = "never-show-this-token"
        with mock.patch(
            "goodlinksctl.auth.subprocess.run",
            side_effect=OSError("binary unavailable"),
        ):
            with self.assertRaises(AuthError) as raised:
                auth._run_security(["verb"], input_text=secret)
        self.assertEqual(raised.exception.code, "keychain_unavailable")
        self.assertNotIn(secret, str(raised.exception.as_dict()))


class KeychainTests(TestCase):
    def test_get_invokes_exact_scoped_lookup_and_strips_only_line_endings(self) -> None:
        with mock.patch(
            "goodlinksctl.auth._run_security",
            return_value=completed(stdout=" token with spaces \r\n"),
        ) as run:
            token = auth.keychain_get()
        self.assertEqual(token, " token with spaces ")
        run.assert_called_once_with(
            [
                "find-generic-password",
                "-a",
                auth.KEYCHAIN_ACCOUNT,
                "-s",
                auth.KEYCHAIN_SERVICE,
                "-w",
            ]
        )

    def test_get_returns_none_for_missing_item_or_empty_value(self) -> None:
        for result in (completed(44), completed(stdout="\n")):
            with (
                self.subTest(returncode=result.returncode),
                mock.patch("goodlinksctl.auth._run_security", return_value=result),
            ):
                self.assertIsNone(auth.keychain_get())

    def test_get_failure_maps_status_and_does_not_include_security_output(self) -> None:
        secret = "token-accidentally-on-stderr"
        with mock.patch(
            "goodlinksctl.auth._run_security",
            return_value=completed(36, stdout=secret, stderr=secret),
        ):
            with self.assertRaises(AuthError) as raised:
                auth.keychain_get()
        self.assertEqual(raised.exception.code, "keychain_read_failed")
        self.assertEqual(raised.exception.details, {"securityStatus": 36})
        self.assertNotIn(secret, str(raised.exception.as_dict()))

    def test_set_passes_secret_only_through_stdin_never_argv(self) -> None:
        secret = "private-goodlinks-token"
        with (
            mock.patch(
                "goodlinksctl.auth._run_security", return_value=completed()
            ) as run,
            mock.patch("goodlinksctl.auth.keychain_get", return_value=secret),
        ):
            auth.keychain_set(f"  {secret}  ")
        args, kwargs = run.call_args
        security_argv = args[0]
        self.assertEqual(security_argv, ["-i"])
        self.assertNotIn(secret, repr(security_argv))
        self.assertEqual(
            kwargs,
            {
                "input_text": (
                    f'add-generic-password -a "{auth.KEYCHAIN_ACCOUNT}" '
                    f'-s "{auth.KEYCHAIN_SERVICE}" -l "GoodLinksCTL API Token" '
                    f'-U -w "{secret}"\n'
                )
            },
        )

    def test_set_escapes_quotes_and_backslashes_in_interactive_security_input(
        self,
    ) -> None:
        secret = 'abc"def\\ghi'
        with (
            mock.patch(
                "goodlinksctl.auth._run_security", return_value=completed()
            ) as run,
            mock.patch("goodlinksctl.auth.keychain_get", return_value=secret),
        ):
            auth.keychain_set(secret)
        argv = run.call_args.args[0]
        command = run.call_args.kwargs["input_text"]
        self.assertNotIn(secret, repr(argv))
        self.assertIn('-w "abc\\"def\\\\ghi"', command)

    def test_set_verifies_printable_unicode_as_utf8(self) -> None:
        secret = "tøkén-☕️"
        with (
            mock.patch("goodlinksctl.auth._run_security", return_value=completed()),
            mock.patch("goodlinksctl.auth.keychain_get", return_value=secret),
        ):
            auth.keychain_set(secret)

    def test_set_verifies_exact_persisted_secret_and_cleans_up_mismatch(self) -> None:
        secret = "expected-token"
        with (
            mock.patch("goodlinksctl.auth._run_security", return_value=completed()),
            mock.patch(
                "goodlinksctl.auth.keychain_get", return_value="different-token"
            ),
            mock.patch(
                "goodlinksctl.auth.keychain_delete", return_value=True
            ) as delete,
        ):
            with self.assertRaises(AuthError) as raised:
                auth.keychain_set(secret)
        self.assertEqual(raised.exception.code, "keychain_verification_failed")
        self.assertNotIn(secret, str(raised.exception.as_dict()))
        delete.assert_called_once_with()

    def test_set_validates_before_invoking_security(self) -> None:
        with mock.patch("goodlinksctl.auth._run_security") as run:
            with self.assertRaises(AuthError) as raised:
                auth.keychain_set(" \t\n ")
        self.assertEqual(raised.exception.code, "empty_token")
        run.assert_not_called()

    def test_set_failure_maps_status_without_secret(self) -> None:
        secret = "private-goodlinks-token"
        with mock.patch("goodlinksctl.auth._run_security", return_value=completed(1)):
            with self.assertRaises(AuthError) as raised:
                auth.keychain_set(secret)
        self.assertEqual(raised.exception.code, "keychain_write_failed")
        self.assertEqual(raised.exception.details, {"securityStatus": 1})
        self.assertNotIn(secret, str(raised.exception.as_dict()))

    def test_delete_is_scoped_and_maps_missing_success_and_failure(self) -> None:
        expected = [
            "delete-generic-password",
            "-a",
            auth.KEYCHAIN_ACCOUNT,
            "-s",
            auth.KEYCHAIN_SERVICE,
        ]
        for status, value in ((44, False), (0, True)):
            with (
                self.subTest(status=status),
                mock.patch(
                    "goodlinksctl.auth._run_security", return_value=completed(status)
                ) as run,
            ):
                self.assertIs(auth.keychain_delete(), value)
                run.assert_called_once_with(expected)
        with mock.patch("goodlinksctl.auth._run_security", return_value=completed(12)):
            with self.assertRaises(AuthError) as raised:
                auth.keychain_delete()
        self.assertEqual(raised.exception.code, "keychain_delete_failed")
        self.assertEqual(raised.exception.details, {"securityStatus": 12})


class TokenValidationTests(TestCase):
    def test_validation_trims_surrounding_whitespace(self) -> None:
        self.assertEqual(auth.validate_token("  abc-123  \n"), "abc-123")

    def test_empty_or_whitespace_only_token_is_rejected(self) -> None:
        for value in ("", " ", "\r\n\t"):
            with (
                self.subTest(value=repr(value)),
                self.assertRaises(AuthError) as raised,
            ):
                auth.validate_token(value)
            self.assertEqual(raised.exception.code, "empty_token")

    def test_internal_control_characters_are_rejected(self) -> None:
        for value in ("abc\ndef", "abc\tdef", "abc\x00def", "abc\x7fdef"):
            with (
                self.subTest(value=repr(value)),
                self.assertRaises(AuthError) as raised,
            ):
                auth.validate_token(value)
            self.assertEqual(raised.exception.code, "invalid_token")

    def test_printable_unicode_token_is_accepted(self) -> None:
        self.assertEqual(auth.validate_token("tøkén-☕️"), "tøkén-☕️")


class CredentialResolutionTests(TestCase):
    def test_explicit_stdin_has_priority_over_environment_and_keychain(self) -> None:
        with (
            mock.patch.dict(auth.os.environ, {auth.TOKEN_ENV: "environment-token"}),
            mock.patch(
                "goodlinksctl.auth.keychain_get", return_value="keychain-token"
            ) as get,
        ):
            credential = auth.resolve_credential(stdin_token=" stdin-token ")
        self.assertEqual(
            (credential.token, credential.source), ("stdin-token", "stdin")
        )
        get.assert_not_called()

    def test_explicit_empty_stdin_is_an_error_and_does_not_fall_through(self) -> None:
        with (
            mock.patch.dict(auth.os.environ, {auth.TOKEN_ENV: "environment-token"}),
            mock.patch(
                "goodlinksctl.auth.keychain_get", return_value="keychain-token"
            ) as get,
        ):
            with self.assertRaises(AuthError) as raised:
                auth.resolve_credential(stdin_token=" ")
        self.assertEqual(raised.exception.code, "empty_token")
        get.assert_not_called()

    def test_environment_has_priority_over_keychain(self) -> None:
        with (
            mock.patch.dict(
                auth.os.environ, {auth.TOKEN_ENV: " env-token "}, clear=True
            ),
            mock.patch(
                "goodlinksctl.auth.keychain_get", return_value="keychain-token"
            ) as get,
        ):
            credential = auth.resolve_credential()
        self.assertEqual(
            (credential.token, credential.source), ("env-token", "environment")
        )
        get.assert_not_called()

    def test_empty_environment_falls_through_to_keychain(self) -> None:
        with (
            mock.patch.dict(auth.os.environ, {auth.TOKEN_ENV: ""}, clear=True),
            mock.patch(
                "goodlinksctl.auth.keychain_get", return_value=" keychain-token "
            ),
        ):
            credential = auth.resolve_credential()
        self.assertEqual(
            (credential.token, credential.source), ("keychain-token", "keychain")
        )

    def test_missing_all_sources_returns_stable_setup_error(self) -> None:
        with (
            mock.patch.dict(auth.os.environ, {}, clear=True),
            mock.patch("goodlinksctl.auth.keychain_get", return_value=None),
        ):
            with self.assertRaises(AuthError) as raised:
                auth.resolve_credential()
        self.assertEqual(raised.exception.code, "token_missing")
        self.assertEqual(
            raised.exception.details["acceptedSources"],
            ["stdin", auth.TOKEN_ENV, "keychain"],
        )
        self.assertIn("setup --stdin", raised.exception.message)


if __name__ == "__main__":
    import unittest

    unittest.main()

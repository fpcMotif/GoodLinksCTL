"""Mutation safeguards, input validation, and filesystem safety tests."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest import mock


from test_cli import CLITestCase

from goodlinksctl import cli
from goodlinksctl.errors import APIError, NotFoundError


class DeleteSafeguardTests(CLITestCase):
    def test_delete_requires_explicit_confirmation_before_any_api_call(self) -> None:
        status, payload, stdout, stderr = self.invoke_json("links", "delete", "link-1")
        self.assertEqual(status, 8)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr)
        self.assertEqual(payload["error"]["code"], "confirmation_required")
        self.assertEqual(payload["error"]["details"]["count"], 1)
        self.assertFalse(
            any(
                call[0] in {"factory", "get_link", "delete_links"}
                for call in self.api.calls
            )
        )

    def test_dry_run_preflights_every_unique_id_and_never_deletes(self) -> None:
        status, payload, stdout, stderr = self.invoke_json(
            "links", "delete", "link-1", "link-2", "link-1", "--dry-run"
        )
        self.assertEqual(status, 0)
        self.assertTrue(stdout)
        self.assertEqual(stderr, "")
        self.assertTrue(payload["dryRun"])
        self.assertEqual(payload["summary"], {"failed": 0, "ready": 2, "total": 3})
        self.assertEqual(
            [call for call in self.api.calls if call[0] == "get_link"],
            [("get_link", "link-1"), ("get_link", "link-2")],
        )
        self.assertTrue(payload["preflight"][2]["duplicate"])
        self.assertFalse(any(call[0] == "delete_links" for call in self.api.calls))

    def test_duplicate_ids_are_sent_to_bulk_delete_only_once(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links", "delete", "link-1", "link-1", "link-2", "link-1", "--yes"
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["deleted"], ["link-1", "link-2"])
        self.assertEqual(payload["summary"], {"deleted": 2, "failed": 0, "total": 4})
        self.assertEqual(self.api.deleted, [["link-1", "link-2"]])

    def test_any_failed_preflight_aborts_the_whole_delete_by_default(self) -> None:
        self.api.get_failures["missing"] = NotFoundError(
            "Scratch fixture missing.", id="missing"
        )
        status, payload, _, _ = self.invoke_json(
            "links", "delete", "link-1", "missing", "link-2", "--yes"
        )
        self.assertEqual(status, 7)
        self.assertEqual(payload["deleted"], [])
        self.assertEqual(payload["reason"], "Preflight failed; nothing was deleted.")
        self.assertEqual(payload["summary"], {"failed": 1, "ready": 2, "total": 3})
        self.assertEqual(self.api.deleted, [])

    def test_duplicate_failed_preflight_remains_failed(self) -> None:
        self.api.get_failures["missing"] = NotFoundError("Missing scratch link.")
        status, payload, _, _ = self.invoke_json(
            "links", "delete", "missing", "missing", "--dry-run"
        )
        self.assertEqual(status, 7)
        self.assertEqual(payload["summary"], {"failed": 2, "ready": 0, "total": 2})
        self.assertFalse(payload["preflight"][1]["ok"])
        self.assertTrue(payload["preflight"][1]["duplicate"])
        self.assertEqual(
            [call for call in self.api.calls if call[0] == "get_link"],
            [("get_link", "missing")],
        )

    def test_allow_partial_deletes_only_preflighted_unique_ids_and_exits_partial(
        self,
    ) -> None:
        self.api.get_failures["missing"] = NotFoundError("Scratch fixture missing.")
        status, payload, _, _ = self.invoke_json(
            "links",
            "delete",
            "link-1",
            "missing",
            "link-1",
            "link-2",
            "--yes",
            "--allow-partial",
        )
        self.assertEqual(status, 7)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["deleted"], ["link-1", "link-2"])
        self.assertEqual(self.api.deleted, [["link-1", "link-2"]])

    def test_allow_partial_with_no_valid_ids_never_calls_delete(self) -> None:
        self.api.get_failures["missing-1"] = NotFoundError("Missing one.")
        self.api.get_failures["missing-2"] = NotFoundError("Missing two.")
        status, payload, _, _ = self.invoke_json(
            "links", "delete", "missing-1", "missing-2", "--yes", "--allow-partial"
        )
        self.assertEqual(status, 7)
        self.assertEqual(payload["deleted"], [])
        self.assertIn("No IDs passed preflight", payload["reason"])
        self.assertEqual(self.api.deleted, [])

    def test_dry_run_failure_is_partial_and_delete_transport_error_is_structured(
        self,
    ) -> None:
        self.api.get_failures["missing"] = NotFoundError("Missing.")
        status, payload, _, _ = self.invoke_json(
            "links", "delete", "link-1", "missing", "--dry-run"
        )
        self.assertEqual(status, 7)
        self.assertFalse(payload["ok"])
        self.assertEqual(self.api.deleted, [])

        self.api.get_failures.clear()
        self.api.delete_failure = APIError(
            "http_error", "Delete endpoint failed.", status=500
        )
        status, payload, stdout, stderr = self.invoke_json(
            "links", "delete", "link-1", "--yes"
        )
        self.assertEqual(status, 6)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr)
        self.assertEqual(payload["error"]["code"], "http_error")
        self.assertEqual(self.api.deleted, [])

    def test_stdin_delete_targets_are_preflighted_with_positional_targets(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links",
            "delete",
            "link-0",
            "--stdin",
            "--dry-run",
            stdin_text="link-1\nlink-2\n",
        )
        self.assertEqual(status, 0)
        self.assertEqual(payload["summary"], {"failed": 0, "ready": 3, "total": 3})


class StdinAndBatchSafetyTests(CLITestCase):
    def test_token_stdin_cannot_share_stdin_with_any_data_workflow(self) -> None:
        cases = [
            ("links", "get", "--stdin"),
            ("links", "add", "--stdin"),
            ("links", "add", "--stdin-jsonl"),
            ("links", "update", "--stdin"),
            ("links", "update", "--stdin-jsonl"),
            ("links", "delete", "--stdin", "--dry-run"),
            ("highlights", "update", "--stdin", "--clear-note"),
            ("highlights", "update", "--stdin-jsonl"),
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments):
                self.api.calls.clear()
                status, payload, stdout, stderr = self.invoke_json(
                    *arguments,
                    "--token-stdin",
                    stdin_text="must-not-be-consumed-as-token\n",
                )
                self.assertEqual(status, 2)
                self.assertEqual(stdout, "")
                self.assertTrue(stderr)
                self.assertEqual(payload["error"]["code"], "stdin_conflict")
                self.assertFalse(any(call[0] == "factory" for call in self.api.calls))

    def test_malformed_jsonl_stops_before_any_mutation(self) -> None:
        cases = [
            (
                ("links", "add", "--stdin-jsonl"),
                '{"url":"https://ok.example"}\nnot-json\n',
            ),
            (("links", "update", "--stdin-jsonl"), '{"id":"link-1","read":true}\n[]\n'),
            (
                ("highlights", "update", "--stdin-jsonl"),
                '{"id":"highlight-1","note":"ok"}\n{\n',
            ),
        ]
        for arguments, text in cases:
            with self.subTest(arguments=arguments):
                self.api.calls.clear()
                status, payload, _, _ = self.invoke_json(*arguments, stdin_text=text)
                self.assertEqual(status, 2)
                self.assertIn(payload["error"]["code"], {"invalid_jsonl"})
                self.assertFalse(
                    any(
                        call[0] in {"add_link", "update_link", "update_highlight"}
                        for call in self.api.calls
                    )
                )

    def test_semantically_invalid_jsonl_stops_before_any_mutation(self) -> None:
        cases = [
            (
                ("links", "add", "--stdin-jsonl"),
                '{"url":"https://ok.example"}\n{"url":"ftp://bad.example"}\n',
                "invalid_url",
            ),
            (
                ("links", "update", "--stdin-jsonl"),
                '{"id":"link-1","read":true}\n{"id":"link-2","bogus":1}\n',
                "unsupported_fields",
            ),
            (
                ("highlights", "update", "--stdin-jsonl"),
                '{"id":"highlight-1","note":"ok"}\n{"id":"highlight-2","note":2}\n',
                "note_required",
            ),
        ]
        for arguments, text, code in cases:
            with self.subTest(arguments=arguments):
                self.api.calls.clear()
                status, payload, _, _ = self.invoke_json(*arguments, stdin_text=text)
                self.assertEqual(status, 2)
                self.assertEqual(payload["error"]["code"], code)
                self.assertFalse(
                    any(
                        call[0] in {"add_link", "update_link", "update_highlight"}
                        for call in self.api.calls
                    )
                )

    def test_empty_stdin_is_rejected_for_each_batch_command(self) -> None:
        cases = [
            (("links", "get", "--stdin"), "target_required"),
            (("links", "add", "--stdin"), "empty_stdin"),
            (("links", "add", "--stdin-jsonl"), "empty_stdin"),
            (("links", "update", "--stdin", "--read"), "id_required"),
            (("links", "update", "--stdin-jsonl"), "empty_stdin"),
            (("links", "delete", "--stdin", "--dry-run"), "id_required"),
            (("highlights", "update", "--stdin", "--clear-note"), "id_required"),
            (("highlights", "update", "--stdin-jsonl"), "empty_stdin"),
        ]
        for arguments, code in cases:
            with self.subTest(arguments=arguments):
                status, payload, _, _ = self.invoke_json(
                    *arguments, stdin_text="\n\r\n"
                )
                self.assertEqual(status, 2)
                self.assertEqual(payload["error"]["code"], code)

    def test_batch_validation_is_atomic_before_api_operations(self) -> None:
        title = "x" * 201
        jsonl = (
            json.dumps({"url": "https://one.example"})
            + "\n"
            + json.dumps({"url": "https://two.example", "title": title})
            + "\n"
        )
        status, payload, _, _ = self.invoke_json(
            "links", "add", "--stdin-jsonl", stdin_text=jsonl
        )
        self.assertEqual(status, 2)
        self.assertEqual(payload["error"]["code"], "field_too_long")
        self.assertFalse(any(call[0] == "add_link" for call in self.api.calls))

    def test_input_line_larger_than_one_mib_is_rejected(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "links", "get", "--stdin", stdin_text="x" * (1_048_576 + 1) + "\n"
        )
        self.assertEqual(status, 2)
        self.assertEqual(payload["error"]["code"], "stdin_line_too_long")


class ValidationTests(CLITestCase):
    def assert_usage(
        self, expected_code: str, *arguments: str, stdin_text: str = ""
    ) -> dict:
        status, payload, stdout, stderr = self.invoke_json(
            *arguments, stdin_text=stdin_text
        )
        self.assertEqual(status, 2)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr)
        self.assertEqual(payload["error"]["code"], expected_code)
        return payload

    def test_url_and_add_field_validation(self) -> None:
        self.assert_usage("invalid_url", "links", "add", "file:///tmp/private")
        self.assert_usage("invalid_url", "links", "get", "--url", "relative/path")
        for value in ("http://[::1", "http://localhost:99999"):
            with self.subTest(url=value):
                self.assert_usage("invalid_url", "links", "add", value)
        self.assert_usage(
            "url_too_long", "links", "add", "https://example.com/" + "x" * 2000
        )
        self.assert_usage(
            "field_too_long",
            "links",
            "add",
            "https://example.com",
            "--title",
            "x" * 201,
        )
        self.assert_usage(
            "field_too_long",
            "links",
            "add",
            "https://example.com",
            "--summary",
            "x" * 401,
        )
        self.assert_usage(
            "invalid_tag", "links", "add", "https://example.com", "--tag", ""
        )
        self.assert_usage(
            "invalid_tag", "links", "add", "https://example.com", "--tag", "x" * 101
        )
        self.assert_usage(
            "invalid_timestamp",
            "links",
            "add",
            "https://example.com",
            "--added-at",
            "yesterday",
        )
        self.assert_usage(
            "invalid_timestamp",
            "links",
            "add",
            "https://example.com",
            "--added-at",
            "2026-07-14T10:00:00",
        )
        self.assertFalse(any(call[0] == "add_link" for call in self.api.calls))

    def test_update_validation(self) -> None:
        self.assert_usage("empty_update", "links", "update", "link-1")
        self.assert_usage(
            "unsupported_fields",
            "links",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":"link-1","url":"https://unsupported.example"}\n',
        )
        self.assert_usage(
            "id_required",
            "links",
            "update",
            "--stdin-jsonl",
            stdin_text='{"read":true}\n',
        )
        self.assert_usage(
            "invalid_field",
            "links",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":"link-1","read":"yes"}\n',
        )
        self.assert_usage(
            "invalid_field",
            "links",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":"link-1","tags":"apple"}\n',
        )

    def test_search_range_timestamp_boolean_and_pagination_validation(self) -> None:
        cases = [
            ("invalid_word_count", ("links", "list", "--word-count-min", "-1")),
            ("invalid_word_count", ("links", "list", "--word-count-max", "-1")),
            (
                "invalid_word_count_range",
                ("links", "list", "--word-count-min", "5", "--word-count-max", "4"),
            ),
            ("invalid_timestamp", ("links", "list", "--added-after", "not-a-date")),
            (
                "invalid_timestamp",
                ("links", "list", "--added-after", "2026-07-14T10:00:00"),
            ),
            (
                "invalid_timestamp",
                ("highlights", "list", "--created-before", "not-a-date"),
            ),
            ("invalid_arguments", ("links", "list", "--starred", "sometimes")),
            ("invalid_limit", ("links", "list", "--limit", "0")),
            ("invalid_limit", ("links", "list", "--limit", "1001")),
            ("invalid_offset", ("links", "list", "--offset", "-1")),
            ("invalid_max_items", ("links", "list", "--max-items", "0")),
        ]
        for code, arguments in cases:
            with self.subTest(arguments=arguments):
                self.assert_usage(code, *arguments)

    def test_required_targets_and_highlight_note_are_enforced(self) -> None:
        cases = [
            ("target_required", ("links", "get")),
            ("url_required", ("links", "add")),
            ("id_required", ("links", "update", "--read")),
            ("id_required", ("links", "delete", "--dry-run")),
            ("id_required", ("highlights", "update", "--note", "x")),
            ("note_required", ("highlights", "update", "highlight-1")),
        ]
        for code, arguments in cases:
            with self.subTest(arguments=arguments):
                self.assert_usage(code, *arguments)

    def test_blank_and_control_character_ids_are_rejected_before_api_calls(
        self,
    ) -> None:
        cases = (
            ("links", "get", " "),
            ("links", "update", "\t", "--read"),
            ("links", "delete", "\n", "--dry-run"),
            ("links", "content", "\x00"),
            ("highlights", "list", "--link-id", " "),
            ("highlights", "update", "\t", "--clear-note"),
            ("highlights", "export", "\n"),
        )
        for arguments in cases:
            with self.subTest(arguments=arguments):
                self.api.calls.clear()
                self.assert_usage("invalid_id", *arguments)
                self.assertFalse(any(call[0] == "factory" for call in self.api.calls))

    def test_highlight_jsonl_rejects_unknown_fields_and_requires_string_values(
        self,
    ) -> None:
        self.assert_usage(
            "unsupported_fields",
            "highlights",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":"highlight-1","note":"ok","content":"no"}\n',
        )
        self.assert_usage(
            "id_required",
            "highlights",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":1,"note":"ok"}\n',
        )
        self.assert_usage(
            "note_required",
            "highlights",
            "update",
            "--stdin-jsonl",
            stdin_text='{"id":"highlight-1","note":null}\n',
        )

    def test_global_option_validation_and_separator(self) -> None:
        status, stdout, stderr = self.invoke("--output-format", "xml", "links", "list")
        self.assertEqual(status, 2)
        self.assertEqual(stdout, "")
        self.assertIn("invalid_output_format", stderr)
        for value in ("zero", "0", "nan", "inf", "-inf"):
            with self.subTest(timeout=value):
                status, stdout, stderr = self.invoke(
                    "--timeout", value, "links", "list"
                )
                self.assertEqual(status, 2)
                self.assertEqual(stdout, "")
                self.assertIn("invalid_timeout", stderr)

        with mock.patch.dict("os.environ", {"GOODLINKS_TIMEOUT": "bad"}, clear=False):
            status, _, stderr = self.invoke("links", "list")
        self.assertEqual(status, 2)
        self.assertIn("invalid_timeout", stderr)

    def test_invalid_global_values_honor_requested_json_error_mode(self) -> None:
        cases = [
            (
                "invalid_output_format",
                ("--json", "--output-format", "xml", "links", "list"),
            ),
            (
                "invalid_timeout",
                ("--json", "--timeout", "not-a-number", "links", "list"),
            ),
            ("invalid_timeout", ("--json", "--timeout", "0", "links", "list")),
        ]
        for code, arguments in cases:
            with self.subTest(arguments=arguments):
                status, stdout, stderr = self.invoke(*arguments)
                self.assertEqual(status, 2)
                self.assertEqual(stdout, "")
                self.assertTrue(stderr.startswith("{\n"), stderr)
                payload = json.loads(stderr)
                self.assertEqual(payload["error"]["code"], code)


class FileAndCredentialSafetyTests(CLITestCase):
    def test_raw_content_is_sanitized_only_for_interactive_terminals(self) -> None:
        dangerous = "safe\n\x1b]0;forged-title\x07second\n\x1b[31mred\x1b[0m\n"
        self.api.content["plaintext"] = ("text/plain", dangerous)

        status, stdout, stderr = self.invoke(
            "links", "content", "link-1", "--format", "plaintext", tty=True
        )
        self.assertEqual((status, stderr), (0, ""))
        self.assertNotIn("\x1b", stdout)
        self.assertNotIn("\x07", stdout)
        self.assertIn("safe\nsecond\nred\n", stdout)

        status, stdout, stderr = self.invoke(
            "links", "content", "link-1", "--format", "plaintext"
        )
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(stdout, dangerous)

    def test_batch_stdin_has_item_and_aggregate_byte_limits(self) -> None:
        def assert_usage(expected_code: str, *arguments: str, stdin_text: str) -> None:
            status, payload, stdout, stderr = self.invoke_json(
                *arguments, stdin_text=stdin_text
            )
            self.assertEqual(status, 2)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertEqual(payload["error"]["code"], expected_code)

        with mock.patch.object(cli, "MAX_BATCH_ITEMS", 2):
            assert_usage(
                "stdin_too_many_items",
                "links",
                "get",
                "--stdin",
                stdin_text="one\ntwo\nthree\n",
            )
            assert_usage(
                "stdin_too_many_items",
                "links",
                "add",
                "--stdin-jsonl",
                stdin_text=(
                    '{"url":"https://one.example"}\n'
                    '{"url":"https://two.example"}\n'
                    '{"url":"https://three.example"}\n'
                ),
            )

        with mock.patch.object(cli, "MAX_STDIN_BYTES", 8):
            assert_usage(
                "stdin_too_large",
                "links",
                "get",
                "--stdin",
                stdin_text="1234\n5678\n",
            )

    def test_content_save_refuses_overwrite_then_force_replaces_atomically(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "article.md"
            destination.write_text("existing", encoding="utf-8")

            status, payload, stdout, stderr = self.invoke_json(
                "links",
                "content",
                "link-1",
                "--format",
                "markdown",
                "--save",
                str(destination),
            )
            self.assertEqual(status, 9)
            self.assertEqual(stdout, "")
            self.assertTrue(stderr)
            self.assertEqual(payload["error"]["code"], "file_exists")
            self.assertEqual(destination.read_text(encoding="utf-8"), "existing")

            status, payload, _, stderr = self.invoke_json(
                "links",
                "content",
                "link-1",
                "--format",
                "markdown",
                "--save",
                str(destination),
                "--force",
            )
            self.assertEqual((status, stderr), (0, ""))
            self.assertEqual(
                destination.read_text(encoding="utf-8"), "# Hello\n\nMarkdown"
            )
            self.assertEqual(
                payload["bytes"], len("# Hello\n\nMarkdown".encode("utf-8"))
            )
            self.assertEqual(payload["path"], str(destination.resolve()))

    def test_highlight_export_save_refuses_overwrite_and_reports_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "highlights.md"
            status, payload, _, _ = self.invoke_json(
                "highlights", "export", "link-1", "--save", str(destination)
            )
            self.assertEqual(status, 0)
            self.assertEqual(
                destination.read_text(encoding="utf-8"), self.api.export_text
            )
            self.assertEqual(payload["format"], "markdown")
            self.assertEqual(payload["linkID"], "link-1")

            status, payload, _, _ = self.invoke_json(
                "highlights", "export", "link-1", "--save", str(destination)
            )
            self.assertEqual(status, 9)
            self.assertEqual(payload["error"]["code"], "file_exists")

    def test_human_save_receipt_sanitizes_control_characters_in_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "article\x9b31m.md"
            status, stdout, stderr = self.invoke(
                "links",
                "content",
                "link-1",
                "--format",
                "markdown",
                "--save",
                str(destination),
                tty=True,
            )
        self.assertEqual((status, stderr), (0, ""))
        self.assertNotIn("\x9b", stdout)
        self.assertIn("article�31m.md", stdout)

    def test_unwritable_destination_is_structured_io_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "missing" / "article.md"
            status, payload, _, _ = self.invoke_json(
                "links", "content", "link-1", "--save", str(destination)
            )
        self.assertEqual(status, 9)
        self.assertEqual(payload["error"]["code"], "write_failed")

    def test_setup_validation_failure_never_writes_keychain(self) -> None:
        self.api.links_failure = APIError(
            "http_error", "Validation failed.", status=503
        )
        with mock.patch.object(cli, "keychain_set") as keychain_set:
            status, payload, stdout, stderr = self.invoke_json(
                "setup", "--stdin", stdin_text="never-store-this\n"
            )
        self.assertEqual(status, 6)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr)
        self.assertEqual(payload["error"]["code"], "http_error")
        keychain_set.assert_not_called()
        self.assertNotIn("never-store-this", stdout + stderr)

    def test_setup_rejects_global_token_stdin(self) -> None:
        status, payload, _, _ = self.invoke_json(
            "setup", "--stdin", "--token-stdin", stdin_text="secret\n"
        )
        self.assertEqual(status, 2)
        self.assertEqual(payload["error"]["code"], "stdin_conflict")

    def test_auth_delete_requires_confirmation_and_reports_absent_token(self) -> None:
        with mock.patch.object(cli, "keychain_delete") as keychain_delete:
            status, payload, _, _ = self.invoke_json("auth", "delete")
        self.assertEqual(status, 8)
        self.assertEqual(payload["error"]["code"], "confirmation_required")
        keychain_delete.assert_not_called()

        with mock.patch.object(
            cli, "keychain_delete", return_value=False
        ) as keychain_delete:
            status, payload, stdout, stderr = self.invoke_json(
                "auth", "delete", "--yes"
            )
        self.assertEqual((status, stderr), (0, ""))
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["deleted"])
        self.assertNotIn("unit-test-token", stdout)
        keychain_delete.assert_called_once_with()

    def test_api_and_terminal_errors_never_echo_bearer_token(self) -> None:
        secret = "a-very-distinct-secret-token"
        with mock.patch.dict("os.environ", {"GOODLINKS_TOKEN": secret}, clear=False):
            self.api.links_failure = APIError(
                "http_error", "Server failed.", status=500
            )
            status, _, stdout, stderr = self.invoke_json("links", "list")
        self.assertEqual(status, 6)
        self.assertNotIn(secret, stdout + stderr)


if __name__ == "__main__":
    import unittest

    unittest.main()

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from goodlinksctl import __version__
from goodlinksctl.completion import (
    BOOLEAN_VALUES,
    CONTENT_FORMATS,
    GENERATORS,
    GLOBAL_OPTIONS,
    HIGHLIGHT_SORTS,
    LINK_SORTS,
    LIST_NAMES,
    OPTIONS_BY_PATH,
    OUTPUT_FORMATS,
    ROOT_ONLY_OPTIONS,
    SCHEMA_NAMES,
    SHELL_NAMES,
    SUBCOMMANDS,
)
from goodlinksctl.cli import build_parser
from goodlinksctl.schemas import SCHEMAS


ROOT = Path(__file__).resolve().parents[1]


class VersionAndGeneratedSurfaceTests(unittest.TestCase):
    def test_release_versions_match(self) -> None:
        version_file = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        with (ROOT / "pyproject.toml").open("rb") as handle:
            project_version = tomllib.load(handle)["project"]["version"]
        self.assertEqual(version_file, "1.0.0")
        self.assertEqual(version_file, __version__)
        self.assertEqual(version_file, project_version)

    def test_completion_snapshots_match_generators_exactly(self) -> None:
        paths = {
            "bash": ROOT / "completions/goodlinksctl.bash",
            "fish": ROOT / "completions/goodlinksctl.fish",
            "zsh": ROOT / "completions/_goodlinksctl",
        }
        for shell, path in paths.items():
            with self.subTest(shell=shell):
                self.assertEqual(path.read_text(encoding="utf-8"), GENERATORS[shell]())

    def test_completions_cover_every_option_and_documented_enum(self) -> None:
        options = [
            *GLOBAL_OPTIONS,
            *ROOT_ONLY_OPTIONS,
            *(item for values in OPTIONS_BY_PATH.values() for item in values),
        ]
        enum_values = {
            *BOOLEAN_VALUES,
            *CONTENT_FORMATS,
            *HIGHLIGHT_SORTS,
            *LINK_SORTS,
            *LIST_NAMES,
            *OUTPUT_FORMATS,
            *SCHEMA_NAMES,
            *SHELL_NAMES,
        }
        for shell, generator in GENERATORS.items():
            script = generator()
            with self.subTest(shell=shell):
                for item in options:
                    for flag in item.flags:
                        needle = (
                            f"-l {flag[2:]}"
                            if shell == "fish" and flag.startswith("--")
                            else f"-s {flag[1:]}"
                            if shell == "fish"
                            else flag
                        )
                        self.assertIn(needle, script)
                for value in enum_values:
                    self.assertIn(value, script)
        self.assertNotIn("*:argument:_files", GENERATORS["zsh"]())

    def test_completion_option_contract_matches_every_leaf_parser(self) -> None:
        def leaves(
            parser: argparse.ArgumentParser, path: tuple[str, ...] = ()
        ) -> dict[tuple[str, ...], set[str]]:
            subparsers = next(
                (
                    action
                    for action in parser._actions
                    if isinstance(action, argparse._SubParsersAction)
                ),
                None,
            )
            if subparsers is None:
                return {
                    path: {
                        flag
                        for action in parser._actions
                        for flag in action.option_strings
                        if flag not in {"-h", "--help"}
                    }
                }
            result: dict[tuple[str, ...], set[str]] = {}
            for name, child in subparsers.choices.items():
                result.update(leaves(child, (*path, name)))
            return result

        parser_options = leaves(build_parser())
        self.assertEqual(parser_options.keys(), OPTIONS_BY_PATH.keys())
        for path, actual in parser_options.items():
            with self.subTest(path=path):
                expected = {
                    flag for item in OPTIONS_BY_PATH[path] for flag in item.flags
                }
                self.assertEqual(actual, expected)

    def test_bash_completion_is_contextual_and_stops_sibling_actions(self) -> None:
        def complete(*words: str) -> list[str]:
            assignments = " ".join(shlex.quote(word) for word in words)
            script = (
                GENERATORS["bash"]()
                + f"\nCOMP_WORDS=({assignments})\n"
                + f"COMP_CWORD={len(words) - 1}\n"
                + "_goodlinksctl\nprintf '%s\\n' \"${COMPREPLY[@]}\"\n"
            )
            result = subprocess.run(
                ["bash"], input=script, text=True, capture_output=True, check=False
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return [line for line in result.stdout.splitlines() if line]

        self.assertEqual(
            set(complete("goodlinksctl", "links", "")), set(SUBCOMMANDS["links"])
        )
        leaf_options = complete("goodlinksctl", "links", "list", "--")
        self.assertIn("--sort", leaf_options)
        for sibling in SUBCOMMANDS["links"]:
            self.assertNotIn(sibling, leaf_options)
        self.assertEqual(
            set(complete("goodlinksctl", "links", "list", "--sort", "")),
            set(LINK_SORTS),
        )
        self.assertEqual(
            set(complete("goodlinksctl", "links", "list", "--output-format", "")),
            set(OUTPUT_FORMATS),
        )
        self.assertEqual(
            set(complete("goodlinksctl", "lists", "query", "")), set(LIST_NAMES)
        )
        self.assertEqual(complete("goodlinksctl", "lists", "query", "unread", ""), [])
        self.assertEqual(
            set(complete("goodlinksctl", "completions", "")), set(SHELL_NAMES)
        )
        self.assertEqual(set(complete("goodlinksctl", "schema", "")), set(SCHEMA_NAMES))
        self.assertEqual(complete("goodlinksctl", "links", "add", "--read", ""), [])

    def test_completion_scripts_parse_in_available_shells(self) -> None:
        for shell in ("bash", "zsh", "fish"):
            executable = shutil.which(shell)
            if executable is None:
                continue
            result = subprocess.run(
                [executable, "-n"],
                input=GENERATORS[shell](),
                text=True,
                capture_output=True,
                check=False,
            )
            with self.subTest(shell=shell):
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_schema_snapshots_match_runtime_semantically(self) -> None:
        for name, schema in SCHEMAS.items():
            with self.subTest(schema=name):
                path = ROOT / f"schemas/{name}.schema.json"
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), schema)

    def test_public_scripts_are_executable(self) -> None:
        for relative in (
            "bin/goodlinksctl",
            "install.sh",
            "uninstall.sh",
            "scripts/live_smoke.py",
        ):
            with self.subTest(path=relative):
                mode = (ROOT / relative).stat().st_mode
                self.assertTrue(mode & stat.S_IXUSR)


class DocumentationSurfaceTests(unittest.TestCase):
    def test_required_documentation_exists_and_is_nontrivial(self) -> None:
        paths = [
            "README.md",
            "SKILL.md",
            "CONTRIBUTING.md",
            "SECURITY.md",
            "CODE_OF_CONDUCT.md",
            "docs/architecture.md",
            "docs/commands.md",
            "docs/installation.md",
            "docs/api-contract.md",
            "docs/authentication.md",
        ]
        for relative in paths:
            with self.subTest(path=relative):
                content = (ROOT / relative).read_text(encoding="utf-8")
                self.assertGreater(len(content), 500)

    def test_public_documentation_is_generic_and_links_resolve(self) -> None:
        paths = [
            ROOT / "README.md",
            ROOT / "SKILL.md",
            ROOT / "CONTRIBUTING.md",
            ROOT / "SECURITY.md",
            ROOT / "CODE_OF_CONDUCT.md",
            *sorted((ROOT / "docs").glob("*.md")),
        ]
        forbidden = ("Federico", "private software", "All rights reserved")
        link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for path in paths:
            content = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(ROOT)):
                for phrase in forbidden:
                    self.assertNotIn(phrase, content)
                for target in link_pattern.findall(content):
                    if target.startswith(("http://", "https://", "mailto:", "#")):
                        continue
                    target_path = target.split("#", 1)[0]
                    if not target_path:
                        continue
                    self.assertTrue(
                        (path.parent / target_path).resolve().exists(),
                        f"broken link {target!r} in {path.relative_to(ROOT)}",
                    )

    def test_github_install_and_open_source_metadata(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(
            "uv tool install git+https://github.com/viticci/GoodLinksCTL.git",
            readme,
        )
        with (ROOT / "pyproject.toml").open("rb") as handle:
            metadata = tomllib.load(handle)
        self.assertEqual(metadata["project"]["license"], "MIT")
        self.assertEqual(metadata["project"]["license-files"], ["LICENSE"])
        self.assertEqual(metadata["build-system"]["requires"], ["setuptools==83.0.0"])
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for required in ("LICENSE", "README.md", "SKILL.md", "docs", "schemas"):
            self.assertIn(required, manifest)

    def test_ci_actions_are_pinned_to_commits(self) -> None:
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        actions = re.findall(r"uses:\s+[^@\s]+@([^\s]+)", workflow)
        self.assertGreaterEqual(len(actions), 2)
        for revision in actions:
            self.assertRegex(revision, r"^[0-9a-f]{40}$")

    def test_command_reference_names_every_public_path_and_exit(self) -> None:
        content = (ROOT / "docs/commands.md").read_text(encoding="utf-8")
        for phrase in (
            "links list",
            "links get",
            "links current",
            "links add",
            "links update",
            "links delete",
            "links content",
            "lists list",
            "lists query",
            "tags list",
            "highlights list",
            "highlights update",
            "highlights export",
            "auth status",
            "auth set",
            "auth delete",
            "setup",
            "doctor",
            "completions",
            "schema",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)
        for exit_code in range(2, 10):
            self.assertIn(f"| {exit_code} |", content)

    def test_skill_is_operational_and_json_first(self) -> None:
        content = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\nname: goodlinksctl\n"))
        for phrase in (
            "goodlinksctl doctor --json",
            "--all-pages",
            "GoodLinksCTL Scratch",
            "--dry-run",
            "exit 7",
            "Never print the token",
            "explicit user authorization",
        ):
            self.assertIn(phrase, content)


class InstallerLifecycleTests(unittest.TestCase):
    def run_script(self, script: str, *args: str) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment["PYTHON"] = sys.executable
        return subprocess.run(
            [str(ROOT / script), *args],
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_disposable_install_binary_completions_and_safe_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "prefix"
            installed = self.run_script("install.sh", "--prefix", str(prefix))
            self.assertEqual(installed.returncode, 0, installed.stderr)
            binary = prefix / "bin/goodlinksctl"
            self.assertTrue(binary.is_file())
            version = subprocess.run(
                [str(binary), "version"], text=True, capture_output=True, check=False
            )
            self.assertEqual(version.returncode, 0, version.stderr)
            self.assertEqual(version.stdout, "GoodLinksCTL 1.0.0\n")
            self.assertTrue(
                (prefix / "share/goodlinksctl/.goodlinksctl-managed").is_file()
            )
            self.assertTrue(
                (prefix / "share/zsh/site-functions/_goodlinksctl").is_file()
            )
            self.assertTrue(
                (prefix / "share/bash-completion/completions/goodlinksctl").is_file()
            )
            self.assertTrue(
                (prefix / "share/fish/vendor_completions.d/goodlinksctl.fish").is_file()
            )
            self.assertFalse(any((prefix / "share/goodlinksctl").rglob("__pycache__")))

            sentinel = prefix / "share/user-sentinel.txt"
            sentinel.write_text("preserve\n", encoding="utf-8")
            preview = self.run_script(
                "uninstall.sh", "--prefix", str(prefix), "--dry-run"
            )
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertTrue(binary.exists())
            self.assertIn("Preserved GoodLinksCTL Keychain credential.", preview.stdout)

            removed = self.run_script("uninstall.sh", "--prefix", str(prefix))
            self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertFalse(binary.exists())
            self.assertFalse((prefix / "share/goodlinksctl").exists())
            self.assertTrue(sentinel.exists())
            self.assertIn("Preserved GoodLinksCTL Keychain credential.", removed.stdout)

    def test_installer_refuses_unmanaged_library(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "prefix"
            unmanaged = prefix / "share/goodlinksctl"
            unmanaged.mkdir(parents=True)
            sentinel = unmanaged / "keep.txt"
            sentinel.write_text("user data\n", encoding="utf-8")
            result = self.run_script("install.sh", "--prefix", str(prefix))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("refusing to replace unmanaged directory", result.stderr)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "user data\n")

    def test_installer_refuses_unmanaged_launcher_marker_and_completion(self) -> None:
        cases = (
            ("bin/goodlinksctl", "refusing to replace unmanaged launcher"),
            ("bin/.goodlinksctl-lib-dir", "unmanaged launcher marker"),
            (
                "share/zsh/site-functions/_goodlinksctl",
                "refusing to replace unmanaged completion",
            ),
        )
        for relative_path, expected_error in cases:
            with (
                self.subTest(path=relative_path),
                tempfile.TemporaryDirectory() as directory,
            ):
                prefix = Path(directory) / "prefix"
                sentinel = prefix / relative_path
                sentinel.parent.mkdir(parents=True)
                sentinel.write_text("user data\n", encoding="utf-8")
                result = self.run_script("install.sh", "--prefix", str(prefix))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected_error, result.stderr)
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "user data\n")

    def test_installer_rolls_back_every_target_when_verification_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            prefix = temporary / "prefix"
            first = self.run_script("install.sh", "--prefix", str(prefix))
            self.assertEqual(first.returncode, 0, first.stderr)
            targets = (
                prefix / "bin/goodlinksctl",
                prefix / "bin/.goodlinksctl-lib-dir",
                prefix / "share/goodlinksctl/goodlinksctl/__init__.py",
                prefix / "share/zsh/site-functions/_goodlinksctl",
                prefix / "share/bash-completion/completions/goodlinksctl",
                prefix / "share/fish/vendor_completions.d/goodlinksctl.fish",
            )
            before = {path: path.read_bytes() for path in targets}

            broken_source = temporary / "source"
            shutil.copytree(
                ROOT,
                broken_source,
                ignore=shutil.ignore_patterns(".git", "__pycache__", ".*_cache"),
            )
            (broken_source / "VERSION").write_text("9.9.9\n", encoding="utf-8")
            environment = os.environ.copy()
            environment["PYTHON"] = sys.executable
            failed = subprocess.run(
                [str(broken_source / "install.sh"), "--prefix", str(prefix)],
                cwd=broken_source,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("installed version mismatch", failed.stderr)
            self.assertIn("rolled back incomplete installation", failed.stderr)
            self.assertEqual({path: path.read_bytes() for path in targets}, before)
            self.assertFalse(
                any((prefix / "share").glob(".goodlinksctl-*-*")),
                "installer left a stage or backup directory",
            )

    def test_uninstaller_preserves_unverified_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "prefix"
            binary = prefix / "bin/goodlinksctl"
            binary.parent.mkdir(parents=True)
            binary.write_text("unrelated\n", encoding="utf-8")
            result = self.run_script("uninstall.sh", "--prefix", str(prefix))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(binary.exists())
            self.assertIn("left unverified file in place", result.stderr)

    def test_package_marker_alone_does_not_authorize_launcher_removal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "prefix"
            library = prefix / "share/goodlinksctl"
            library.mkdir(parents=True)
            (library / ".goodlinksctl-managed").write_text(
                "GoodLinksCTL managed installation\n", encoding="utf-8"
            )
            launcher = prefix / "bin/goodlinksctl"
            completion = prefix / "share/zsh/site-functions/_goodlinksctl"
            for path in (launcher, completion):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("unrelated\n", encoding="utf-8")

            result = self.run_script("uninstall.sh", "--prefix", str(prefix))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(library.exists())
            self.assertEqual(launcher.read_text(encoding="utf-8"), "unrelated\n")
            self.assertEqual(completion.read_text(encoding="utf-8"), "unrelated\n")
            self.assertIn("left unverified file in place", result.stderr)


if __name__ == "__main__":
    unittest.main()

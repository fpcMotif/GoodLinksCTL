"""Focused tests for GoodLinksCTL's human output."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from goodlinksctl.output import MONOCHROME_ICON, splash  # noqa: E402
from goodlinksctl.jsonutil import sanitize_terminal, sanitize_tty_stream  # noqa: E402


ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")


class SplashTests(TestCase):
    def test_plain_splash_keeps_badge_and_block_wordmark(self) -> None:
        lines = splash(color=False).splitlines()

        self.assertEqual(len(lines), 7)
        self.assertTrue(
            all(line.startswith(icon) for line, icon in zip(lines, MONOCHROME_ICON))
        )
        self.assertGreaterEqual(max(map(len, lines)), 90)
        self.assertTrue(lines[-1].endswith("GoodLinksCTL"))
        self.assertIn("★", lines[3])

    def test_color_uses_pixel_badge_without_changing_wordmark(self) -> None:
        plain_lines = splash(color=False).splitlines()
        colored = splash(color=True)
        colored_lines = ANSI_COLOR.sub("", colored).splitlines()

        self.assertEqual(len(colored_lines), 7)
        self.assertEqual(len(colored_lines[0]), 16)
        self.assertEqual(
            [line[19:] for line in colored_lines[1:]],
            [line[19:] for line in plain_lines[1:]],
        )
        self.assertIn("\x1b[38;2;255;74;115m", colored)
        self.assertIn("\x1b[38;2;212;31;61m", colored)
        self.assertIn("\x1b[48;2;", colored)


class TerminalSanitizationTests(TestCase):
    def test_c1_controls_are_neutralized_in_human_output(self) -> None:
        dangerous = "before\x9b31mafter\x9dtitle"
        self.assertEqual(sanitize_terminal(dangerous), "before�31mafter�title")
        self.assertEqual(sanitize_tty_stream(dangerous), "before�31mafter�title")

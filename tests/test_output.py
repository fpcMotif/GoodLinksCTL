"""Focused tests for GoodLinksCTL's human output."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from goodlinksctl.output import splash  # noqa: E402


ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")


class SplashTests(TestCase):
    def test_plain_splash_matches_compact_goodlinks_badge(self) -> None:
        expected = """\
  ▄▓▓▓▓▓▓▓▓▓▓▓▓▓▄
 ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓
▓▓▓▓▓▄███████▄▓▓▓▓▓    GoodLinksCTL
▓▓▓▓▓████★████▓▓▓▓▓    Local API client
▓▓▓▓▓█████████▓▓▓▓▓
▓▓▓▓▓█████████▓▓▓▓▓
▓▓▓▓▓██▓▓▓▓▓██▓▓▓▓▓
 ▀▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▀"""
        rendered = splash(color=False)

        self.assertEqual(rendered, expected)
        self.assertLessEqual(max(map(len, rendered.splitlines())), 40)
        self.assertTrue(all(line == line.rstrip() for line in rendered.splitlines()))

    def test_color_changes_style_without_changing_layout(self) -> None:
        plain = splash(color=False)
        colored = splash(color=True)

        self.assertEqual(ANSI_COLOR.sub("", colored), plain)
        self.assertIn("\x1b[38;2;255;74;115m", colored)
        self.assertIn("\x1b[38;2;212;31;61m", colored)

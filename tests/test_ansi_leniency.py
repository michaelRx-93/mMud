"""Tests for the U+FFFD corrupted-ESC ANSI leniency fix.

Some MUDs (saint.spike.tw among them) emit colour codes whose ESC byte is
mangled in transit; a lossy decode surfaces it as U+FFFD right before the
CSI bracket.  ``repair_corrupted_escapes`` rewrites that U+FFFD back to ESC
so the colour still renders - and only in that exact position.
"""

from __future__ import annotations

from ansi_parser import (
    FOREGROUND_COLORS,
    AnsiParser,
    repair_corrupted_escapes,
    strip_ansi,
)


def test_repair_only_before_bracket():
    # U+FFFD immediately before "[" -> ESC; anywhere else it is untouched.
    assert repair_corrupted_escapes("\ufffd[31m") == "\x1b[31m"
    assert repair_corrupted_escapes("\ufffdX") == "\ufffdX"
    assert repair_corrupted_escapes("a\ufffd b") == "a\ufffd b"
    assert repair_corrupted_escapes("normal text") == "normal text"


def test_corrupted_colour_renders_in_parser():
    parser = AnsiParser()  # light theme by default
    segments = parser.feed("\ufffd[31mred")
    # The U+FFFD before "[" became ESC, so "red" is styled with ANSI red.
    assert len(segments) == 1
    assert segments[0].text == "red"
    assert segments[0].style.fg == FOREGROUND_COLORS[31]


def test_corrupted_256_colour_renders():
    parser = AnsiParser()
    segments = parser.feed("\ufffd[38;5;196mX")
    assert len(segments) == 1
    assert segments[0].text == "X"
    assert segments[0].style.fg is not None


def test_corrupted_reset_is_dropped():
    parser = AnsiParser()
    segments = parser.feed("\ufffd[31mred\ufffd[mplain")
    # Both the colour and the reset are recognised; visible text is clean.
    assert [s.text for s in segments] == ["red", "plain"]


def test_lone_fffd_still_visible():
    parser = AnsiParser()
    segments = parser.feed("a\ufffd b")
    assert len(segments) == 1
    assert segments[0].text == "a\ufffd b"
    assert segments[0].style.fg is None


def test_normal_sequences_unaffected():
    parser = AnsiParser()
    segments = parser.feed("\x1b[31mred\x1b[0mplain")
    assert segments[0].text == "red"
    assert segments[0].style.fg == FOREGROUND_COLORS[31]
    assert segments[1].text == "plain"
    assert segments[1].style.fg is None


def test_strip_ansi_repairs_then_strips():
    # Trigger matching sees clean visible text, not the leaked replacement.
    assert strip_ansi("\ufffd[31mred\ufffd[m") == "red"
    assert strip_ansi("a\ufffd b") == "a\ufffd b"
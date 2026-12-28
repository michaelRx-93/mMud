"""Unit tests: M4 tab completion (history + recent-MUD-text word bank)."""

from __future__ import annotations

from completion import Completer, words_from_text


# -- word bank ------------------------------------------------------------------


def test_words_strip_ansi_and_punctuation():
    assert words_from_text("\x1b[31mgoblin.\x1b[0m gold!") == [
        "goblin",
        "gold",
    ]


def test_words_split_on_whitespace():
    assert words_from_text("You see a  goblin\r\nhere.") == [
        "You",
        "see",
        "a",
        "goblin",
        "here",
    ]


def test_words_empty_input():
    assert words_from_text("") == []
    assert words_from_text("   \r\n  ") == []
    assert words_from_text(".,:;!?'\"") == []  # punctuation-only tokens


# -- completer ------------------------------------------------------------------


def test_first_match_wins():
    completer = Completer()
    assert completer.next("lo", ["look", "leave"]) == "look"


def test_repeated_tab_cycles_and_wraps():
    completer = Completer()
    candidates = ["look", "leave", "loading"]
    assert completer.next("l", candidates) == "look"
    assert completer.next("l", candidates) == "leave"
    assert completer.next("l", candidates) == "loading"
    assert completer.next("l", candidates) == "look"  # wraps around


def test_new_prefix_restarts_the_cycle():
    completer = Completer()
    completer.next("lo", ["look", "leave"])
    assert completer.next("le", ["look", "leave"]) == "leave"


def test_matching_is_case_insensitive():
    completer = Completer()
    assert completer.next("LO", ["look"]) == "look"


def test_duplicates_are_dropped():
    completer = Completer()
    candidates = ["gold", "gold", "gear"]
    assert completer.next("g", candidates) == "gold"
    assert completer.next("g", candidates) == "gear"
    assert completer.next("g", candidates) == "gold"  # only two matches


def test_exact_match_is_not_offered():
    completer = Completer()
    # "look" itself is not a completion of "look"; "lookup" is.
    assert completer.next("look", ["look", "lookup"]) == "lookup"
    alone = Completer()
    assert alone.next("look", ["look"]) is None


def test_no_match_returns_none():
    completer = Completer()
    assert completer.next("zz", ["look", "leave"]) is None


def test_reset_forgets_state():
    completer = Completer()
    completer.next("lo", ["look", "leave"])
    completer.next("lo", ["look", "leave"])  # now on "leave"
    completer.reset()
    assert completer.next("lo", ["look", "leave"]) == "look"  # fresh cycle
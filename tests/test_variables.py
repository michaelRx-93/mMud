"""Unit tests for the zMUD variable store and ``@name`` substitution."""

from __future__ import annotations

from variables import VariableStore, substitute_variables


def test_set_and_get():
    store = VariableStore()
    store.set("food", "bread")
    assert store.get("food") == "bread"
    assert store.has("food")
    assert not store.has("missing")


def test_get_undefined_is_empty():
    store = VariableStore()
    assert store.get("nope") == ""


def test_numeric_tracking():
    store = VariableStore()
    store.set("hp", "100")
    store.set("food", "bread")
    assert store.is_numeric("hp")
    assert not store.is_numeric("food")
    assert store.number("hp") == 100.0
    assert store.number("food") is None


def test_delete():
    store = VariableStore()
    store.set("food", "bread")
    store.delete("food")
    assert not store.has("food")
    # Deleting an undefined variable is a harmless no-op.
    store.delete("ghost")


def test_substitute_defined():
    store = VariableStore()
    store.set("food", "bread")
    assert substitute_variables("eat @food", store) == "eat bread"


def test_substitute_undefined_left_literal():
    store = VariableStore()
    # An undefined "@name" (and an email's "@") must survive untouched so a
    # stray "@" can never erase part of a command.
    assert substitute_variables("eat @food", store) == "eat @food"
    assert substitute_variables("mail me@example.com", store) == "mail me@example.com"


def test_substitute_multiple_and_adjacent():
    store = VariableStore()
    store.set("a", "1")
    store.set("b", "2")
    assert substitute_variables("@a and @b", store) == "1 and 2"
    assert substitute_variables("@a@a", store) == "11"


def test_arithmetic():
    store = VariableStore()
    store.set("hp", "100")
    assert store.add("hp", "5")
    assert store.get("hp") == "105"
    assert store.sub("hp", "10")
    assert store.get("hp") == "95"
    assert store.mul("hp", "2")
    assert store.get("hp") == "190"
    assert store.div("hp", "2")
    assert store.get("hp") == "95"


def test_arithmetic_non_numeric_is_noop():
    store = VariableStore()
    store.set("food", "bread")
    assert not store.add("food", "5")
    assert store.get("food") == "bread"


def test_divide_by_zero_is_noop():
    store = VariableStore()
    store.set("hp", "100")
    assert not store.div("hp", "0")
    assert store.get("hp") == "100"
"""Unit tests: M3 speedwalk parsing, path storage, and #PATH recording.

Storage tests monkeypatch ``config_dir`` to a ``tmp_path`` so they never
read or write the real user config.
"""

from __future__ import annotations

import speedwalk
from scripting import AliasStore, interpret_command
from speedwalk import SpeedwalkStore, parse_speedwalk
from variables import VariableStore


# -- speedwalk string expansion ----------------------------------------------


def test_parse_simple_directions():
    assert parse_speedwalk("n e s w") == ["north", "east", "south", "west"]


def test_parse_repeat_counts():
    assert parse_speedwalk("2n 3s") == [
        "north",
        "north",
        "south",
        "south",
        "south",
    ]
    assert parse_speedwalk("1ne") == ["northeast"]


def test_parse_diagonals_and_extras():
    assert parse_speedwalk("ne nw se sw u d in out") == [
        "northeast",
        "northwest",
        "southeast",
        "southwest",
        "up",
        "down",
        "in",
        "out",
    ]


def test_parse_case_insensitive():
    assert parse_speedwalk("NORTH South") == ["north", "south"]


def test_parse_skips_unknown_tokens():
    # A stray word is skipped, never turned into a command.
    assert parse_speedwalk("n look 3s") == [
        "north",
        "south",
        "south",
        "south",
    ]


def test_parse_empty_and_no_directions():
    assert parse_speedwalk("") == []
    assert parse_speedwalk("   ") == []
    assert parse_speedwalk("look at me") == []


# -- path storage -------------------------------------------------------------


def test_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(speedwalk, "config_dir", lambda: str(tmp_path))
    store = SpeedwalkStore()
    store.add("temple", "2n e 3s")
    store.add("home", "out")
    store.save()
    loaded = SpeedwalkStore()
    loaded.load()
    assert loaded.get("temple") == "2n e 3s"
    assert loaded.get("home") == "out"
    assert loaded.has("temple")
    assert not loaded.has("missing")
    assert sorted(loaded.names()) == ["home", "temple"]


def test_store_remove():
    store = SpeedwalkStore()
    store.add("x", "n")
    store.remove("x")
    assert not store.has("x")


# -- #PATH command ------------------------------------------------------------


def test_path_command_records_and_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(speedwalk, "config_dir", lambda: str(tmp_path))
    store = SpeedwalkStore()
    variables, aliases = VariableStore(), AliasStore()
    result = interpret_command(
        "#PATH temple {2n e}", variables, aliases, store
    )
    assert result.consumed
    assert result.command == "PATH"
    assert store.get("temple") == "2n e"
    # Recorded paths survive a save/load cycle.
    store.save()
    loaded = SpeedwalkStore()
    loaded.load()
    assert loaded.get("temple") == "2n e"


def test_path_command_without_store_still_consumed():
    variables, aliases = VariableStore(), AliasStore()
    result = interpret_command("#PATH temple {n}", variables, aliases)
    # No store: consumed (never sent to the MUD) but nothing recorded.
    assert result.consumed
    assert result.command == "PATH"
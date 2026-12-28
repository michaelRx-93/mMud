"""Unit tests: M4 macros (key combinations bound to command text).

Persistence tests monkeypatch ``config_dir`` to a ``tmp_path`` so they
never read or write the real user config.
"""

from __future__ import annotations

import os

import macros
from macros import MacroDialog, MacroSpec, is_valid_keys, load_macros, save_macros


# -- key-sequence validation --------------------------------------------------


def test_valid_key_sequences():
    assert is_valid_keys("Ctrl+Shift+L")
    assert is_valid_keys("F5")
    assert is_valid_keys("  Ctrl+Alt+1  ")  # surrounding space is trimmed


def test_invalid_key_sequences():
    assert not is_valid_keys("")
    assert not is_valid_keys("   ")
    assert not is_valid_keys("not a key")  # parses to an empty shortcut
    assert not is_valid_keys("Ctrl")  # modifier alone is not a shortcut


# -- persistence ---------------------------------------------------------------


def test_macro_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(macros, "config_dir", lambda: str(tmp_path))
    specs = [
        MacroSpec(name="look", keys="Ctrl+Shift+L", command="look"),
        MacroSpec(name="", keys="F5", command="get all;drop all"),
    ]
    save_macros(specs)
    loaded = load_macros()
    assert len(loaded) == 2
    assert loaded[0].name == "look"
    assert loaded[0].keys == "Ctrl+Shift+L"
    assert loaded[1].command == "get all;drop all"


def test_corrupt_macro_file_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(macros, "config_dir", lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), "macros.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not json")
    assert load_macros() == []


def test_missing_macro_file_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(macros, "config_dir", lambda: str(tmp_path))
    assert load_macros() == []


# -- dialog ---------------------------------------------------------------------


def test_dialog_loads_and_drops_invalid_rows(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(macros, "config_dir", lambda: str(tmp_path))
    save_macros(
        [
            MacroSpec(name="ok", keys="F5", command="look"),
            MacroSpec(name="bad", keys="not a key", command="look"),
            MacroSpec(name="empty", keys="F6", command=""),
        ]
    )
    dialog = MacroDialog()
    specs = dialog.specs()
    # The invalid binding and the command-less row are dropped on save.
    assert [spec.name for spec in specs] == ["ok"]
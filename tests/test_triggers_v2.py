"""Unit tests: the M2 trigger engine (regex / captures / multistate) and the
ON INPUT store, plus backward-compatible persistence.

Persistence tests monkeypatch ``config_dir`` to a ``tmp_path`` so they never
read or write the real user config.
"""

from __future__ import annotations

import json

import triggers
from triggers import (
    OnInputSpec,
    TriggerSpec,
    TriggerState,
    match_on_input,
    match_trigger,
    substitute_captures,
)


# -- engine -------------------------------------------------------------------


def test_auto_kind_unchanged():
    # The original wildcard + substring behaviour must be preserved exactly.
    spec = TriggerSpec(pattern="*die*", command="say ow")
    assert match_trigger(spec, "You die!").matched
    assert not match_trigger(spec, "You live").matched
    sub = TriggerSpec(pattern="hungry", command="eat")
    assert match_trigger(sub, "You are hungry").matched
    assert not match_trigger(sub, "You are full").matched


def test_regex_capture():
    spec = TriggerSpec(
        pattern=r"You (?:are|feel) (.+) hungry", command="eat %1", kind="regex"
    )
    hit = match_trigger(spec, "You are starving hungry")
    assert hit.matched
    assert hit.captures == ["starving"]
    assert substitute_captures("eat %1", hit.captures) == "eat starving"


def test_regex_is_case_insensitive():
    spec = TriggerSpec(pattern=r"HUNGRY", command="x", kind="regex")
    assert match_trigger(spec, "you are hungry").matched


def test_invalid_regex_never_matches():
    # A bad pattern must not crash the matcher; it simply never fires.
    spec = TriggerSpec(pattern="[unclosed", command="x", kind="regex")
    assert not match_trigger(spec, "anything").matched


def test_empty_pattern_never_matches():
    assert not match_trigger(TriggerSpec(pattern="", kind="regex"), "x").matched
    assert not match_trigger(TriggerSpec(pattern=""), "x").matched


def test_capture_out_of_range_is_empty():
    spec = TriggerSpec(pattern=r"(a)", command="%1|%3", kind="regex")
    hit = match_trigger(spec, "a")
    assert hit.captures == ["a"]
    assert substitute_captures("%1|%3", hit.captures) == "a|"


def test_substitute_without_captures_is_unchanged():
    # No captures -> the command is returned untouched (% tokens survive).
    assert substitute_captures("say %1 hi", []) == "say %1 hi"


def test_on_input_match_rewrite_and_cancel():
    specs = [
        OnInputSpec(pattern="go *", command="north"),
        OnInputSpec(pattern="secret", command=""),
    ]
    assert match_on_input(specs, "go north").command == "north"
    assert match_on_input(specs, "secret stuff").command == ""  # cancel
    assert match_on_input(specs, "look") is None


def test_on_input_disabled_is_skipped():
    specs = [OnInputSpec(pattern="go *", command="north", enabled=False)]
    assert match_on_input(specs, "go north") is None


# -- persistence (never touches the real config) -----------------------------


def test_trigger_roundtrip_with_kind_and_states(tmp_path, monkeypatch):
    monkeypatch.setattr(triggers, "config_dir", lambda: str(tmp_path))
    specs = [
        TriggerSpec(pattern=r"(.+) hungry", command="eat %1", kind="regex"),
        TriggerSpec(
            kind="multistate",
            states=[TriggerState(pattern="*a*", command="1")],
        ),
    ]
    triggers.save_triggers(specs)
    loaded = triggers.load_triggers()
    assert len(loaded) == 2
    assert loaded[0].kind == "regex"
    assert loaded[0].pattern == r"(.+) hungry"
    assert loaded[1].kind == "multistate"
    assert len(loaded[1].states) == 1
    assert loaded[1].states[0].pattern == "*a*"
    assert loaded[1].states[0].command == "1"


def test_oninput_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(triggers, "config_dir", lambda: str(tmp_path))
    triggers.save_on_inputs([OnInputSpec(pattern="go *", command="north")])
    loaded = triggers.load_on_inputs()
    assert len(loaded) == 1
    assert loaded[0].pattern == "go *"
    assert loaded[0].command == "north"
    assert loaded[0].enabled is True


def test_legacy_triggers_load_as_auto(tmp_path, monkeypatch):
    # A pre-M2 triggers.json (no kind/states) must load as "auto", unchanged.
    monkeypatch.setattr(triggers, "config_dir", lambda: str(tmp_path))
    legacy = [{"pattern": "*die*", "command": "say ow", "enabled": True}]
    (tmp_path / "triggers.json").write_text(
        json.dumps(legacy), encoding="utf-8"
    )
    loaded = triggers.load_triggers()
    assert len(loaded) == 1
    assert loaded[0].kind == "auto"
    assert loaded[0].states == []
    assert loaded[0].pattern == "*die*"
"""Unit tests: v0.4.0 profile additions - the nine-key keypad defaults,
per-profile hotkeys, and the ssh_auth migration (saved credentials keep
working; fresh profiles start with the tunnel switch off)."""

from __future__ import annotations

import json
import os

import profiles as profiles_module
from main_window import spec_from_profile
from profiles import (
    DEFAULT_HOTKEY_NAMES,
    HOTKEY_COUNT,
    Profile,
    default_hotkeys,
    load_profiles,
    save_profiles,
)


def test_keypad_defaults_are_nine_keys():
    # The phone-keypad grid: 1-9 (the old "0" is retired).
    assert DEFAULT_HOTKEY_NAMES == [str(i) for i in range(1, 10)]
    assert HOTKEY_COUNT == 9
    entries = default_hotkeys()
    assert len(entries) == 9
    assert all(entry["command"] == "" for entry in entries)


def test_hotkeys_and_ssh_auth_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    profile = Profile(
        uid="u1", title="T", hotkeys=default_hotkeys(), ssh_auth=True
    )
    save_profiles([profile])
    loaded = load_profiles()
    assert len(loaded) == 1
    assert loaded[0].ssh_auth is True
    assert len(loaded[0].hotkeys) == 9


def test_legacy_profile_with_credentials_migrates_ssh_auth_on(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), "profiles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(
            [
                {
                    "title": "Old",
                    "host": "h",
                    "ssh_username": "u",
                    "ssh_password": "p",
                }
            ],
            handle,
        )
    loaded = load_profiles()
    # Credentials present -> the switch migrates to ON (those profiles
    # keep authenticating exactly as before).
    assert loaded[0].ssh_auth is True


def test_legacy_profile_without_credentials_stays_ssh_auth_off(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), "profiles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"title": "Old", "host": "h"}], handle)
    loaded = load_profiles()
    assert loaded[0].ssh_auth is False


def test_legacy_profile_gets_empty_hotkeys(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), "profiles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"title": "Old", "host": "h"}], handle)
    loaded = load_profiles()
    assert loaded[0].hotkeys == []  # the pane falls back to 1-9 defaults


def test_spec_from_profile_maps_ssh_auth():
    assert spec_from_profile(Profile(host="h", ssh_auth=True)).ssh_auth is True
    assert spec_from_profile(Profile(host="h")).ssh_auth is False
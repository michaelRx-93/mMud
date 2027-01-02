"""Unit tests: v0.4.0 profile additions - the ten-key row defaults,
per-profile hotkeys, and the ssh_auth migration (saved credentials keep
working; fresh profiles start with the tunnel switch off)."""

from __future__ import annotations

import json
import os

import profiles as profiles_module
from main_window import spec_from_profile
from profile_dialog import ProfileDialog
from profiles import (
    DEFAULT_HOTKEY_NAMES,
    HOTKEY_COUNT,
    Profile,
    default_hotkeys,
    load_profiles,
    save_profiles,
)


def test_row_defaults_are_ten_keys():
    # The single-row hotkey strip: 1-0.
    assert DEFAULT_HOTKEY_NAMES == [str(i) for i in range(1, 10)] + ["0"]
    assert HOTKEY_COUNT == 10
    entries = default_hotkeys()
    assert len(entries) == 10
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
    assert len(loaded[0].hotkeys) == 10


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
    assert loaded[0].hotkeys == []  # the pane falls back to 1-0 defaults


def test_spec_from_profile_maps_ssh_auth():
    assert spec_from_profile(Profile(host="h", ssh_auth=True)).ssh_auth is True
    assert spec_from_profile(Profile(host="h")).ssh_auth is False


def test_copy_clears_credentials(qapp):
    # Security: copying a profile must not carry the credentials - the
    # clone starts empty and the user enters their own.
    profile = Profile(
        uid="u1",
        title="Saint",
        character="SANITY",
        password="mudpw",
        transport="ssh",
        host="mud.example",
        port=2222,
        ssh_username="sshuser",
        ssh_password="sshpw",
        ssh_key_file="/keys/id_ed25519",
        ssh_auth=True,
        comments="a note",
        auto_login=True,
        auto_reconnect=False,
        hotkeys=default_hotkeys(),
        background="#123456",
    )
    dialog = ProfileDialog([profile])
    dialog._on_copy()
    profiles = dialog.profiles()
    assert len(profiles) == 2
    clone = profiles[1]
    assert clone.uid != profile.uid
    # Credentials are cleared.
    assert clone.password == ""
    assert clone.ssh_username == ""
    assert clone.ssh_password == ""
    assert clone.ssh_key_file == ""
    # Everything else is kept.
    assert clone.title == "Saint"
    assert clone.character == "SANITY"
    assert clone.host == "mud.example"
    assert clone.port == 2222
    assert clone.transport == "ssh"
    assert clone.ssh_auth is True
    assert clone.comments == "a note"
    assert clone.auto_login is True
    assert clone.auto_reconnect is False
    assert clone.hotkeys == profile.hotkeys
    assert clone.background == "#123456"
    dialog.close()

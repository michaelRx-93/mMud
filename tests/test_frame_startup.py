"""Tests: launch opens the profile database; Connect/Reconnect always
have a pane to land in (the old silent no-op bug).

The profile dialog is stubbed, so no test ever blocks on a modal, and
``config_dir`` points at ``tmp_path`` so the real profiles.json is never
read from nor written to.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QDialog

import frame_window
import profiles as profiles_module
from frame_window import MudFrame
from main_window import SessionWindow, spec_from_profile
from profiles import Profile


class _FakeProfileDialog:
    """Scripted stand-in for ProfileDialog (never modal)."""

    result = QDialog.Rejected
    profile = None
    connect = False

    def __init__(self, profiles_list, parent=None):
        self._profiles = profiles_list

    def exec(self):
        return _FakeProfileDialog.result

    def profiles(self):
        return self._profiles

    def selected_profile(self):
        return _FakeProfileDialog.profile

    def connect_requested(self):
        return _FakeProfileDialog.connect


@pytest.fixture
def frame(qapp, tmp_path, monkeypatch):
    """A MudFrame with the profile dialog and config dir stubbed."""
    monkeypatch.setattr(frame_window, "ProfileDialog", _FakeProfileDialog)
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    _FakeProfileDialog.result = QDialog.Rejected
    _FakeProfileDialog.profile = None
    _FakeProfileDialog.connect = False
    f = MudFrame()
    yield f
    f.close()


def test_launch_creates_no_session_window(frame):
    # Enhanced#4: opening the app no longer spins up a session pane.
    assert frame._mdi.subWindowList() == []


def test_new_session_subwindow_is_visible(qapp, frame):
    # Regression (v0.4.0 bug report, verified on macOS/PySide6 6.12.1 and
    # offscreen): an MDI subwindow added AFTER the frame is shown stays
    # hidden unless it is shown explicitly - both "Connect" and "New
    # Window" appeared to do nothing.  _new_session now shows the sub.
    frame.show()
    qapp.processEvents()
    frame._new_session()
    qapp.processEvents()
    subs = frame._mdi.subWindowList()
    assert len(subs) == 1
    assert subs[0].isVisible()


def test_startup_cancelled_leaves_empty_frame(frame):
    _FakeProfileDialog.result = QDialog.Rejected
    frame.open_startup_profiles()
    assert frame._mdi.subWindowList() == []


def test_startup_connect_opens_pane_and_connects(frame, monkeypatch):
    profile = Profile(
        uid="u1", title="Saint", host="mud.example", port=2222,
        character="SANITY",
    )
    _FakeProfileDialog.result = QDialog.Accepted
    _FakeProfileDialog.profile = profile
    _FakeProfileDialog.connect = True
    connects = []
    monkeypatch.setattr(
        SessionWindow,
        "_connect",
        lambda self, spec, prof=None: connects.append((spec, prof)),
    )
    frame.open_startup_profiles()
    assert len(frame._mdi.subWindowList()) == 1
    assert len(connects) == 1
    spec, prof = connects[0]
    assert spec.host == "mud.example"
    assert spec.character == "SANITY"
    assert prof is profile


def test_startup_connect_without_profile_stays_empty(frame):
    _FakeProfileDialog.result = QDialog.Accepted
    _FakeProfileDialog.profile = None
    _FakeProfileDialog.connect = True
    frame.open_startup_profiles()
    assert frame._mdi.subWindowList() == []


def test_reconnect_delegate_creates_a_pane(frame, monkeypatch):
    # Bug#1/#2: with no pane, Reconnect used to be a silent no-op.
    calls = []
    monkeypatch.setattr(
        SessionWindow, "_on_reconnect", lambda self: calls.append(1)
    )
    frame._delegate_reconnect()
    assert len(frame._mdi.subWindowList()) == 1
    assert calls == [1]


def test_profiles_delegate_creates_a_pane(frame, monkeypatch):
    calls = []
    monkeypatch.setattr(
        SessionWindow, "_on_profiles_menu", lambda self: calls.append(1)
    )
    frame._delegate_profiles()
    assert len(frame._mdi.subWindowList()) == 1
    assert calls == [1]


def test_spec_from_profile_maps_everything():
    profile = Profile(
        uid="u", title="T", character="C", password="pw",
        transport="ssh", host="h", port=2222, ssh_username="su",
        ssh_password="sp", ssh_key_file="kf", auto_login=True,
        auto_reconnect=False, background="#123456",
    )
    spec = spec_from_profile(profile)
    assert spec.transport == "ssh"
    assert spec.host == "h"
    assert spec.port == 2222
    assert spec.username == "su"
    assert spec.password == "sp"
    assert spec.key_file == "kf"
    assert spec.character == "C"
    assert spec.character_password == "pw"
    assert spec.auto_login is True
    assert spec.auto_reconnect is False
    assert spec.background == "#123456"


def test_pane_dependent_actions_disabled_without_session(frame):
    # No pane open: the actions that need a session pane are grayed out.
    assert frame._pane_actions
    assert all(not action.isEnabled() for action in frame._pane_actions)
    assert frame._auto_scroll_action in frame._pane_actions


def test_pane_dependent_actions_enabled_with_session(frame):
    frame._new_session()
    assert all(action.isEnabled() for action in frame._pane_actions)


def test_pane_dependent_actions_disabled_when_last_pane_closes(frame):
    frame._new_session()
    assert all(action.isEnabled() for action in frame._pane_actions)
    sub = frame._mdi.activeSubWindow()
    sub.close()
    assert all(not action.isEnabled() for action in frame._pane_actions)

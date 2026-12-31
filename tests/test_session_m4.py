"""Integration tests: M4 session polish inside a real session pane.

These drive an offscreen :class:`~main_window.SessionWindow` with the
network send stubbed out and every persistent store isolated in
``tmp_path``, so they verify the actual wiring - #LOG, #ALARM, macros,
tab completion and the zMUD-style auto-reconnect - without touching a
socket or the real user config.
"""

from __future__ import annotations

import json
import os

import main_window
import macros as macros_module
import profiles as profiles_module
import pytest
import session_log
from main_window import (
    RECONNECT_INTERVAL_SECONDS,
    ConnectionSpec,
    SessionWindow,
)
from macros import MacroSpec
from profiles import Profile, load_profiles


class _FakeClient:
    """Stands in for a connected transport (sends are stubbed)."""

    is_connected = True


@pytest.fixture
def session(qapp, tmp_path, monkeypatch):
    """A SessionWindow whose sends are recorded, isolated from real config."""
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(macros_module, "config_dir", lambda: str(tmp_path))
    pane = SessionWindow()
    pane._client = _FakeClient()
    pane._recorded: list[str] = []
    pane._send_line = lambda line: (pane._recorded.append(line), True)[1]
    # Isolate from the real user config so these tests are hermetic.
    pane._triggers = []
    pane._on_inputs = []
    pane._keywords = []
    yield pane
    pane.close()


# -- auto-reconnect: the disconnect dialog (v0.4.0) -----------------------------


class _FakeDisconnectDialog:
    """Stand-in for DisconnectDialog: scripted action, never modal.

    Mirrors the real class constants so the pane's action comparisons
    (which go through the monkeypatched module global) keep working.
    """

    RECONNECT = "reconnect"
    CLOSE_WINDOW = "close_window"
    QUIT = "quit"

    action_value = RECONNECT
    built: list = []

    def __init__(self, parent, profiles, current, interval_seconds):
        type(self).built.append((parent, current, interval_seconds))

    def exec(self):
        return 1

    def action(self):
        return _FakeDisconnectDialog.action_value


@pytest.fixture
def dialog_stub(monkeypatch):
    """Patch the pane's DisconnectDialog with a scripted, never-modal stub."""
    _FakeDisconnectDialog.built = []
    _FakeDisconnectDialog.action_value = "reconnect"
    monkeypatch.setattr(main_window, "DisconnectDialog", _FakeDisconnectDialog)
    return _FakeDisconnectDialog


def test_reconnect_interval_is_fixed():
    # zMUD retries dropped sessions on one fixed interval, not a ladder.
    assert RECONNECT_INTERVAL_SECONDS == 15


def test_connection_lost_opens_the_disconnect_dialog(session, dialog_stub):
    connects = []
    session._connect = lambda spec, profile=None: connects.append(spec.host)
    session._last_spec = ConnectionSpec(host="mud.example")  # default: on
    session._on_connection_lost()
    assert len(dialog_stub.built) == 1
    assert dialog_stub.built[0][2] == 15  # the countdown is 15 s
    assert connects == ["mud.example"]  # the default action reconnects


def test_connection_lost_close_window_emits_the_signal(session, dialog_stub):
    dialog_stub.action_value = "close_window"
    session._last_spec = ConnectionSpec(host="mud.example")
    emitted = []
    session.close_session.connect(lambda: emitted.append(1))
    session._on_connection_lost()
    assert emitted == [1]


def test_connection_lost_ignored_when_opted_out(session, dialog_stub):
    session._last_spec = ConnectionSpec(
        host="mud.example", auto_reconnect=False
    )
    session._on_connection_lost()
    assert dialog_stub.built == []


def test_manual_disconnect_never_opens_the_dialog(session, dialog_stub):
    session._last_spec = ConnectionSpec(host="mud.example")
    session._user_disconnected = True
    session._on_connection_lost()
    assert dialog_stub.built == []


def test_reconnect_without_session_opens_the_profiles_dialog(session):
    # Bug fix: a brand-new pane's Reconnect opens the profile database
    # (not a raw connect form, and it never connects blindly).
    calls: list[str] = []
    session._last_spec = ConnectionSpec()  # never connected: no host
    session._on_profiles_menu = lambda: calls.append("profiles")
    session._connect = lambda spec, profile=None: calls.append("connect")
    session._on_reconnect()
    assert calls == ["profiles"]


def test_reconnect_with_session_reconnects_the_same_spec(session):
    spec = ConnectionSpec(host="mud.example")
    session._last_spec = spec
    seen: list[tuple[ConnectionSpec, object]] = []
    session._connect = lambda s, profile=None: seen.append((s, profile))
    session._on_reconnect()
    # Same spec, same profile association - simply reconnect the previous.
    assert seen == [(spec, None)]


def test_auto_reconnect_defaults_on():
    # zMUD retries dropped sessions out of the box; the profile-dialog
    # checkbox is the opt-out.
    assert ConnectionSpec().auto_reconnect is True
    assert Profile().auto_reconnect is True


def test_legacy_profile_gets_auto_reconnect(tmp_path, monkeypatch):
    # profiles.json written before the field existed loads as enabled.
    monkeypatch.setattr(profiles_module, "config_dir", lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), "profiles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"title": "Old", "host": "mud.example"}], handle)
    loaded = load_profiles()
    assert len(loaded) == 1
    assert loaded[0].auto_reconnect is True


# -- #LOG -------------------------------------------------------------------------


def test_log_on_off_via_command(session, tmp_path):
    session._input.setText("#LOG on")
    session._submit_command()
    assert session._logger.is_active
    path = session._logger.path
    assert path is not None
    assert path.startswith(os.path.join(str(tmp_path), "logs"))
    session._on_text("Hello world\r\n")
    session._input.setText("#LOG off")
    session._submit_command()
    assert not session._logger.is_active
    with open(path, encoding="utf-8") as handle:
        assert "Hello world" in handle.read()


def test_log_to_explicit_path(session, tmp_path):
    target = os.path.join(str(tmp_path), "custom.log")
    session._input.setText(f"#LOG {target}")
    session._submit_command()
    assert session._logger.path == target
    session._on_text("written here\r\n")
    session._logger.stop()
    with open(target, encoding="utf-8") as handle:
        assert "written here" in handle.read()


# -- #ALARM ------------------------------------------------------------------------


def test_alarm_command_schedules_without_sending(session):
    session._input.setText("#ALARM 30 {look}")
    session._submit_command()
    assert session._alarms.pending == 1
    assert session._recorded == []  # never sent to the MUD
    session._alarms.cancel_all()
    assert session._alarms.pending == 0


def test_alarm_fire_sends_command(session):
    session._fire_alarm("look east")
    assert session._recorded == ["look east"]


# -- macros ------------------------------------------------------------------------


def test_macro_install_and_fire(session):
    session._macros = [
        MacroSpec(name="loot", keys="Ctrl+Shift+L", command="look;get gold")
    ]
    session._install_macros()
    assert len(session._macro_shortcuts) == 1
    session._fire_macro(session._macros[0])
    assert session._recorded == ["look", "get gold"]


def test_invalid_macro_is_never_bound(session):
    session._macros = [MacroSpec(name="bad", keys="not a key", command="x")]
    session._install_macros()
    assert session._macro_shortcuts == []


# -- tab completion ------------------------------------------------------------------


def test_tab_completes_from_history(session):
    session._history.add("look east")
    session._input.setText("lo")
    session._input.setCursorPosition(2)
    session._complete_command(shift=False)
    assert session._input.text() == "look east"


def test_shift_tab_completes_from_server_words(session):
    session._on_text("You see a goblin here.\r\n")
    session._input.setText("gob")
    session._input.setCursorPosition(3)
    session._complete_command(shift=True)
    assert session._input.text() == "goblin"


def test_completion_replaces_only_the_word(session):
    session._history.add("get lamp")
    session._input.setText("go get")
    session._input.setCursorPosition(6)
    session._complete_command(shift=False)
    # Only the word under the cursor is replaced; "go " stays intact.
    assert session._input.text() == "go get lamp"


def test_completion_with_empty_prefix_does_nothing(session):
    session._history.add("look east")
    session._input.setText("   ")
    session._input.setCursorPosition(3)
    session._complete_command(shift=False)
    assert session._input.text() == "   "


def test_no_match_leaves_the_line_untouched(session):
    session._history.add("look east")
    session._input.setText("zzz")
    session._input.setCursorPosition(3)
    session._complete_command(shift=False)
    assert session._input.text() == "zzz"


def test_submit_resets_the_completion_cycle(session):
    session._history.add("look east")
    session._input.setText("lo")
    session._input.setCursorPosition(2)
    session._complete_command(shift=False)
    assert session._input.text() == "look east"
    session._submit_command()  # resets the cycle ...
    session._input.setText("lo")
    session._input.setCursorPosition(2)
    session._complete_command(shift=False)
    assert session._input.text() == "look east"  # ... starting fresh
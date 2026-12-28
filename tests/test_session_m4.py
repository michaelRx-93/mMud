"""Integration tests: M4 session polish inside a real session pane.

These drive an offscreen :class:`~main_window.SessionWindow` with the
network send stubbed out and every persistent store isolated in
``tmp_path``, so they verify the actual wiring - #LOG, #ALARM, macros,
tab completion and the auto-reconnect ladder - without touching a socket
or the real user config.
"""

from __future__ import annotations

import os

import macros as macros_module
import pytest
import session_log
from main_window import (
    ConnectionSpec,
    SessionWindow,
    reconnect_delay_seconds,
)
from macros import MacroSpec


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


# -- auto-reconnect ladder --------------------------------------------------------


def test_reconnect_delay_ladder():
    assert reconnect_delay_seconds(0) == 2
    assert reconnect_delay_seconds(1) == 5
    assert reconnect_delay_seconds(2) == 10
    assert reconnect_delay_seconds(3) == 30
    assert reconnect_delay_seconds(4) == 60
    assert reconnect_delay_seconds(9) == 60  # capped, never grows forever
    assert reconnect_delay_seconds(-1) == 2  # defensive clamp


def test_connection_lost_schedules_backed_off_retry(session):
    session._last_spec = ConnectionSpec(host="mud.example", auto_reconnect=True)
    attempts: list[tuple[str, object]] = []
    session._connect = lambda spec, profile=None: attempts.append(
        (spec.host, profile)
    )
    session._on_connection_lost()
    assert session._reconnect_timer.isActive()
    assert session._reconnect_timer.interval() == 2000
    # A second loss while a retry is pending changes nothing.
    session._reconnect_timer.stop()
    session._on_connection_lost()
    assert session._reconnect_timer.interval() == 5000  # ladder grew


def test_connection_lost_ignored_without_flag(session):
    session._last_spec = ConnectionSpec(host="mud.example")  # flag off
    session._on_connection_lost()
    assert not session._reconnect_timer.isActive()


def test_manual_disconnect_never_reconnects(session):
    session._last_spec = ConnectionSpec(host="mud.example", auto_reconnect=True)
    session._user_disconnected = True
    session._on_connection_lost()
    assert not session._reconnect_timer.isActive()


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
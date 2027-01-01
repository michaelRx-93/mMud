"""Integration tests: the v0.4.0 session-pane GUI inside a real offscreen
pane - the single-row hotkeys, the H history button, the RTT bar and
the right-click logging toggle.

Sends are stubbed and every persistent store is redirected to ``tmp_path``
(the real user config is never read from nor written to).
"""

from __future__ import annotations

import os

import main_window as main_window_module
import macros as macros_module
import pytest
import session_log
import settings as settings_module
import speedwalk
from main_window import SessionWindow
from profiles import Profile, default_hotkeys


class _FakeClient:
    """Stands in for a connected transport (sends are stubbed)."""

    is_connected = True


@pytest.fixture
def session(qapp, tmp_path, monkeypatch):
    for module in (session_log, macros_module, speedwalk):
        monkeypatch.setattr(module, "config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(settings_module, "config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(settings_module, "_cache", None)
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


# -- the single-row hotkeys 1-0 ─────────────────────────────────────────────────


def test_hotkey_row_has_ten_keys_plus_setting(session):
    assert len(session._hotkey_buttons) == 10
    assert session._hotkey_config_button.text()  # the Setting button
    # No profile associated: nothing to edit yet (greyed out).
    assert not session._hotkey_config_button.isEnabled()


def test_hotkey_row_labels_are_one_to_zero(session):
    labels = [button.text() for button in session._hotkey_buttons]
    assert labels == ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]


def test_hotkey_row_follows_the_connected_profile(session):
    profile = Profile(uid="u1", title="T", hotkeys=default_hotkeys())
    profile.hotkeys[0] = {"name": "1", "command": "look"}
    session._current_profile = profile
    session._hotkeys = list(profile.hotkeys)
    session._refresh_keypad()
    assert session._hotkey_config_button.isEnabled()
    session._on_hotkey(0)
    assert session._recorded == ["look"]


# -- the H history button --------------------------------------------------------


def test_history_recent_is_newest_first_and_capped(session):
    for index in range(25):
        session._history.add(f"cmd{index}")
    entries = session._history.recent(20)
    assert len(entries) == 20
    assert entries[0] == "cmd24"  # newest first
    assert entries[-1] == "cmd5"


def test_run_history_command_goes_through_the_pipeline(session):
    session._history.add("look east")
    session._run_history_command("look east")
    assert session._recorded == ["look east"]


# -- the RTT bar ------------------------------------------------------------------


def test_rtt_bar_updates_from_server_text(session):
    session._rtt.note_send()
    session._on_text("You see nothing special.\r\n")
    assert session._rtt.value is not None
    assert session._rtt_bar._ms == session._rtt.value


def test_rtt_resets_on_teardown(session):
    session._rtt.note_send()
    session._on_text("x\r\n")
    assert session._rtt.value is not None
    session._teardown_client()
    assert session._rtt.value is None
    assert session._rtt_bar._ms is None


# -- the right-click logging toggle (ANSI style) ----------------------------------


def test_start_logging_dialog_writes_raw_ansi(
    session, tmp_path, monkeypatch
):
    target = os.path.join(str(tmp_path), "ansi.log")
    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (target, "")),
    )
    session._start_logging_dialog()
    assert session._logger.is_active
    session._on_text("\x1b[31mRed\x1b[0m\r\n")
    session._stop_logging()
    assert not session._logger.is_active
    with open(target, encoding="utf-8") as handle:
        content = handle.read()
    # ANSI log style: the escape codes are kept verbatim.
    assert "\x1b[31m" in content
    assert "Red" in content


def test_start_logging_dialog_cancel_writes_nothing(
    session, monkeypatch
):
    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: ("", "")),
    )
    session._start_logging_dialog()
    assert not session._logger.is_active
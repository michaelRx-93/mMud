"""Unit tests: the v0.4.0 disconnect dialog (choices + countdown)."""

from __future__ import annotations

import time

from disconnect_dialog import DisconnectDialog
from profiles import Profile


def _spin(qapp, seconds: float) -> None:
    """Pump the event loop so the dialog's QTimer can tick."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.02)


def test_dialog_lists_profiles_and_prefers_current(qapp):
    current = Profile(uid="u2", title="B", character="Lanchers")
    other = Profile(uid="u1", title="A", character="Descartes")
    dialog = DisconnectDialog(None, [other, current], current, 15)
    assert dialog._combo.count() == 2
    assert dialog._combo.currentData() is current
    assert dialog.action() == DisconnectDialog.RECONNECT


def test_dialog_without_profiles_still_works(qapp):
    dialog = DisconnectDialog(None, [], None, 15)
    assert dialog._combo.count() == 0
    assert dialog.action() == DisconnectDialog.RECONNECT


def test_buttons_map_to_actions(qapp):
    dialog = DisconnectDialog(None, [], None, 15)
    dialog._reconnect_button.click()
    assert dialog.action() == DisconnectDialog.RECONNECT

    second = DisconnectDialog(None, [], None, 15)
    second._close_window_button.click()
    assert second.action() == DisconnectDialog.CLOSE_WINDOW

    third = DisconnectDialog(None, [], None, 15)
    third._quit_button.click()
    assert third.action() == DisconnectDialog.QUIT


def test_dismissal_keeps_the_reconnect_default(qapp):
    dialog = DisconnectDialog(None, [], None, 15)
    dialog.reject()  # X / Escape: the default (reconnect) stands
    assert dialog.action() == DisconnectDialog.RECONNECT


def test_countdown_expiry_reconnects(qapp):
    dialog = DisconnectDialog(None, [], None, 1)
    _spin(qapp, 1.6)
    assert dialog.action() == DisconnectDialog.RECONNECT
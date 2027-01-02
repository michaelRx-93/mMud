"""Unit tests: the compact timer bar (selector + add button)."""

from __future__ import annotations

import timers as timers_module
from PySide6.QtWidgets import QLineEdit
from timers import TimerBar, TimerSpec, load_timers, save_timers


def _setup(tmp_path, monkeypatch, specs=None):
    monkeypatch.setattr(timers_module, "config_dir", lambda: str(tmp_path))
    save_timers(
        specs
        if specs is not None
        else [
            TimerSpec("a", 30, "look", True),
            TimerSpec("b", 60, "wave", True),
        ]
    )


def test_selector_lists_configured_timers(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    assert [bar._selector.itemText(i) for i in range(bar._selector.count())] == [
        "a",
        "b",
    ]
    assert not bar.isHidden()


def test_header_has_add_button_and_selector(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    assert bar._add_button.text() == "+"
    assert bar._selector is not None
    assert bar._toggle is not None
    assert bar._seconds_label is not None


def test_selector_switches_the_displayed_row(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    assert bar._seconds_label.text() == "30s"
    assert bar._toggle.text() == "Start"
    bar._selector.setCurrentIndex(1)
    assert bar._seconds_label.text() == "60s"
    assert bar._toggle.text() == "Start"


def test_reload_hides_bar_when_empty(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(timers_module, "config_dir", lambda: str(tmp_path))
    bar = TimerBar()
    assert bar.isHidden()


def test_disabled_timers_are_not_shown(qapp, tmp_path, monkeypatch):
    _setup(
        tmp_path,
        monkeypatch,
        [TimerSpec("on", 30, "look", True), TimerSpec("off", 30, "wave", False)],
    )
    bar = TimerBar()
    assert [bar._selector.itemText(i) for i in range(bar._selector.count())] == [
        "on"
    ]


def test_start_stop_toggle_and_tick_lifecycle(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    entry = bar._entries[0]
    entry.toggle()
    assert entry.running
    assert bar._tick.isActive()
    entry.toggle()
    assert not entry.running
    assert not bar._tick.isActive()


def test_starting_a_timer_resets_remaining_and_label(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    entry = bar._entries[0]
    entry.remaining = 2
    entry.toggle()
    assert entry.running
    assert entry.remaining == 30  # starting resets the countdown
    assert bar._seconds_label.text() == "30s"
    assert bar._toggle.text() == "Stop"
    entry.toggle()
    assert not entry.running
    assert bar._toggle.text() == "Start"


def test_tick_updates_seconds_label(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    entry = bar._entries[0]
    entry.running = True
    entry.remaining = 2
    bar._on_tick()
    assert entry.remaining == 1
    assert bar._seconds_label.text() == "1s"


def test_tick_fires_the_handler_and_restarts(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    fired: list[str] = []
    bar.fire_handler = lambda spec: fired.append(spec.name)
    entry = bar._entries[0]
    entry.running = True
    entry.remaining = 1
    entry.tick()
    assert fired == ["a"]
    assert entry.remaining == 30  # restarts from the configured interval


def test_add_button_adds_and_selects_a_new_timer(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    class FakeDialog:
        def __init__(self, parent):
            pass

        def exec(self):
            return 1  # QDialog.Accepted

        def spec(self):
            return TimerSpec("new", 45, "cast", True)

    monkeypatch.setattr(timers_module, "AddTimerDialog", FakeDialog)
    bar = TimerBar()
    bar._on_add()
    assert bar._selector.count() == 3
    assert bar._selector.currentIndex() == 2
    assert bar._selector.itemText(2) == "new"
    assert [t.name for t in load_timers()] == ["a", "b", "new"]


def test_add_with_empty_dialog_adds_nothing(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    class FakeDialog:
        def __init__(self, parent):
            pass

        def exec(self):
            return 1

        def spec(self):
            return None

    monkeypatch.setattr(timers_module, "AddTimerDialog", FakeDialog)
    bar = TimerBar()
    bar._on_add()
    assert bar._selector.count() == 2
    assert [t.name for t in load_timers()] == ["a", "b"]


def test_add_dialog_spec_validates_and_clamps(qapp):
    dialog = timers_module.AddTimerDialog()
    dialog._name.setText("")
    dialog._seconds.setText("abc")
    dialog._command.setText("cast")
    spec = dialog.spec()
    assert spec is not None
    assert spec.name == "30s"  # fallback name
    assert spec.seconds == 30  # invalid -> default
    assert spec.command == "cast"
    dialog._seconds.setText("99999999")
    assert dialog.spec().seconds == timers_module.MAX_SECONDS
    dialog._command.setText("")
    dialog._name.setText("")
    assert dialog.spec() is None  # empty row


def test_seconds_label_is_a_readonly_lineedit(qapp, tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    bar = TimerBar()
    assert isinstance(bar._seconds_label, QLineEdit)
    assert bar._seconds_label.isReadOnly()

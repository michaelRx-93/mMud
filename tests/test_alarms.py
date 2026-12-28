"""Unit tests: M4 one-shot alarms (#ALARM parsing + AlarmScheduler).

The parser tests use a fake scheduler; the scheduler tests run a real
(offscreen) QTimer with a 1-second interval so the "fires exactly once"
contract is verified for real.
"""

from __future__ import annotations

import time

from scripting import AliasStore, interpret_command
from timers import AlarmScheduler
from variables import VariableStore


class _FakeAlarms:
    """Records what would be scheduled, without any Qt timer.

    Mirrors :meth:`timers.AlarmScheduler.schedule`'s contract: an empty
    command or a non-positive delay is refused, not recorded.
    """

    def __init__(self) -> None:
        self.scheduled: list[tuple[int, str]] = []

    def schedule(self, seconds: int, command: str) -> bool:
        if not command.strip() or seconds <= 0:
            return False
        self.scheduled.append((seconds, command))
        return True


# -- #ALARM parsing -------------------------------------------------------------


def test_alarm_command_schedules_once():
    alarms = _FakeAlarms()
    result = interpret_command(
        "#ALARM 30 {look east}", VariableStore(), AliasStore(), None, alarms
    )
    assert result.consumed
    assert result.command == "ALARM"
    assert alarms.scheduled == [(30, "look east")]


def test_alarm_bare_body():
    alarms = _FakeAlarms()
    result = interpret_command(
        "#ALARM 5 echo hi", VariableStore(), AliasStore(), None, alarms
    )
    assert result.consumed
    assert alarms.scheduled == [(5, "echo hi")]


def test_alarm_bad_seconds_is_consumed_silently():
    alarms = _FakeAlarms()
    result = interpret_command(
        "#ALARM abc {look}", VariableStore(), AliasStore(), None, alarms
    )
    # A known #command with bad args is never sent to the MUD, and nothing
    # is scheduled.
    assert result.consumed
    assert alarms.scheduled == []


def test_alarm_without_body_is_consumed_silently():
    alarms = _FakeAlarms()
    result = interpret_command(
        "#ALARM 30", VariableStore(), AliasStore(), None, alarms
    )
    assert result.consumed
    assert alarms.scheduled == []


def test_alarm_without_scheduler_still_consumed():
    result = interpret_command(
        "#ALARM 30 {look}", VariableStore(), AliasStore()
    )
    assert result.consumed  # an #ALARM can never leak to the server


def test_unknown_command_still_not_consumed():
    result = interpret_command(
        "#FOO 30 {look}", VariableStore(), AliasStore(), None, _FakeAlarms()
    )
    assert not result.consumed


# -- AlarmScheduler (real QTimer, 1 s) -------------------------------------------


def _spin(qapp, seconds: float) -> None:
    """Pump the event loop for *seconds* so timers can fire."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.02)


def test_schedule_rejects_invalid(qapp):
    scheduler = AlarmScheduler()
    assert not scheduler.schedule(0, "look")
    assert not scheduler.schedule(-5, "look")
    assert not scheduler.schedule(5, "   ")
    assert scheduler.pending == 0


def test_schedule_is_single_shot_with_interval(qapp):
    scheduler = AlarmScheduler()
    assert scheduler.schedule(7, "look")
    assert scheduler.pending == 1
    timer = scheduler._timers[0]
    assert timer.isSingleShot()
    assert timer.interval() == 7000
    scheduler.cancel_all()
    assert scheduler.pending == 0


def test_alarm_fires_exactly_once(qapp):
    scheduler = AlarmScheduler()
    fired: list[str] = []
    scheduler.fire_handler = fired.append
    assert scheduler.schedule(1, "look")
    _spin(qapp, 1.6)
    assert fired == ["look"]
    assert scheduler.pending == 0
    # Keep pumping: a one-shot alarm must never fire a second time.
    _spin(qapp, 0.5)
    assert fired == ["look"]


def test_cancel_all_prevents_firing(qapp):
    scheduler = AlarmScheduler()
    fired: list[str] = []
    scheduler.fire_handler = fired.append
    scheduler.schedule(1, "look")
    scheduler.cancel_all()
    _spin(qapp, 1.3)
    assert fired == []
    assert scheduler.pending == 0
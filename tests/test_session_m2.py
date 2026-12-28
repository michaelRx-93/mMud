"""Integration tests: M2 trigger v2 + ON INPUT inside a real session pane.

These drive an offscreen :class:`~main_window.SessionWindow` with the network
send stubbed out, so they verify the actual wiring - regex captures firing,
multi-state machines stepping, and ON INPUT rewriting/cancelling typed lines
- without touching a socket.
"""

from __future__ import annotations

import pytest

from main_window import SessionWindow
from triggers import OnInputSpec, TriggerSpec, TriggerState


class _FakeClient:
    """Stands in for a connected transport (sends are stubbed)."""

    is_connected = True


@pytest.fixture
def session(qapp):
    """A SessionWindow whose sends are recorded instead of sent."""
    pane = SessionWindow()
    pane._client = _FakeClient()
    pane._recorded: list[str] = []
    pane._send_line = lambda line: (pane._recorded.append(line), True)[1]
    yield pane
    pane.close()


# -- regex triggers -----------------------------------------------------------


def test_regex_trigger_fires_with_capture(session):
    session._triggers = [
        TriggerSpec(
            pattern=r"You (?:are|feel) (.+) hungry",
            command="eat %1",
            kind="regex",
        )
    ]
    session._fire_triggers("You are starving hungry")
    assert session._recorded == ["eat starving"]


def test_regex_trigger_no_match_is_silent(session):
    session._triggers = [
        TriggerSpec(pattern=r"^login:", command="ok", kind="regex")
    ]
    session._fire_triggers("You are hungry")
    assert session._recorded == []


# -- multi-state triggers -----------------------------------------------------


def test_multistate_walks_states_in_order(session):
    session._triggers = [
        TriggerSpec(
            kind="multistate",
            states=[
                TriggerState(pattern="*hungry*", command="eat"),
                TriggerState(pattern="*thirsty*", command="drink"),
                TriggerState(pattern="*tired*", command="rest"),
            ],
        )
    ]
    # Each state matches only while it is the current one, in order.
    session._fire_triggers("You are hungry")  # state 0 -> "eat"
    assert session._recorded == ["eat"]
    session._recorded.clear()
    session._fire_triggers("You are thirsty")  # state 1 -> "drink"
    assert session._recorded == ["drink"]
    session._recorded.clear()
    session._fire_triggers("You are tired")  # state 2 -> "rest"
    assert session._recorded == ["rest"]


def test_multistate_wraps_around(session):
    session._triggers = [
        TriggerSpec(
            kind="multistate",
            states=[
                TriggerState(pattern="*a*", command="1"),
                TriggerState(pattern="*b*", command="2"),
            ],
        )
    ]
    session._fire_triggers("a")  # state 0 -> "1", advance to state 1
    session._fire_triggers("b")  # state 1 -> "2", advance wraps to state 0
    session._recorded.clear()
    session._fire_triggers("a")  # state 0 again -> "1"
    assert session._recorded == ["1"]


def test_multistate_acceptance_hungry_to_full(session):
    # The M2 acceptance scenario, verbatim: a two-state trigger that walks
    # "You are hungry" -> "You are full".
    session._triggers = [
        TriggerSpec(
            kind="multistate",
            states=[
                TriggerState(pattern="*hungry*", command="eat"),
                TriggerState(pattern="*full*", command="drink"),
            ],
        )
    ]
    session._fire_triggers("You are hungry")  # state 0 -> "eat"
    assert session._recorded == ["eat"]
    session._recorded.clear()
    session._fire_triggers("You are full")  # state 1 -> "drink"
    assert session._recorded == ["drink"]


# -- ON INPUT -----------------------------------------------------------------


def test_on_input_rewrites_line(session):
    session._on_inputs = [OnInputSpec(pattern="go *", command="north")]
    session._input.setText("go north")
    session._submit_command()
    assert session._recorded == ["north"]


def test_on_input_cancels_line(session):
    session._on_inputs = [OnInputSpec(pattern="secret", command="")]
    session._input.setText("secret stuff")
    session._submit_command()
    assert session._recorded == []


def test_on_input_no_match_sends_unchanged(session):
    session._on_inputs = [OnInputSpec(pattern="go *", command="north")]
    session._input.setText("look")
    session._submit_command()
    assert session._recorded == ["look"]


# -- regression: the original trigger behaviour is untouched ------------------


def test_auto_trigger_still_works(session):
    session._triggers = [TriggerSpec(pattern="*die*", command="say ow")]
    session._fire_triggers("You die!")
    assert session._recorded == ["say ow"]
"""Integration tests: M3 speedwalk + gauges inside a real session pane.

These drive an offscreen :class:`~main_window.SessionWindow` with the network
send stubbed out and the stores isolated in memory, so they verify the actual
wiring - "." speedwalk playback, queued direction ticking, and gauge updates
from server text - without touching a socket or the real user config.
"""

from __future__ import annotations

import pytest

from gauges import GaugeSpec
from main_window import SessionWindow
from speedwalk import SpeedwalkStore


class _FakeClient:
    """Stands in for a connected transport (sends are stubbed)."""

    is_connected = True


@pytest.fixture
def session(qapp):
    """A SessionWindow whose sends are recorded, isolated from real config."""
    pane = SessionWindow()
    pane._client = _FakeClient()
    pane._recorded: list[str] = []
    pane._send_line = lambda line: (pane._recorded.append(line), True)[1]
    # Isolate from the real user config so these tests are hermetic.
    pane._triggers = []
    pane._on_inputs = []
    pane._keywords = []
    pane._speedwalks = SpeedwalkStore()
    yield pane
    pane.close()


# -- speedwalk ----------------------------------------------------------------


def test_speedwalk_dot_prefix_plays_directions(session):
    session._input.setText(".n e s")
    session._submit_command()
    # The first direction goes out immediately; the rest stay queued.
    assert session._recorded == ["north"]
    assert session._speedwalk_queue == ["east", "south"]


def test_speedwalk_recorded_path(session):
    session._speedwalks.add("temple", "2n e")
    session._input.setText(".temple")
    session._submit_command()
    assert session._recorded == ["north"]
    assert session._speedwalk_queue == ["north", "east"]


def test_speedwalk_tick_sends_remaining(session):
    session._speedwalk_queue = ["north", "east"]
    session._speedwalk_tick()
    session._speedwalk_tick()
    assert session._recorded == ["north", "east"]
    assert session._speedwalk_queue == []


def test_dot_line_that_is_not_speedwalk_is_sent(session):
    # ".look" resolves to no directions -> sent as ordinary text.
    session._input.setText(".look")
    session._submit_command()
    assert session._recorded == [".look"]


# -- gauges -------------------------------------------------------------------


def test_gauge_updates_from_server_text(session):
    session._gauges = [
        GaugeSpec(label="HP", pattern=r"HP: (\d+)/100", maximum=100)
    ]
    session._gauge_row.reload(session._gauges)
    session._on_text("HP: 75/100")
    assert session._gauge_row._bars[0].bar.value() == 75


def test_gauge_clamps_to_maximum(session):
    session._gauges = [
        GaugeSpec(label="HP", pattern=r"HP: (\d+)", maximum=100)
    ]
    session._gauge_row.reload(session._gauges)
    session._on_text("HP: 500")
    assert session._gauge_row._bars[0].bar.value() == 100  # clamped
"""Integration tests: the zMUD scripting core inside a real session pane.

These drive an offscreen :class:`~main_window.SessionWindow` with the network
send stubbed out, so they verify the actual ``_submit_command`` /
``_fire_triggers`` wiring - alias expansion, ``#command`` consumption,
``@name`` substitution and the echo-loop guard - without touching a socket.
"""

from __future__ import annotations

import pytest

from main_window import SessionWindow
from triggers import TriggerSpec


class _FakeClient:
    """Stands in for a connected transport.

    ``SessionWindow._send_line`` is stubbed in the fixture, so this object
    only needs to report ``is_connected`` for the early connection check.
    """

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


def test_plain_command_is_unchanged(session):
    session._input.setText("look")
    session._submit_command()
    assert session._recorded == ["look"]


def test_semicolon_split_is_preserved(session):
    session._input.setText("l;buy re;put re back")
    session._submit_command()
    assert session._recorded == ["l", "buy re", "put re back"]


def test_var_command_is_consumed_not_sent(session):
    session._input.setText("#VAR food bread")
    session._submit_command()
    # "#VAR" runs locally; nothing goes to the server.
    assert session._recorded == []
    assert session._variables.get("food") == "bread"


def test_variable_substitution_in_command(session):
    session._variables.set("food", "bread")
    session._input.setText("eat @food")
    session._submit_command()
    assert session._recorded == ["eat bread"]


def test_undefined_variable_stays_literal(session):
    session._input.setText("mail me@example.com")
    session._submit_command()
    assert session._recorded == ["mail me@example.com"]


def test_alias_expansion_splits_into_commands(session):
    session._aliases.add("g", "look;get gold")
    session._input.setText("g")
    session._submit_command()
    # The alias expands to two commands, which are split and sent in order.
    assert session._recorded == ["look", "get gold"]


def test_alias_using_a_variable(session):
    session._variables.set("food", "bread")
    session._aliases.add("grab", "get @food")
    session._input.setText("grab")
    session._submit_command()
    assert session._recorded == ["get bread"]


def test_echo_command_prints_locally(session):
    session._input.setText("#ECHO hello")
    session._submit_command()
    assert session._recorded == []
    # The echo text landed in the output page, not the network.
    assert "hello" in session._output.toPlainText()


def test_echo_loop_guard_is_preserved(session):
    # A trigger whose command contains its own pattern must not echo-loop.
    session._triggers = [TriggerSpec(pattern="*hello*", command="say hello")]
    session._fire_triggers("You say hello")
    assert session._recorded == ["say hello"]
    # The echoed line is guarded, so it does not re-fire the trigger.
    session._recorded.clear()
    session._fire_triggers("say hello")
    assert session._recorded == []
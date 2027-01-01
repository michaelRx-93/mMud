"""End-to-end integration: the whole M1-M4 + v0.3.0 stack in one pane.

Variables, aliases, triggers, speedwalk, ``#PATH``, logging, macros,
gauges, alarms and the background/transparency settings are exercised
together through a real offscreen :class:`~main_window.SessionWindow`
with the network stubbed and **every** persistent store redirected to
``tmp_path`` - the real user config is never read from nor written to.
"""

from __future__ import annotations

import os

import pytest
from PySide6.QtGui import QColor, QPixmap

import gauges
import macros as macros_module
import session_log
import settings as settings_module
import speedwalk
from background import load_background_settings
from gauges import GaugeSpec
from macros import MacroSpec
from main_window import SessionWindow
from speedwalk import SpeedwalkStore
from triggers import TriggerSpec


class _FakeClient:
    """Stands in for a connected transport (sends are stubbed)."""

    is_connected = True


@pytest.fixture
def session(qapp, tmp_path, monkeypatch):
    """One pane, every store isolated, sends recorded."""
    for module in (session_log, macros_module, speedwalk, gauges):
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


def test_split_commands_protects_brace_bodies():
    """The {…} grouping fix the #ALIAS input path depends on."""
    from main_window import split_commands

    # A brace body with ";" inside stays one whole local command.
    assert split_commands("#ALIAS g {look;get gold}") == [
        "#ALIAS g {look;get gold}"
    ]
    # Plain separators still split exactly as before.
    assert split_commands("look;get gold") == ["look", "get gold"]
    # Nesting is tracked.
    assert split_commands("#ALIAS h {say {a;b};c}") == [
        "#ALIAS h {say {a;b};c}"
    ]
    # An unbalanced "}" clamps at depth 0 and never crashes.
    assert split_commands("say }hi;bye") == ["say }hi", "bye"]


def test_full_stack_end_to_end(session, tmp_path):
    # 1. Variables: "#VAR" + "@name" substitution in a sent command.
    session._input.setText("#VAR hero {SANITY}")
    session._submit_command()
    session._input.setText("hello @hero")
    session._submit_command()
    assert session._recorded == ["hello SANITY"]

    # 2. Aliases: one definition expands to several ordered commands.
    session._input.setText("#ALIAS g {look;get gold}")
    session._submit_command()
    session._recorded.clear()
    session._input.setText("g")
    session._submit_command()
    assert session._recorded == ["look", "get gold"]

    # 3. Triggers: a configured command fires from server text.
    session._recorded.clear()
    session._triggers = [
        TriggerSpec(pattern="Your HP is low", command="use heal")
    ]
    session._on_text("Your HP is low!\r\n")
    assert session._recorded == ["use heal"]

    # 4. Speedwalk: "." playback sends the first direction at once.
    session._recorded.clear()
    session._triggers = []
    session._input.setText(".n e")
    session._submit_command()
    assert session._recorded == ["north"]
    assert session._speedwalk_queue == ["east"]
    session._speedwalk_timer.stop()  # no stray ticks during the rest
    session._speedwalk_queue = []

    # 5. "#PATH" recordings persist (into the tmp config, not the real one).
    session._input.setText("#PATH temple {2n e}")
    session._submit_command()
    assert session._speedwalks.get("temple") == "2n e"
    reloaded = SpeedwalkStore()
    reloaded.load()
    assert reloaded.get("temple") == "2n e"

    # 6. Logging: the file matches what was on screen.
    session._input.setText("#LOG on")
    session._submit_command()
    assert session._logger.is_active
    session._on_text("The hero enters the temple.\r\n")
    path = session._logger.path
    session._input.setText("#LOG off")
    session._submit_command()
    assert not session._logger.is_active
    with open(path, encoding="utf-8") as handle:
        assert "The hero enters the temple." in handle.read()

    # 7. Macros: a bound key combination sends its command text.
    session._recorded.clear()
    session._macros = [MacroSpec(name="heal", keys="F5", command="use heal")]
    session._install_macros()
    assert len(session._macro_shortcuts) == 1
    session._fire_macro(session._macros[0])
    assert session._recorded == ["use heal"]

    # 8. Gauges: the bar updates from server text.
    session._gauges = [
        GaugeSpec(label="HP", pattern=r"HP: (\d+)", maximum=100)
    ]
    session._gauge_row.reload(session._gauges)
    session._on_text("HP: 42")
    assert session._gauge_row._bars[0].bar.value() == 42

    # 9. Alarms: "#ALARM" schedules exactly one pending alarm.
    session._input.setText("#ALARM 60 {look}")
    session._submit_command()
    assert session._alarms.pending == 1
    session._alarms.cancel_all()
    assert session._alarms.pending == 0

    # 10. Background image: translucent stylesheet at the default 95%
    #     transparency, opaque at 0%, solid fallback for a corrupt file.
    image = QPixmap(64, 64)
    image.fill(QColor("red"))
    img_path = str(tmp_path / "bg.png")
    assert image.save(img_path)
    settings_module.set_setting("background_image", img_path)
    session._apply_background(session._page_background)
    style = session._bottom_edit.styleSheet()
    # The default (10%) keeps the page mostly solid: alpha 230.
    assert style.startswith("background-color: #e6")
    settings_module.set_setting("terminal_transparency", 95)
    session._apply_background(session._page_background)
    style = session._bottom_edit.styleSheet()
    assert style.startswith("background-color: #0d")  # alpha 13 at 95%
    settings_module.set_setting("terminal_transparency", 0)
    session._apply_background(session._page_background)
    assert session._bottom_edit.styleSheet().startswith(
        "background-color: #ff"
    )  # alpha 255: solid
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"junk")
    settings_module.set_setting("background_image", str(broken))
    session._apply_background(session._page_background)
    assert (
        session._bottom_edit.styleSheet() == "background-color: #e6e6e6;"
    )  # corrupt file: solid native-gray fallback

    # 11. Transparency + fit persist across a settings round-trip.
    settings_module.set_setting("background_image", img_path)
    settings_module.set_setting("background_fit", "fit")
    settings_module.set_setting("terminal_transparency", 40)
    assert load_background_settings() == (img_path, "fit", 40)
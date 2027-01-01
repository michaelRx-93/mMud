"""Unit tests: v0.3.0 background image + terminal transparency.

Settings tests redirect ``settings.json`` to a ``tmp_path`` (with a fresh
cache) so the real user config is never read or written.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QPixmap

import background
import settings as settings_module
from background import (
    BackgroundDialog,
    alpha_for_transparency,
    clamp_transparency,
    fit_rect,
    load_background_settings,
    load_pixmap,
    save_background_settings,
)


@pytest.fixture
def isolated_settings(qapp, tmp_path, monkeypatch):
    """settings.json redirected to tmp_path with a fresh cache."""
    monkeypatch.setattr(settings_module, "config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(settings_module, "_cache", None)
    yield tmp_path


# -- fit math ------------------------------------------------------------------


def test_fit_rect_stretch():
    assert fit_rect(100, 50, 200, 200, "stretch") == (0, 0, 200, 200)


def test_fit_rect_fill_covers_and_crops():
    # A 100x50 image in a 200x200 box: cover scale = 4 -> 400x200, centered
    # (the horizontal overflow is what "crop" means).
    assert fit_rect(100, 50, 200, 200, "fill") == (-100, 0, 400, 200)


def test_fit_rect_fit_letterboxes():
    # Contain scale = 2 -> 200x100, vertically centered.
    assert fit_rect(100, 50, 200, 200, "fit") == (0, 50, 200, 100)


def test_fit_rect_degenerate_inputs():
    assert fit_rect(0, 0, 200, 200, "fill") == (0, 0, 200, 200)
    assert fit_rect(100, 50, 0, 0, "fill") == (0, 0, 0, 0)


# -- transparency clamp ---------------------------------------------------------


def test_clamp_transparency():
    assert clamp_transparency(0) == 0
    assert clamp_transparency(95) == 95
    assert clamp_transparency(200) == 95  # readable-range cap
    assert clamp_transparency(-5) == 0
    assert clamp_transparency("40") == 40
    assert clamp_transparency(None) == background.DEFAULT_TRANSPARENCY
    assert clamp_transparency("abc") == background.DEFAULT_TRANSPARENCY


def test_alpha_for_transparency():
    assert alpha_for_transparency(0) == 255  # solid
    assert alpha_for_transparency(10) == 230  # readable default
    assert alpha_for_transparency(95) == 13  # ~5%: nearly see-through
    assert alpha_for_transparency(100) == 13  # clamped before converting


# -- pixmap loading (corrupt-file fallback) --------------------------------------


def test_load_pixmap_valid(tmp_path):
    pixmap = QPixmap(8, 8)
    pixmap.fill()
    path = str(tmp_path / "ok.png")
    assert pixmap.save(path)
    loaded = load_pixmap(path)
    assert loaded is not None
    assert loaded.width() == 8


def test_load_pixmap_corrupt_falls_back_to_none(tmp_path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"not a real image")
    assert load_pixmap(str(path)) is None


def test_load_pixmap_missing_and_empty():
    assert load_pixmap("/nonexistent/nope.png") is None
    assert load_pixmap("") is None


# -- settings persistence ---------------------------------------------------------


def test_settings_roundtrip(isolated_settings):
    save_background_settings("/tmp/x.png", "fit", 40)
    assert load_background_settings() == ("/tmp/x.png", "fit", 40)


def test_settings_defaults(isolated_settings):
    path, fit, transparency = load_background_settings()
    assert path == ""  # no image: the solid page color stays
    assert fit == "fill"
    assert transparency == 10  # readable default: mostly-solid page


def test_settings_bad_values_are_normalized(isolated_settings):
    settings_module.set_setting("background_fit", "sideways")
    settings_module.set_setting("terminal_transparency", 500)
    _path, fit, transparency = load_background_settings()
    assert fit == "fill"
    assert transparency == 95


def test_dialog_saves_settings(isolated_settings, qapp):
    dialog = BackgroundDialog()
    dialog._path_edit.setText(str(isolated_settings / "bg.png"))
    dialog._fit_combo.setCurrentIndex(1)  # fit
    dialog._slider.setValue(30)
    dialog.save()
    assert load_background_settings()[1:] == ("fit", 30)

# -- chrome vs page background (v0.4.0 fix) ─────────────────────────────────────


def test_paint_event_fills_chrome_and_splitter_separately(
    qapp, tmp_path, monkeypatch
):
    """The window chrome is painted with the app palette's Window color,
    while only the splitter (output) area carries the page background."""
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication

    import main_window as main_window_module

    monkeypatch.setattr(settings_module, "config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(settings_module, "_cache", None)
    pane = main_window_module.SessionWindow()
    pane._apply_background("#000000")
    pane.resize(400, 300)
    pane.show()

    calls = []

    class FakePainter:
        def __init__(self, widget):
            pass

        def fillRect(self, rect, color):
            calls.append((rect, color.name()))

        def end(self):
            pass

    monkeypatch.setattr(main_window_module, "QPainter", FakePainter)
    pane.paintEvent(None)

    assert len(calls) == 2
    chrome_rect, chrome_color = calls[0]
    splitter_rect, splitter_color = calls[1]
    # First fill: the whole window, in the app's chrome gray.
    assert chrome_color == QApplication.instance().palette().color(
        QPalette.Window
    ).name()
    assert chrome_rect.width() == pane.width()
    # Second fill: the splitter (output) area only, with the page background.
    assert splitter_color == "#000000"
    assert splitter_rect.getRect() == pane._splitter.geometry().getRect()

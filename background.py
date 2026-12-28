"""Session background image + terminal transparency (v0.3.0).

A user-chosen image (anime/bishoujo wallpaper etc.) is painted behind the
session pane; the output edits then get a translucent ``#AARRGGBB``
background so the image shows through the text.  The transparency slider
is clamped to a readable range (0-95%: the page can get nearly transparent
but never fully), and a missing or corrupt image file silently falls back
to the solid page color - the feature can never break a session.

Three fit modes: ``fill`` (cover the pane, crop the overflow), ``fit``
(whole image visible, letterboxed) and ``stretch`` (ignore proportions).
Settings live in ``settings.json`` (``background_image`` /
``background_fit`` / ``terminal_transparency``).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

import settings as user_settings
from i18n import tr

#: The supported fit modes (order = combo-box order).
FIT_MODES = ("fill", "fit", "stretch")

#: Transparency is a percentage 0-95: 0 keeps the page solid, 95 makes it
#: nearly see-through.  100 is deliberately unreachable - text must stay
#: readable ("clamped to a readable range").
MAX_TRANSPARENCY = 95
#: Readable starting point: the page stays mostly solid (the image is a
#: faint backdrop); slide up toward 95 to let more of the image through.
DEFAULT_TRANSPARENCY = 10


def clamp_transparency(value) -> int:
    """Coerce *value* to an int within the readable 0-95 range."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = DEFAULT_TRANSPARENCY
    return max(0, min(MAX_TRANSPARENCY, number))


def alpha_for_transparency(transparency: int) -> int:
    """The 0-255 stylesheet alpha for a transparency percentage."""
    return int(round(255 * (100 - clamp_transparency(transparency)) / 100))


def load_background_settings() -> tuple[str, str, int]:
    """ ``(image path, fit mode, transparency)`` with sane fallbacks."""
    path = str(user_settings.get_setting("background_image") or "").strip()
    fit = str(user_settings.get_setting("background_fit") or "fill")
    if fit not in FIT_MODES:
        fit = "fill"
    transparency = clamp_transparency(
        user_settings.get_setting("terminal_transparency")
    )
    return path, fit, transparency


def save_background_settings(path: str, fit: str, transparency: int) -> None:
    """Persist the three background preferences (best effort)."""
    user_settings.set_setting("background_image", path.strip())
    user_settings.set_setting(
        "background_fit", fit if fit in FIT_MODES else "fill"
    )
    user_settings.set_setting(
        "terminal_transparency", clamp_transparency(transparency)
    )


def load_pixmap(path: str) -> Optional[QPixmap]:
    """Load *path* as a pixmap; ``None`` when missing or corrupt.

    Qt hands back a null pixmap for unreadable files, which is exactly the
    fallback signal: the caller keeps the solid page color.
    """
    if not path:
        return None
    pixmap = QPixmap(path)
    return pixmap if not pixmap.isNull() else None


def fit_rect(
    image_width: int,
    image_height: int,
    box_width: int,
    box_height: int,
    mode: str,
) -> tuple[int, int, int, int]:
    """Target rectangle ``(x, y, w, h)`` for drawing the image in a box.

    Pure math (no Qt), so every mode is unit-testable:

    * ``stretch`` - exactly the box, proportions ignored.
    * ``fill``    - scaled to *cover* the box; the overflow lands outside
      it (negative offsets / oversized w,h) and is clipped by the painter.
    * ``fit``     - scaled to *contain* the whole image, centered
      (letterboxed).
    """
    if image_width <= 0 or image_height <= 0:
        return (0, 0, box_width, box_height)
    if box_width <= 0 or box_height <= 0:
        return (0, 0, box_width, box_height)
    if mode == "stretch":
        return (0, 0, box_width, box_height)
    if mode == "fill":
        scale = max(box_width / image_width, box_height / image_height)
    else:  # "fit" (and anything unknown: safest mode)
        scale = min(box_width / image_width, box_height / image_height)
    width = int(image_width * scale)
    height = int(image_height * scale)
    x = (box_width - width) // 2
    y = (box_height - height) // 2
    return (x, y, width, height)


class BackgroundDialog(QDialog):
    """Configure the background image, fit mode and terminal transparency."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Background Image"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        path, fit, transparency = load_background_settings()

        self._path_edit = QLineEdit(path)
        browse_button = QPushButton(tr("Browse..."))
        clear_button = QPushButton(tr("Clear"))
        file_row = QHBoxLayout()
        file_row.addWidget(self._path_edit, stretch=1)
        file_row.addWidget(browse_button)
        file_row.addWidget(clear_button)
        form.addRow(tr("Image file:"), file_row)

        self._fit_combo = QComboBox()
        for mode, label in (
            ("fill", tr("Fill (cover, crop)")),
            ("fit", tr("Fit (whole image)")),
            ("stretch", tr("Stretch")),
        ):
            self._fit_combo.addItem(label, mode)
        index = self._fit_combo.findData(fit)
        self._fit_combo.setCurrentIndex(index if index >= 0 else 0)
        form.addRow(tr("Fit mode:"), self._fit_combo)

        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(0, MAX_TRANSPARENCY)
        self._slider.setValue(transparency)
        self._value_label = QLabel(f"{transparency}%")
        slider_row = QHBoxLayout()
        slider_row.addWidget(self._slider, stretch=1)
        slider_row.addWidget(self._value_label)
        form.addRow(tr("Terminal transparency:"), slider_row)
        self._slider.valueChanged.connect(
            lambda value: self._value_label.setText(f"{value}%")
        )

        browse_button.clicked.connect(self._on_browse)
        clear_button.clicked.connect(self._path_edit.clear)

        bottom = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        layout.addWidget(bottom)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _on_browse(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            tr("Select background image"),
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
        )
        if chosen:
            self._path_edit.setText(chosen)

    def save(self) -> None:
        save_background_settings(
            self._path_edit.text().strip(),
            str(self._fit_combo.currentData()),
            self._slider.value(),
        )
"""Personal appearance settings: output font family, size and colour.

The user's preferred font family, point size and text colour are saved
to ``appearance.json`` and applied to every session pane (both output
pages and the command box).  An empty family, a zero size or an empty
colour means "system default" / "automatic" (the page-contrast default
the client would otherwise pick).  Server-chosen ANSI colours always
win over the personal text colour.
"""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass
from typing import Optional

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from profiles import config_dir, write_private_json

#: Smallest / largest point size offered by the dialog.
MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 72


@dataclass
class Appearance:
    """One saved personal-appearance preference set."""

    font_family: str = ""  # "" = system default
    font_size: int = 0  # 0 = system default
    text_color: str = ""  # "" = automatic (page-contrast default)


def appearance_path() -> str:
    return os.path.join(config_dir(), "appearance.json")


def load_appearance() -> Appearance:
    """Read the saved appearance (missing or corrupt file = defaults)."""
    try:
        with open(appearance_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return Appearance()
    if not isinstance(raw, dict):
        return Appearance()
    try:
        size = int(raw.get("font_size", 0))
    except (TypeError, ValueError):
        size = 0
    return Appearance(
        font_family=str(raw.get("font_family", "")),
        font_size=max(0, min(MAX_FONT_SIZE, size)),
        text_color=str(raw.get("text_color", "")),
    )


def save_appearance(appearance: Appearance) -> None:
    try:
        write_private_json(appearance_path(), dataclasses.asdict(appearance))
    except OSError:
        pass


def build_font(appearance: Appearance) -> Optional[QFont]:
    """The QFont for *appearance*, or ``None`` when all is default."""
    if not appearance.font_family and not appearance.font_size:
        return None
    font = QFont()
    if appearance.font_family:
        font.setFamily(appearance.font_family)
    if appearance.font_size:
        font.setPointSize(appearance.font_size)
    return font


class FontDialog(QDialog):
    """Pick the personal font family, size and text colour."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Font"))
        saved = load_appearance()
        self._chosen_color = saved.text_color or "#e8e8e8"

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._family_combo = QFontComboBox()
        self._family_combo.addItem(tr("(System default)"))
        if saved.font_family:
            self._family_combo.setCurrentFont(QFont(saved.font_family))
        form.addRow(tr("Font:"), self._family_combo)

        self._size_check = QCheckBox(tr("Use system default size"))
        self._size_check.setChecked(saved.font_size == 0)
        self._size_spin = QSpinBox()
        self._size_spin.setRange(MIN_FONT_SIZE, MAX_FONT_SIZE)
        self._size_spin.setValue(saved.font_size or 12)
        self._size_spin.setEnabled(saved.font_size > 0)
        self._size_check.toggled.connect(
            lambda checked: self._size_spin.setEnabled(not checked)
        )
        size_widget = QWidget()
        size_layout = QHBoxLayout(size_widget)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.addWidget(self._size_check)
        size_layout.addWidget(self._size_spin)
        size_layout.addStretch(1)
        form.addRow(tr("Size:"), size_widget)

        self._color_check = QCheckBox(tr("Automatic colour"))
        self._color_check.setChecked(not saved.text_color)
        self._color_button = QPushButton(tr("Pick colour..."))
        self._color_button.setEnabled(bool(saved.text_color))
        self._color_preview = QLabel()
        self._color_preview.setFixedSize(48, 20)
        self._color_button.clicked.connect(self._pick_color)
        self._color_check.toggled.connect(self._refresh_color_preview)
        color_widget = QWidget()
        color_layout = QHBoxLayout(color_widget)
        color_layout.setContentsMargins(0, 0, 0, 0)
        color_layout.addWidget(self._color_check)
        color_layout.addWidget(self._color_button)
        color_layout.addWidget(self._color_preview)
        color_layout.addStretch(1)
        form.addRow(tr("Text colour:"), color_widget)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._refresh_color_preview()

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._chosen_color), self, tr("Text colour:")
        )
        if color.isValid():
            self._chosen_color = color.name()
            self._refresh_color_preview()

    def _refresh_color_preview(self) -> None:
        automatic = self._color_check.isChecked()
        self._color_button.setEnabled(not automatic)
        swatch = "#8a8a8a" if automatic else self._chosen_color
        self._color_preview.setStyleSheet(
            f"background-color: {swatch}; border: 1px solid #8a8a8a;"
        )

    def appearance(self) -> Appearance:
        family = (
            ""
            if self._family_combo.currentIndex() == 0
            else self._family_combo.currentFont().family()
        )
        size = 0 if self._size_check.isChecked() else self._size_spin.value()
        color = "" if self._color_check.isChecked() else self._chosen_color
        return Appearance(font_family=family, font_size=size, text_color=color)

    def save(self) -> None:
        save_appearance(self.appearance())
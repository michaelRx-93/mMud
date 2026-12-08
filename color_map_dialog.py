"""Foreground color mapping dialog, modelled on zMUD's Foreground Mapping.

A 16-swatch grid (0-7 normal, 8-15 bright) for the dark or light page
palette.  Clicking a swatch picks a new color with QColorDialog;
"Reverse Bright/Dim" and "Set colors to default" are provided; Apply/OK
persist the mapping to ``colors.json`` so every session picks it up.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ansi_parser import (
    DARK_FOREGROUND_COLORS,
    FOREGROUND_COLORS,
    reset_color_map,
    save_color_map,
)
from i18n import tr


class ColorMapDialog(QDialog):
    """Edit the 16 foreground ANSI colors for one theme."""

    def __init__(
        self,
        dark: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Foreground Mapping"))
        self._dark = dark

        root = QVBoxLayout(self)
        self._theme_combo = QComboBox()
        self._theme_combo.addItems([tr("Dark page"), tr("Light page")])
        self._theme_combo.setCurrentIndex(0 if dark else 1)
        root.addWidget(self._theme_combo)

        grid = QGridLayout()
        self._swatches: list[QPushButton] = []
        for index in range(16):
            row, col = divmod(index, 8)
            label = QLabel(str(index))
            label.setAlignment(Qt.AlignCenter)
            grid.addWidget(label, row * 2, col)
            button = QPushButton()
            button.setFixedSize(52, 36)
            button.clicked.connect(lambda _checked, i=index: self._pick(i))
            grid.addWidget(button, row * 2 + 1, col)
            self._swatches.append(button)
        root.addLayout(grid)

        tools = QHBoxLayout()
        reverse = QPushButton(tr("Reverse Bright/Dim"))
        default = QPushButton(tr("Set colors to default"))
        tools.addWidget(reverse)
        tools.addWidget(default)
        root.addLayout(tools)
        reverse.clicked.connect(self._reverse)
        default.clicked.connect(self._reset)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        apply_button = QPushButton(tr("Apply"))
        ok_button = QPushButton(tr("OK"))
        cancel_button = QPushButton(tr("Cancel"))
        bottom.addWidget(apply_button)
        bottom.addWidget(ok_button)
        bottom.addWidget(cancel_button)
        root.addLayout(bottom)
        apply_button.clicked.connect(save_color_map)
        ok_button.clicked.connect(self._on_ok)
        cancel_button.clicked.connect(self.reject)

        self._theme_combo.currentIndexChanged.connect(self._refresh)
        self._refresh()

    # -- internals -----------------------------------------------------------

    def _map(self) -> dict[int, str]:
        return DARK_FOREGROUND_COLORS if self._dark else FOREGROUND_COLORS

    def _code(self, index: int) -> int:
        """Dialog row index (0-15) -> ANSI SGR code (30-37 / 90-97)."""
        return 30 + index if index < 8 else 90 + (index - 8)

    def _refresh(self) -> None:
        self._dark = self._theme_combo.currentIndex() == 0
        for index, button in enumerate(self._swatches):
            button.setStyleSheet(
                f"background-color: {self._map().get(self._code(index), '#000000')};"
            )

    def _pick(self, index: int) -> None:
        code = self._code(index)
        color = QColorDialog.getColor(
            QColor(self._map().get(code, "#000000")), self
        )
        if color.isValid():
            self._map()[code] = color.name()
            self._refresh()

    def _reverse(self) -> None:
        mapping = self._map()
        for index in range(8):
            normal, bright = 30 + index, 90 + index
            mapping[normal], mapping[bright] = mapping[bright], mapping[normal]
        self._refresh()

    def _reset(self) -> None:
        reset_color_map(self._dark)
        self._refresh()

    def _on_ok(self) -> None:
        save_color_map()
        self.accept()
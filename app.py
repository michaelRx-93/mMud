"""mMud entry point.

Builds the QApplication with the light-gray chrome, a stylish painted
"M" window icon, and shows the main window.  Run with::

    python app.py
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication

from ansi_parser import load_color_map
from frame_window import MudFrame
import i18n
import meta

_WINDOW = QColor(0xE6, 0xE6, 0xE6)  # light gray chrome
_TEXT = QColor(0x1A, 0x1A, 0x1A)
_BASE = QColor(0xF2, 0xF2, 0xF2)
_BUTTON = QColor(0xDC, 0xDC, 0xDC)


def build_app_icon(size: int = 256) -> QIcon:
    """Paint a stylish uppercase "M" icon (no binary asset needed).

    A rounded dark-slate plate with a cyan-to-violet gradient border and a
    bold gradient "M", rendered at *size* pixels so the iconset/.ico contain
    real pixels at each size (not one 256px image stretched everywhere).
    """
    s = size / 256.0
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)

    # Plate: rounded dark rectangle with a subtle vertical gradient.
    plate = QLinearGradient(0, 0, 0, size)
    plate.setColorAt(0.0, QColor("#232a36"))
    plate.setColorAt(1.0, QColor("#0b0f16"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(plate))
    painter.drawRoundedRect(int(10 * s), int(10 * s), int(236 * s), int(236 * s), int(52 * s), int(52 * s))

    # Border: thin cyan gradient stroke.
    border = QLinearGradient(0, 0, size, size)
    border.setColorAt(0.0, QColor("#56d4dd"))
    border.setColorAt(1.0, QColor("#d2a8ff"))
    pen = QPen()
    pen.setBrush(QBrush(border))
    pen.setWidth(max(1, int(6 * s)))
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(int(10 * s), int(10 * s), int(236 * s), int(236 * s), int(52 * s), int(52 * s))

    # The M itself: bold, filled with the same cyan-to-violet gradient.
    fill = QLinearGradient(0, int(40 * s), 0, int(220 * s))
    fill.setColorAt(0.0, QColor("#7ee787"))
    fill.setColorAt(0.5, QColor("#56d4dd"))
    fill.setColorAt(1.0, QColor("#d2a8ff"))
    font = painter.font()
    font.setPixelSize(int(170 * s))
    font.setBold(True)
    font.setWeight(QFont.Weight.Black)
    painter.setFont(font)
    m_pen = QPen()
    m_pen.setBrush(QBrush(fill))
    painter.setPen(m_pen)
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "M")
    painter.end()
    return QIcon(pixmap)


def build_palette() -> QPalette:
    """Return a light-gray QPalette so widgets match on Windows and macOS."""
    palette = QPalette()
    palette.setColor(QPalette.Window, _WINDOW)
    palette.setColor(QPalette.WindowText, _TEXT)
    palette.setColor(QPalette.Base, _BASE)
    palette.setColor(QPalette.AlternateBase, _WINDOW)
    palette.setColor(QPalette.Text, _TEXT)
    palette.setColor(QPalette.Button, _BUTTON)
    palette.setColor(QPalette.ButtonText, _TEXT)
    palette.setColor(QPalette.BrightText, QColor(0xC0, 0x39, 0x2B))
    palette.setColor(QPalette.Highlight, QColor(0x9E, 0x9E, 0x9E))
    palette.setColor(QPalette.HighlightedText, _TEXT)
    return palette


def main() -> int:
    i18n.load_language()  # persisted GUI language, if any
    load_color_map()  # user-edited foreground mapping, if saved
    app = QApplication(sys.argv)
    app.setApplicationName("mMud")
    app.setApplicationVersion(meta.VERSION)
    app.setWindowIcon(build_app_icon())
    app.setStyle("Fusion")  # identical look on Windows 11 and macOS
    app.setPalette(build_palette())
    # Pin the chrome to light gray; the output page color is owned by each
    # session window (user-changeable, default black).
    app.setStyleSheet(
        "QLineEdit#commandInput { background-color: #F2F2F2; color: #1A1A1A;"
        " padding: 4px; }"
        "QStatusBar { background-color: #E6E6E6; color: #1A1A1A; }"
        "QToolBar { background-color: #E6E6E6; border: none; }"
    )
    window = MudFrame()
    window.show()
    # Launch opens the profile database, not a session window: deferred by
    # one event-loop turn so the frame is on screen behind the dialog.
    QTimer.singleShot(0, window.open_startup_profiles)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
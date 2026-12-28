"""Render the Microsoft Store listing logo images.

Produces the artwork Partner Center asks for on the *Store listing* tab:
9:16 poster art, 1:1 box art and the square app-tile icons.  Everything is
re-painted from the same brand palette as ``app.build_app_icon`` (dark slate
plate, cyan-to-violet border, gradient "M") so the Store art matches the app
icon exactly, at crisp high resolution.

Outputs go to ``store-logos/`` (git-ignored).  Run from the project root with
a venv that has PySide6 installed::

    python tools/make_store_logos.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication

#: Brand palette, mirroring app.build_app_icon().
PLATE_TOP = QColor("#232a36")
PLATE_BOT = QColor("#0b0f16")
BORDER_A = QColor("#56d4dd")
BORDER_B = QColor("#d2a8ff")
M_TOP = QColor("#7ee787")
M_MID = QColor("#56d4dd")
M_BOT = QColor("#d2a8ff")

#: (filename, width, height) for every image Partner Center accepts.
TARGETS = [
    ("mMud-store-poster-1440x2160.png", 1440, 2160),   # 9:16 poster art
    ("mMud-store-box-2160x2160.png", 2160, 2160),      # 1:1 box art
    ("mMud-store-tile-300x300.png", 300, 300),         # app tile icon
    ("mMud-store-tile-150x150.png", 150, 150),
    ("mMud-store-tile-71x71.png", 71, 71),
]


def draw_icon(painter: QPainter, size: int) -> None:
    """Paint the app icon (plate + border + gradient M) into a ``size`` box."""
    s = float(size)
    margin = s * 10 / 256
    side = s * 236 / 256
    radius = s * 52 / 256

    plate = QLinearGradient(0, 0, 0, s)
    plate.setColorAt(0.0, PLATE_TOP)
    plate.setColorAt(1.0, PLATE_BOT)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(plate))
    painter.drawRoundedRect(margin, margin, side, side, radius, radius)

    border = QLinearGradient(0, 0, s, s)
    border.setColorAt(0.0, BORDER_A)
    border.setColorAt(1.0, BORDER_B)
    pen = QPen()
    pen.setBrush(QBrush(border))
    pen.setWidthF(s * 6 / 256)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(margin, margin, side, side, radius, radius)

    fill = QLinearGradient(0, s * 40 / 256, 0, s * 220 / 256)
    fill.setColorAt(0.0, M_TOP)
    fill.setColorAt(0.5, M_MID)
    fill.setColorAt(1.0, M_BOT)
    font = painter.font()
    font.setPixelSize(int(s * 170 / 256))
    font.setBold(True)
    font.setWeight(QFont.Weight.Black)
    painter.setFont(font)
    m_pen = QPen()
    m_pen.setBrush(QBrush(fill))
    painter.setPen(m_pen)
    painter.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, "M")


def render_icon(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    draw_icon(painter, size)
    painter.end()
    return pixmap


def render_poster(width: int, height: int) -> QPixmap:
    """Dark branded background, soft cyan/violet glow, centred app icon."""
    pixmap = QPixmap(width, height)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    bg = QLinearGradient(0, 0, 0, height)
    bg.setColorAt(0.0, QColor("#141b26"))
    bg.setColorAt(1.0, QColor("#0b0f16"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(bg))
    painter.drawRect(0, 0, width, height)

    # Soft radial glow behind the icon, brand cyan -> violet, fading out.
    icon_side = int(min(width, height) * 0.42)
    cx, cy = width // 2, height // 2
    glow = QRadialGradient(cx, cy, icon_side * 1.6)
    glow.setColorAt(0.0, QColor(BORDER_A.red(), BORDER_A.green(), BORDER_A.blue(), 70))
    glow.setColorAt(0.55, QColor(BORDER_B.red(), BORDER_B.green(), BORDER_B.blue(), 26))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.setBrush(QBrush(glow))
    painter.drawRect(0, 0, width, height)

    icon = render_icon(icon_side)
    painter.drawPixmap(cx - icon_side // 2, cy - icon_side // 2, icon)
    painter.end()
    return pixmap


def main() -> None:
    QApplication([])
    out_dir = os.path.join(ROOT, "store-logos")
    os.makedirs(out_dir, exist_ok=True)
    for name, w, h in TARGETS:
        if (w, h) == (300, 300) or (w, h) == (150, 150) or (w, h) == (71, 71):
            pixmap = render_icon(w)
        else:
            pixmap = render_poster(w, h)
        path = os.path.join(out_dir, name)
        pixmap.save(path)
        print(f"wrote {name} ({w}x{h})")


if __name__ == "__main__":
    main()
"""RTT estimation and the green->red latency bar (v0.4.0).

The MUD protocol has no ping of its own and ICMP is commonly filtered
(saint.muds.uk does), so the round-trip time is estimated the way the
player feels it: from the moment a command is sent to the moment the
first server text arrives.  :class:`RttMeter` keeps the latest sample;
:class:`RttBar` renders it on a 10 ms (green, left) to 2000 ms (red,
right) scale - the fill only shows up to the current latency, so a
fast link reads deep green and a slow one deep green -> light green ->
yellow -> orange -> red.
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QLinearGradient, QColor, QPainter
from PySide6.QtWidgets import QWidget

#: The bar's scale: left edge and right edge, in milliseconds.
MIN_MS = 10.0
MAX_MS = 2000.0


class RttMeter:
    """Sent -> first-response timing; the value is the latest sample (ms)."""

    def __init__(self) -> None:
        self._pending: Optional[float] = None
        self._value: Optional[float] = None

    def note_send(self) -> None:
        """Arm the meter: the next server text completes one sample."""
        self._pending = time.perf_counter()

    def note_text(self) -> None:
        """Record the sample when server text arrives (when armed)."""
        if self._pending is not None:
            self._value = (time.perf_counter() - self._pending) * 1000.0
            self._pending = None

    @property
    def value(self) -> Optional[float]:
        """The most recent sample in ms, or ``None`` before the first."""
        return self._value

    def reset(self) -> None:
        """Forget the pending arm and the last sample (on disconnect)."""
        self._pending = None
        self._value = None


class RttBar(QWidget):
    """A taller meter: deep green (fast) on the left, red (slow) on the right.

    The fill is clipped to the current latency, so the bar only shows
    the colors up to that point: a fast link reads deep green, ~500 ms
    reads deep green -> light green -> yellow, ~1000 ms reads
    deep green -> light green -> yellow -> orange -> red.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(54)  # 3x the original 18 px
        self._ms: Optional[float] = None

    def set_value(self, ms: Optional[float]) -> None:
        """Show *ms* (``None`` renders the idle "RTT --" state)."""
        self._ms = ms
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        try:
            width = self.width()
            height = self.height()
            track_h = 30
            track_y = (height - track_h) // 2
            # The track: a dim neutral strip (the color only shows up to
            # the current latency, painted over the left part of it).
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#d0d0d0"))
            painter.drawRoundedRect(0, track_y, width, track_h, 15, 15)
            painter.setPen(QColor("#222222"))
            if self._ms is None:
                painter.drawText(
                    self.rect(), Qt.AlignRight | Qt.AlignVCenter, "RTT --"
                )
                return
            clamped = max(MIN_MS, min(MAX_MS, self._ms))
            span = max(1, width - 4)
            x = 2 + int((clamped - MIN_MS) / (MAX_MS - MIN_MS) * span)
            # The fill: an absolute gradient (anchored to the full scale,
            # deep green at the left edge through red at the right edge),
            # clipped to the current latency.
            gradient = QLinearGradient(0, 0, width, 0)
            gradient.setColorAt(0.0, QColor("#2ecc40"))   # deep green (10 ms)
            gradient.setColorAt(0.12, QColor("#7ee081"))  # light green (~250 ms)
            gradient.setColorAt(0.245, QColor("#ffdc00"))  # yellow (~500 ms)
            gradient.setColorAt(0.37, QColor("#ff8c00"))  # orange (~750 ms)
            gradient.setColorAt(0.497, QColor("#ff4136"))  # red (~1000 ms)
            painter.setClipRect(0, 0, x, height)
            painter.setPen(Qt.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(0, track_y, width, track_h, 15, 15)
            painter.setClipping(False)
            # The needle at the current latency.
            painter.setPen(QColor("#111111"))
            painter.drawLine(x, track_y - 6, x, track_y + track_h + 6)
            painter.setPen(QColor("#222222"))
            painter.drawText(
                self.rect(),
                Qt.AlignRight | Qt.AlignVCenter,
                f"RTT {self._ms:.0f} ms",
            )
        finally:
            painter.end()

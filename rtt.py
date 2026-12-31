"""RTT estimation and the green->red latency bar (v0.4.0).

The MUD protocol has no ping of its own and ICMP is commonly filtered
(saint.muds.uk does), so the round-trip time is estimated the way the
player feels it: from the moment a command is sent to the moment the
first server text arrives.  :class:`RttMeter` keeps the latest sample;
:class:`RttBar` renders it on a 10 ms (green, left) to 2000 ms (red,
right) gradient track above the command input.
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
    """A thin meter: green (fast) on the left, red (slow) on the right."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(18)
        self._ms: Optional[float] = None

    def set_value(self, ms: Optional[float]) -> None:
        """Show *ms* (``None`` renders the idle "RTT --" state)."""
        self._ms = ms
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        try:
            width = self.width()
            # The track: green -> yellow -> red across the full width.
            gradient = QLinearGradient(0, 0, width, 0)
            gradient.setColorAt(0.0, QColor("#2ecc40"))
            gradient.setColorAt(0.5, QColor("#ffdc00"))
            gradient.setColorAt(1.0, QColor("#ff4136"))
            painter.setPen(Qt.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(0, 6, width, 6, 3, 3)
            painter.setPen(QColor("#222222"))
            if self._ms is None:
                painter.drawText(
                    self.rect(), Qt.AlignRight | Qt.AlignVCenter, "RTT --"
                )
                return
            clamped = max(MIN_MS, min(MAX_MS, self._ms))
            span = max(1, width - 4)
            x = 2 + int((clamped - MIN_MS) / (MAX_MS - MIN_MS) * span)
            painter.setPen(QColor("#111111"))
            painter.drawLine(x, 1, x, 17)  # the needle
            painter.setPen(QColor("#222222"))
            painter.drawText(
                self.rect(),
                Qt.AlignRight | Qt.AlignVCenter,
                f"RTT {self._ms:.0f} ms",
            )
        finally:
            painter.end()
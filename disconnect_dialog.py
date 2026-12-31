"""The four-choice dialog shown when the server drops the link (v0.4.0).

A profile/character dropdown plus three actions - reconnect / close this
session window / close the program - and a visible countdown: when the
15 s runs out, or the dialog is dismissed without a choice, the default
action reconnects the same session (zMUD-style, per the v0.4.0 design).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from i18n import tr
from profiles import Profile


class DisconnectDialog(QDialog):
    """What to do after an unexpected disconnect.

    :meth:`action` resolves to :attr:`RECONNECT` (the default - the
    countdown expiry and a dismissal both land here), :attr:`CLOSE_WINDOW`
    or :attr:`QUIT`, depending on what the user pressed.
    """

    RECONNECT = "reconnect"
    CLOSE_WINDOW = "close_window"
    QUIT = "quit"

    def __init__(
        self,
        parent=None,
        profiles: Optional[list[Profile]] = None,
        current: Optional[Profile] = None,
        interval_seconds: int = 15,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Connection lost"))
        self._action = self.RECONNECT  # the default: expiry reconnects
        layout = QVBoxLayout(self)

        hint = QLabel(tr("The server closed the connection."))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # The dropdown of saved profiles/characters; the current one is
        # preselected when it is in the list.
        combo_row = QHBoxLayout()
        combo_row.addWidget(QLabel(tr("Connect to:")))
        self._combo = QComboBox()
        for profile in profiles or []:
            title = profile.title or profile.character or "(untitled)"
            character = f" - {profile.character}" if profile.character else ""
            self._combo.addItem(f"{title}{character}", profile)
        selected = 0
        for index in range(self._combo.count()):
            if self._combo.itemData(index) is current:
                selected = index
                break
        self._combo.setCurrentIndex(selected)
        combo_row.addWidget(self._combo, stretch=1)
        layout.addLayout(combo_row)

        buttons = QHBoxLayout()
        self._reconnect_button = QPushButton(tr("Reconnect"))
        self._close_window_button = QPushButton(
            tr("Close this session window")
        )
        self._quit_button = QPushButton(tr("Close program"))
        buttons.addWidget(self._reconnect_button)
        buttons.addWidget(self._close_window_button)
        buttons.addWidget(self._quit_button)
        layout.addLayout(buttons)
        self._reconnect_button.clicked.connect(
            lambda: self._choose(self.RECONNECT)
        )
        self._close_window_button.clicked.connect(
            lambda: self._choose(self.CLOSE_WINDOW)
        )
        self._quit_button.clicked.connect(lambda: self._choose(self.QUIT))

        # The countdown: at zero the default action (reconnect) runs.
        self._countdown_label = QLabel()
        layout.addWidget(self._countdown_label)
        self._remaining = max(1, interval_seconds)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._update_countdown()
        self._timer.start()

    # -- resolution -----------------------------------------------------------

    def action(self) -> str:
        """The chosen action (see the class constants)."""
        return self._action

    def _choose(self, action: str) -> None:
        self._action = action
        self._timer.stop()
        self.accept()

    def reject(self) -> None:
        """X / Escape: the default (reconnect) stands - stop the countdown."""
        self._timer.stop()
        super().reject()

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            self._action = self.RECONNECT
            self._timer.stop()
            self.accept()
        else:
            self._update_countdown()

    def _update_countdown(self) -> None:
        self._countdown_label.setText(
            tr("Auto-reconnect in {seconds}s...", seconds=self._remaining)
        )
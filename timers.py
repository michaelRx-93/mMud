"""zMUD-style repeat timers.

Each timer counts down from its configured number of seconds; when it
reaches zero its command(s) are sent and the countdown starts again from
the same interval - the zMUD timer behaviour.  The configuration is
shared by every session pane (``timers.json``), but each pane runs its
own copy of the timers, started and stopped from the timer bar above its
command box.
"""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from profiles import config_dir, write_private_json

#: Largest interval accepted (seconds); guards against typos.
MAX_SECONDS = 24 * 3600


@dataclass
class TimerSpec:
    """One configured repeat timer."""

    name: str = ""
    seconds: int = 30
    command: str = ""  # ";"-separated commands sent when the timer fires
    enabled: bool = True


def timers_path() -> str:
    return os.path.join(config_dir(), "timers.json")


def load_timers() -> list[TimerSpec]:
    """Read timer specs (missing or corrupt file = ``[]``)."""
    try:
        with open(timers_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    specs: list[TimerSpec] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            seconds = int(item.get("seconds", 30))
        except (TypeError, ValueError):
            seconds = 30
        specs.append(
            TimerSpec(
                name=str(item.get("name", "")),
                seconds=max(1, min(MAX_SECONDS, seconds)),
                command=str(item.get("command", "")),
                enabled=bool(item.get("enabled", True)),
            )
        )
    return specs


def save_timers(specs: list[TimerSpec]) -> None:
    try:
        write_private_json(
            timers_path(), [dataclasses.asdict(spec) for spec in specs]
        )
    except OSError:
        pass


class _TimerEntry:
    """One live timer: its row widgets and countdown state."""

    def __init__(self, spec: TimerSpec, bar: "TimerBar") -> None:
        self.spec = spec
        self.bar = bar
        self.remaining = spec.seconds
        self.running = False

        self.row = QWidget(bar)
        row_layout = QHBoxLayout(self.row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.toggle = QPushButton(tr("Start"))
        self.toggle.setCheckable(True)
        self.toggle.setFixedWidth(64)
        self.toggle.toggled.connect(self._on_toggled)
        self.name_label = QLabel(spec.name)
        self.count_label = QLabel(f"{self.remaining}s")
        row_layout.addWidget(self.toggle)
        row_layout.addWidget(self.name_label)
        row_layout.addWidget(self.count_label)
        row_layout.addStretch(1)

    def _on_toggled(self, checked: bool) -> None:
        self.running = checked
        self.toggle.setText(tr("Stop") if checked else tr("Start"))
        if checked:
            self.remaining = self.spec.seconds
            self.count_label.setText(f"{self.remaining}s")
        self.bar._update_tick()

    def tick(self) -> None:
        """One second elapsed: count down, fire at zero, restart."""
        if not self.running:
            return
        self.remaining -= 1
        if self.remaining <= 0:
            self.remaining = self.spec.seconds
            if self.spec.command.strip() and self.bar.fire_handler is not None:
                self.bar.fire_handler(self.spec)
        self.count_label.setText(f"{self.remaining}s")


class TimerBar(QWidget):
    """One-timer-at-a-time repeat timers with a selector and an add button.

    The bar is compact: a header row with a dropdown on the left (which
    timer is shown) and a "+" button on the right (add another timer),
    then the selected timer's row (Start/Stop, name, live countdown).
    Every configured timer keeps ticking - only the selected one is
    displayed - so hidden timers still fire, exactly like zMUD timers.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        #: Called with the spec every time a timer reaches zero.
        self.fire_handler: Optional[Callable[[TimerSpec], None]] = None
        self._entries: list[_TimerEntry] = []
        self._selected = 0

        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(2)

        # Header: the selector on the left, "+" on the right.
        self._selector = QComboBox(self)
        self._selector.setFixedHeight(28)
        self._selector.setToolTip(tr("Select a timer"))
        self._selector.currentIndexChanged.connect(self._on_selector_changed)
        self._add_button = QPushButton("+", self)
        self._add_button.setFixedSize(32, 28)
        self._add_button.setToolTip(tr("Add a timer"))
        self._add_button.clicked.connect(self._on_add)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        header.addWidget(self._selector, stretch=1)
        header.addWidget(self._add_button)
        self._box.addLayout(header)

        # Body: the selected timer's row (Start/Stop + name + countdown).
        self._body = QHBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(8)
        self._box.addLayout(self._body)

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)
        self.reload()

    def reload(self) -> None:
        """Rebuild the bar from ``timers.json`` (called after saves)."""
        self._tick.stop()
        for entry in self._entries:
            entry.row.deleteLater()
        self._entries = []
        self._selector.blockSignals(True)
        self._selector.clear()
        for spec in load_timers():
            if not spec.enabled:
                continue
            entry = _TimerEntry(spec, self)
            self._entries.append(entry)
            self._selector.addItem(spec.name or f"{spec.seconds}s")
        if self._selected >= len(self._entries):
            self._selected = max(0, len(self._entries) - 1)
        if self._selector.count():
            self._selector.setCurrentIndex(self._selected)
        self._selector.blockSignals(False)
        self._refresh_body()
        self.setVisible(bool(self._entries))

    def refresh_labels(self) -> None:
        """Re-translate the Start/Stop buttons after a language switch."""
        for entry in self._entries:
            entry.toggle.setText(tr("Stop") if entry.running else tr("Start"))
        self._add_button.setToolTip(tr("Add a timer"))
        self._selector.setToolTip(tr("Select a timer"))

    def _on_selector_changed(self, index: int) -> None:
        self._selected = index
        self._refresh_body()

    def _refresh_body(self) -> None:
        """Show only the selected timer's row (the others stay hidden)."""
        while self._body.count():
            item = self._body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setVisible(False)
        for entry in self._entries:
            entry.row.setVisible(False)
        if not self._entries:
            self._update_tick()
            return
        entry = self._entries[self._selected]
        self._body.addWidget(entry.row)
        entry.row.setVisible(True)
        self._update_tick()

    def _on_add(self) -> None:
        """Add a new timer (the bar then selects it)."""
        dialog = AddTimerDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        spec = dialog.spec()
        if spec is None:
            return
        specs = load_timers()
        specs.append(spec)
        save_timers(specs)
        self.reload()
        if self._selector.count():
            self._selector.setCurrentIndex(self._selector.count() - 1)

    def _on_tick(self) -> None:
        for entry in self._entries:
            entry.tick()

    def _update_tick(self) -> None:
        """Run the 1 s tick while any timer is running, else stop it."""
        if any(entry.running for entry in self._entries):
            self._tick.start()
        else:
            self._tick.stop()


class AddTimerDialog(QDialog):
    """Add one repeat timer: name, seconds, command (enabled by default)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Add timer"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._name = QLineEdit()
        self._seconds = QLineEdit("30")
        self._command = QLineEdit()
        form.addRow(tr("Name"), self._name)
        form.addRow(tr("Seconds"), self._seconds)
        form.addRow(tr("Command"), self._command)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def spec(self) -> Optional[TimerSpec]:
        """The new timer spec, or ``None`` for an empty row."""
        name = self._name.text().strip()
        command = self._command.text().strip()
        if not name and not command:
            return None
        try:
            seconds = int(self._seconds.text())
        except ValueError:
            seconds = 30
        seconds = max(1, min(MAX_SECONDS, seconds))
        return TimerSpec(
            name=name or f"{seconds}s",
            seconds=seconds,
            command=command,
            enabled=True,
        )


class TimerDialog(QDialog):
    """Configure the repeat timers: enabled, name, seconds, command."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Timers"))
        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            [tr("Enabled"), tr("Name"), tr("Seconds"), tr("Command")]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for spec in load_timers():
            self._add_row(spec.name, spec.seconds, spec.command, spec.enabled)

        buttons_row = QHBoxLayout()
        add_button = QPushButton(tr("Add Row"))
        delete_button = QPushButton(tr("Delete Row"))
        buttons_row.addWidget(add_button)
        buttons_row.addWidget(delete_button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)

        bottom = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        layout.addWidget(bottom)
        add_button.clicked.connect(lambda: self._add_row("", 30, "", True))
        delete_button.clicked.connect(self._delete_row)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(
        self, name: str, seconds: int, command: str, enabled: bool
    ) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        check = QTableWidgetItem()
        check.setFlags(check.flags() | Qt.ItemIsUserCheckable)
        check.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
        self._table.setItem(row, 0, check)
        self._table.setItem(row, 1, QTableWidgetItem(name))
        self._table.setItem(row,2, QTableWidgetItem(str(seconds)))
        self._table.setItem(row, 3, QTableWidgetItem(command))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def specs(self) -> list[TimerSpec]:
        specs: list[TimerSpec] = []
        for row in range(self._table.rowCount()):
            check = self._table.item(row, 0)
            enabled = check.checkState() == Qt.Checked if check else True
            name_item = self._table.item(row, 1)
            seconds_item = self._table.item(row, 2)
            command_item = self._table.item(row, 3)
            name = name_item.text().strip() if name_item else ""
            command = command_item.text().strip() if command_item else ""
            try:
                seconds = int(seconds_item.text()) if seconds_item else 30
            except ValueError:
                seconds = 30
            if not name and not command:
                continue  # ignore empty rows
            specs.append(
                TimerSpec(
                    name=name or f"{seconds}s",
                    seconds=max(1, min(MAX_SECONDS, seconds)),
                    command=command,
                    enabled=enabled,
                )
            )
        return specs

    def save(self) -> None:
        save_timers(self.specs())


class AlarmScheduler:
    """One-shot ``#ALARM`` commands (zMUD): fire *once* after N seconds.

    Unlike :class:`TimerBar`'s repeat timers an alarm never restarts: when
    its countdown reaches zero :attr:`fire_handler` is called with the
    command text and the alarm is done.  Alarms live as long as their
    parent widget and can all be cancelled at once (:meth:`cancel_all`).
    """

    def __init__(self, parent: Optional["QWidget"] = None) -> None:
        super().__init__()
        #: Called with the command text when an alarm reaches zero.
        self.fire_handler: Optional[Callable[[str], None]] = None
        self._parent = parent
        self._timers: list[QTimer] = []

    @property
    def pending(self) -> int:
        """How many alarms are still counting down."""
        return len(self._timers)

    def schedule(self, seconds: int, command: str) -> bool:
        """Fire *command* once after *seconds*; False for empty/invalid."""
        if not command.strip() or seconds <= 0:
            return False
        timer = QTimer(self._parent)
        timer.setSingleShot(True)
        timer.setInterval(seconds * 1000)
        timer.timeout.connect(lambda: self._fire(timer, command))
        self._timers.append(timer)
        timer.start()
        return True

    def _fire(self, timer: QTimer, command: str) -> None:
        """One alarm reached zero: drop it, then hand the command over."""
        if timer in self._timers:
            self._timers.remove(timer)
        timer.deleteLater()
        if self.fire_handler is not None:
            self.fire_handler(command)

    def cancel_all(self) -> None:
        """Stop every pending alarm (used on pane close)."""
        for timer in self._timers:
            timer.stop()
        self._timers = []
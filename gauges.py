"""zMUD-style visual gauges: regex-captured HP/mana/status bars.

A :class:`GaugeSpec` pairs a label with a regular expression that captures a
number from server output and a maximum value.  The session pane renders each
as a bar (a :class:`GaugeRow` above the command input) and refreshes it
whenever the server prints a matching line.  Specs are persisted to
``gauges.json``; the live value is session-only and never written to disk.

The extraction half (:func:`extract_gauge_value`) is pure logic so it is
trivially unit-testable.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ansi_parser import strip_ansi
from i18n import tr
from profiles import config_dir, write_private_json

#: Default maximum a gauge counts up to when the user leaves it unset.
DEFAULT_MAXIMUM = 100


@dataclass
class GaugeSpec:
    """One configured gauge."""

    label: str = ""
    pattern: str = ""  # regex capturing the value (group 1, else whole match)
    maximum: int = DEFAULT_MAXIMUM


def gauges_path() -> str:
    return os.path.join(config_dir(), "gauges.json")


def load_gauges() -> list[GaugeSpec]:
    """Read gauge specs (missing or corrupt file = ``[]``)."""
    try:
        with open(gauges_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    specs: list[GaugeSpec] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            maximum = int(item.get("maximum", DEFAULT_MAXIMUM))
        except (TypeError, ValueError):
            maximum = DEFAULT_MAXIMUM
        specs.append(
            GaugeSpec(
                label=str(item.get("label", "")),
                pattern=str(item.get("pattern", "")),
                maximum=max(1, maximum),
            )
        )
    return specs


def save_gauges(specs: list[GaugeSpec]) -> None:
    try:
        write_private_json(
            gauges_path(), [dataclasses.asdict(spec) for spec in specs]
        )
    except OSError:
        pass


def extract_gauge_value(pattern: str, text: str) -> Optional[float]:
    """Pull the first number a gauge's *pattern* captures from *text*.

    The first capture group is used when the pattern has one, otherwise the
    whole match.  Returns ``None`` when the pattern is empty, invalid, does
    not match, or the captured token is not a number - the gauge is simply
    left unchanged in that case.
    """
    if not pattern:
        return None
    try:
        compiled = re.compile(pattern)
    except re.error:
        return None
    found = compiled.search(text)
    if found is None:
        return None
    token = found.group(1) if found.groups() else found.group(0)
    try:
        return float(token)
    except (TypeError, ValueError):
        return None


class GaugeBar(QWidget):
    """One gauge: its label plus a progress bar refreshed from the server."""

    def __init__(self, spec: GaugeSpec, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.spec = spec
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.name_label = QLabel(spec.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, spec.maximum))
        self.bar.setValue(0)
        self.bar.setTextVisible(True)
        self.bar.setFormat(f"0 / {max(1, spec.maximum)}")
        layout.addWidget(self.name_label)
        layout.addWidget(self.bar, stretch=1)

    def update_value(self, value: float) -> None:
        """Show *value* on the bar, clamped into ``0 .. maximum``."""
        maximum = max(1, self.spec.maximum)
        clamped = max(0, min(maximum, int(value)))
        self.bar.setMaximum(maximum)
        self.bar.setValue(clamped)
        self.bar.setFormat(f"{clamped} / {maximum}")


class GaugeRow(QWidget):
    """Row of gauges above the command input (hidden while none exist)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(2)
        self._bars: list[GaugeBar] = []
        self.setVisible(False)

    def reload(self, specs: list[GaugeSpec]) -> None:
        """Rebuild the row from *specs* (called after a dialog save)."""
        while self._box.count():
            item = self._box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._bars = []
        for spec in specs:
            bar = GaugeBar(spec, self)
            self._box.addWidget(bar)
            self._bars.append(bar)
        self.setVisible(bool(self._bars))

    def update_from(self, text: str) -> None:
        """Refresh every gauge from one chunk of (raw) server text."""
        if not self._bars:
            return
        plain = strip_ansi(text)
        for bar in self._bars:
            value = extract_gauge_value(bar.spec.pattern, plain)
            if value is not None:
                bar.update_value(value)


class GaugeDialog(QDialog):
    """Configure the gauges: label, capturing pattern and maximum."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Gauges"))
        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            [tr("Label"), tr("Pattern"), tr("Max")]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for spec in load_gauges():
            self._add_row(spec.label, spec.pattern, spec.maximum)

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
        add_button.clicked.connect(
            lambda: self._add_row("", "", DEFAULT_MAXIMUM)
        )
        delete_button.clicked.connect(self._delete_row)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(self, label: str, pattern: str, maximum: int) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(label))
        self._table.setItem(row, 1, QTableWidgetItem(pattern))
        self._table.setItem(row, 2, QTableWidgetItem(str(maximum)))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def specs(self) -> list[GaugeSpec]:
        specs: list[GaugeSpec] = []
        for row in range(self._table.rowCount()):
            label_item = self._table.item(row, 0)
            pattern_item = self._table.item(row, 1)
            maximum_item = self._table.item(row, 2)
            label = label_item.text().strip() if label_item else ""
            pattern = pattern_item.text().strip() if pattern_item else ""
            try:
                maximum = int(maximum_item.text()) if maximum_item else DEFAULT_MAXIMUM
            except ValueError:
                maximum = DEFAULT_MAXIMUM
            if not label and not pattern:
                continue  # ignore empty rows
            specs.append(
                GaugeSpec(
                    label=label,
                    pattern=pattern,
                    maximum=max(1, maximum),
                )
            )
        return specs

    def save(self) -> None:
        save_gauges(self.specs())
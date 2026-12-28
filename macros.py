"""zMUD-style macros: key combinations bound to command text.

Each macro pairs a Qt key sequence (``"Ctrl+Shift+L"``, ``"F5"`` ...) with
command text; pressing the combination in a session pane sends the command
like a hotkey does.  Macros persist to ``macros.json``.  A key sequence Qt
cannot parse is simply never bound (conservative: it can never swallow a
keystroke the user did not intend).
"""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass

from typing import Optional

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from profiles import config_dir, write_private_json

#: Default maximum a macro command may hold (guards against typos).
MAX_COMMAND_LENGTH = 4000


@dataclass
class MacroSpec:
    """One configured macro: a key sequence and the text it sends."""

    name: str = ""
    keys: str = ""  # QKeySequence syntax, e.g. "Ctrl+Shift+L"
    command: str = ""  # ";"-separated / multi-line commands to send


def is_valid_keys(keys: str) -> bool:
    """True when Qt parses *keys* into a real, non-empty shortcut."""
    if not keys or not keys.strip():
        return False
    sequence = QKeySequence(keys.strip())
    # An unparseable string yields an empty rendering ("not a key" -> "").
    return bool(sequence.toString())


def macros_path() -> str:
    return os.path.join(config_dir(), "macros.json")


def load_macros() -> list[MacroSpec]:
    """Read macro specs (missing or corrupt file = ``[]``)."""
    try:
        with open(macros_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    specs: list[MacroSpec] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        specs.append(
            MacroSpec(
                name=str(item.get("name", "")),
                keys=str(item.get("keys", "")),
                command=str(item.get("command", ""))[:MAX_COMMAND_LENGTH],
            )
        )
    return specs


def save_macros(specs: list[MacroSpec]) -> None:
    try:
        write_private_json(
            macros_path(), [dataclasses.asdict(spec) for spec in specs]
        )
    except OSError:
        pass


class MacroDialog(QDialog):
    """Configure the macros: name, key sequence and command text."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Macros"))
        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            [tr("Name"), tr("Keys"), tr("Command")]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for spec in load_macros():
            self._add_row(spec.name, spec.keys, spec.command)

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
        add_button.clicked.connect(lambda: self._add_row("", "", ""))
        delete_button.clicked.connect(self._delete_row)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(self, name: str, keys: str, command: str) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(name))
        self._table.setItem(row, 1, QTableWidgetItem(keys))
        self._table.setItem(row, 2, QTableWidgetItem(command))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def specs(self) -> list[MacroSpec]:
        specs: list[MacroSpec] = []
        for row in range(self._table.rowCount()):
            name_item = self._table.item(row, 0)
            keys_item = self._table.item(row, 1)
            command_item = self._table.item(row, 2)
            name = name_item.text().strip() if name_item else ""
            keys = keys_item.text().strip() if keys_item else ""
            command = command_item.text().strip() if command_item else ""
            if not keys or not is_valid_keys(keys):
                continue  # a macro without a usable key binding is dropped
            if not command:
                continue
            specs.append(MacroSpec(name=name, keys=keys, command=command))
        return specs

    def save(self) -> None:
        save_macros(self.specs())
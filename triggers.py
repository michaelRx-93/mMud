"""zMUD-style triggers: send commands when server text matches.

A trigger pairs a *pattern* with one or more commands.  When a line of
server output matches the pattern, the commands are sent - like zMUD's
``#TRIGGER``.  Patterns are case-insensitive; ``*`` and ``?`` act as
wildcards (``*`` matches any run of characters, ``?`` a single one), so
``*die*`` catches "You are dead!" style lines.  A pattern without
wildcards is a plain substring match.  Configuration is shared by every
session pane (``triggers.json``).
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import Qt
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


@dataclass
class TriggerSpec:
    """One configured trigger."""

    pattern: str = ""
    command: str = ""  # ";"-separated commands sent on a match
    enabled: bool = True


def triggers_path() -> str:
    return os.path.join(config_dir(), "triggers.json")


def load_triggers() -> list[TriggerSpec]:
    """Read trigger specs (missing or corrupt file = ``[]``)."""
    try:
        with open(triggers_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    specs: list[TriggerSpec] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        specs.append(
            TriggerSpec(
                pattern=str(item.get("pattern", "")),
                command=str(item.get("command", "")),
                enabled=bool(item.get("enabled", True)),
            )
        )
    return specs


def save_triggers(specs: list[TriggerSpec]) -> None:
    try:
        write_private_json(
            triggers_path(), [dataclasses.asdict(spec) for spec in specs]
        )
    except OSError:
        pass


#: Compiled wildcard patterns, keyed by the raw pattern text.
_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _wildcard_regex(pattern: str) -> re.Pattern[str]:
    """Compile (and cache) a zMUD-style wildcard pattern."""
    compiled = _REGEX_CACHE.get(pattern)
    if compiled is None:
        body = "".join(
            ".*" if ch == "*" else "." if ch == "?" else re.escape(ch)
            for ch in pattern
        )
        compiled = re.compile(body, re.IGNORECASE | re.DOTALL)
        _REGEX_CACHE[pattern] = compiled
    return compiled


def trigger_matches(pattern: str, line: str) -> bool:
    """True when *line* matches *pattern* (case-insensitive).

    A pattern containing ``*`` or ``?`` is a wildcard pattern matched
    against the whole line (zMUD semantics); anything else is a plain
    substring match.
    """
    if not pattern:
        return False
    if "*" in pattern or "?" in pattern:
        return _wildcard_regex(pattern).fullmatch(line) is not None
    return pattern.lower() in line.lower()


class TriggerDialog(QDialog):
    """Configure triggers: enabled, pattern and command."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Triggers"))
        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            [tr("Enabled"), tr("Pattern"), tr("Command")]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for spec in load_triggers():
            self._add_row(spec.pattern, spec.command, spec.enabled)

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
        add_button.clicked.connect(lambda: self._add_row("", "", True))
        delete_button.clicked.connect(self._delete_row)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(self, pattern: str, command: str, enabled: bool) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        check = QTableWidgetItem()
        check.setFlags(check.flags() | Qt.ItemIsUserCheckable)
        check.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
        self._table.setItem(row, 0, check)
        self._table.setItem(row, 1, QTableWidgetItem(pattern))
        self._table.setItem(row, 2, QTableWidgetItem(command))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def specs(self) -> list[TriggerSpec]:
        specs: list[TriggerSpec] = []
        for row in range(self._table.rowCount()):
            check = self._table.item(row, 0)
            enabled = check.checkState() == Qt.Checked if check else True
            pattern_item = self._table.item(row, 1)
            command_item = self._table.item(row, 2)
            pattern = pattern_item.text().strip() if pattern_item else ""
            command = command_item.text().strip() if command_item else ""
            if not pattern and not command:
                continue  # ignore empty rows
            specs.append(
                TriggerSpec(
                    pattern=pattern, command=command, enabled=enabled
                )
            )
        return specs

    def save(self) -> None:
        save_triggers(self.specs())
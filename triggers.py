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
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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


#: Trigger pattern kinds.  ``auto`` is the original wildcard/substring
#: behaviour; ``regex`` runs a Python regular expression; ``multistate`` is a
#: linear state machine driven by :attr:`TriggerSpec.states`.
TRIGGER_KINDS = ("auto", "regex", "multistate")


@dataclass
class TriggerState:
    """One state of a multi-state trigger."""

    pattern: str = ""
    command: str = ""  # ";"-separated commands sent on a match


@dataclass
class TriggerSpec:
    """One configured trigger."""

    pattern: str = ""
    command: str = ""  # ";"-separated commands sent on a match
    enabled: bool = True
    kind: str = "auto"  # one of :data:`TRIGGER_KINDS`
    states: list[TriggerState] = field(default_factory=list)  # multistate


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
        kind = str(item.get("kind", "auto"))
        if kind not in TRIGGER_KINDS:
            kind = "auto"
        specs.append(
            TriggerSpec(
                pattern=str(item.get("pattern", "")),
                command=str(item.get("command", "")),
                enabled=bool(item.get("enabled", True)),
                kind=kind,
                states=[
                    TriggerState(
                        pattern=str(state.get("pattern", "")),
                        command=str(state.get("command", "")),
                    )
                    for state in item.get("states", [])
                    if isinstance(state, dict)
                ],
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


#: Compiled regex patterns for the "regex" kind, keyed by the raw pattern.
_REGEX_CACHE: dict[str, Optional[re.Pattern[str]]] = {}


def _compiled_regex(pattern: str) -> Optional[re.Pattern[str]]:
    """Compile (and cache) a regex trigger pattern; ``None`` when invalid."""
    if pattern not in _REGEX_CACHE:
        try:
            _REGEX_CACHE[pattern] = re.compile(
                pattern, re.IGNORECASE | re.DOTALL
            )
        except re.error:
            _REGEX_CACHE[pattern] = None  # cache the failure: never match
    return _REGEX_CACHE[pattern]


@dataclass
class TriggerHit:
    """Result of matching one line against one trigger."""

    matched: bool = False
    captures: list[str] = field(default_factory=list)  # group 1..N ("" none)


def match_trigger(spec: TriggerSpec, line: str) -> TriggerHit:
    """Match *line* against *spec*, honouring its kind.

    ``auto`` keeps the original wildcard/substring behaviour; ``regex`` runs
    a Python regular expression and reports its capture groups (for %1-%9).
    Multi-state triggers are stepped through by the session pane instead.
    """
    if not spec.pattern:
        return TriggerHit(matched=False)
    if spec.kind == "regex":
        compiled = _compiled_regex(spec.pattern)
        if compiled is None:
            return TriggerHit(matched=False)
        found = compiled.search(line)
        if found is None:
            return TriggerHit(matched=False)
        captures = [g if g is not None else "" for g in found.groups()]
        return TriggerHit(matched=True, captures=captures)
    return TriggerHit(matched=trigger_matches(spec.pattern, line))


def substitute_captures(command: str, captures: list[str]) -> str:
    """Replace ``%1``-``%9`` in *command* with the regex capture groups.

    A group that did not participate in the match becomes the empty string.
    Only meaningful for ``regex`` triggers; other kinds are left alone.
    """
    if not captures:
        return command

    def replace(match: "re.Match[str]") -> str:
        index = int(match.group(1))
        return captures[index - 1] if index <= len(captures) else ""

    return re.sub(r"%([1-9])", replace, command)


# -- command input triggers (zMUD ON INPUT) ----------------------------------


@dataclass
class OnInputSpec:
    """One command-input trigger: a pattern matched against outgoing text."""

    pattern: str = ""
    command: str = ""  # sent instead of the match; empty cancels the line
    enabled: bool = True


def on_inputs_path() -> str:
    return os.path.join(config_dir(), "on_inputs.json")


def load_on_inputs() -> list[OnInputSpec]:
    """Read ON INPUT specs (missing or corrupt file = ``[]``)."""
    try:
        with open(on_inputs_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    specs: list[OnInputSpec] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        specs.append(
            OnInputSpec(
                pattern=str(item.get("pattern", "")),
                command=str(item.get("command", "")),
                enabled=bool(item.get("enabled", True)),
            )
        )
    return specs


def save_on_inputs(specs: list[OnInputSpec]) -> None:
    try:
        write_private_json(
            on_inputs_path(), [dataclasses.asdict(spec) for spec in specs]
        )
    except OSError:
        pass


def match_on_input(
    specs: list[OnInputSpec], line: str
) -> Optional[OnInputSpec]:
    """Return the first enabled spec whose pattern matches *line*.

    Matching uses the same wildcard/substring rules as ``auto`` triggers.
    ``None`` when nothing matches (the line is sent unchanged).
    """
    for spec in specs:
        if spec.enabled and spec.pattern and trigger_matches(spec.pattern, line):
            return spec
    return None


def _states_to_json(states: list[TriggerState]) -> str:
    """Serialise a trigger's states for the hidden table column."""
    if not states:
        return ""
    return json.dumps([dataclasses.asdict(state) for state in states])


def _json_to_states(text: str) -> list[TriggerState]:
    """Parse the hidden states column back into TriggerState objects."""
    if not text:
        return []
    try:
        raw = json.loads(text)
    except ValueError:
        return []
    if not isinstance(raw, list):
        return []
    return [
        TriggerState(
            pattern=str(item.get("pattern", "")),
            command=str(item.get("command", "")),
        )
        for item in raw
        if isinstance(item, dict)
    ]


class MultiStateDialog(QDialog):
    """Edit the ordered states of one multi-state trigger."""

    def __init__(
        self, states: list[TriggerState], parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Trigger States"))
        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels([tr("Pattern"), tr("Command")])
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for state in states:
            self._add_row(state.pattern, state.command)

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
        add_button.clicked.connect(lambda: self._add_row("", ""))
        delete_button.clicked.connect(self._delete_row)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(self, pattern: str, command: str) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(pattern))
        self._table.setItem(row, 1, QTableWidgetItem(command))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def states(self) -> list[TriggerState]:
        states: list[TriggerState] = []
        for row in range(self._table.rowCount()):
            pattern_item = self._table.item(row, 0)
            command_item = self._table.item(row, 1)
            pattern = pattern_item.text().strip() if pattern_item else ""
            command = command_item.text().strip() if command_item else ""
            if not pattern and not command:
                continue  # ignore empty rows
            states.append(TriggerState(pattern=pattern, command=command))
        return states


class OnInputDialog(QDialog):
    """Configure command-input triggers (zMUD ON INPUT).

    Each row is a pattern matched against outgoing commands: when a line
    matches, its Command is sent instead, and an empty Command cancels the
    line entirely.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("ON Input"))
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

        for spec in load_on_inputs():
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

    def specs(self) -> list[OnInputSpec]:
        specs: list[OnInputSpec] = []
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
                OnInputSpec(pattern=pattern, command=command, enabled=enabled)
            )
        return specs

    def save(self) -> None:
        save_on_inputs(self.specs())


class TriggerDialog(QDialog):
    """Configure triggers: enabled, kind, pattern, command and states."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Triggers"))
        layout = QVBoxLayout(self)

        # Column 4 carries a trigger's multi-state JSON; it stays hidden.
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            [tr("Enabled"), tr("Kind"), tr("Pattern"), tr("Command"), ""]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setColumnHidden(4, True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for spec in load_triggers():
            self._add_row(spec)

        buttons_row = QHBoxLayout()
        add_button = QPushButton(tr("Add Row"))
        delete_button = QPushButton(tr("Delete Row"))
        states_button = QPushButton(tr("Edit States..."))
        buttons_row.addWidget(add_button)
        buttons_row.addWidget(delete_button)
        buttons_row.addWidget(states_button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)

        bottom = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        layout.addWidget(bottom)
        add_button.clicked.connect(lambda: self._add_row(TriggerSpec()))
        delete_button.clicked.connect(self._delete_row)
        states_button.clicked.connect(self._edit_states)
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)

    def _add_row(self, spec: TriggerSpec) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        check = QTableWidgetItem()
        check.setFlags(check.flags() | Qt.ItemIsUserCheckable)
        check.setCheckState(Qt.Checked if spec.enabled else Qt.Unchecked)
        self._table.setItem(row, 0, check)
        kind_combo = QComboBox()
        kind_combo.addItems(TRIGGER_KINDS)
        kind_combo.setCurrentText(
            spec.kind if spec.kind in TRIGGER_KINDS else "auto"
        )
        self._table.setCellWidget(row, 1, kind_combo)
        self._table.setItem(row, 2, QTableWidgetItem(spec.pattern))
        self._table.setItem(row, 3, QTableWidgetItem(spec.command))
        self._table.setItem(
            row, 4, QTableWidgetItem(_states_to_json(spec.states))
        )

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def _edit_states(self) -> None:
        """Open the state editor for the selected multi-state row."""
        row = self._table.currentRow()
        if row < 0:
            return
        kind_combo = self._table.cellWidget(row, 1)
        if kind_combo is None or kind_combo.currentText() != "multistate":
            return  # only multi-state rows have states
        states_item = self._table.item(row, 4)
        states = _json_to_states(states_item.text() if states_item else "")
        dialog = MultiStateDialog(states, self)
        if dialog.exec() == QDialog.Accepted:
            target = states_item
            if target is None:
                target = QTableWidgetItem()
                self._table.setItem(row, 4, target)
            target.setText(_states_to_json(dialog.states()))

    def specs(self) -> list[TriggerSpec]:
        specs: list[TriggerSpec] = []
        for row in range(self._table.rowCount()):
            check = self._table.item(row, 0)
            enabled = check.checkState() == Qt.Checked if check else True
            kind_combo = self._table.cellWidget(row, 1)
            kind = kind_combo.currentText() if kind_combo else "auto"
            pattern_item = self._table.item(row, 2)
            command_item = self._table.item(row, 3)
            pattern = pattern_item.text().strip() if pattern_item else ""
            command = command_item.text().strip() if command_item else ""
            states_item = self._table.item(row, 4)
            states = _json_to_states(states_item.text() if states_item else "")
            if not pattern and not command and not states:
                continue  # ignore empty rows
            specs.append(
                TriggerSpec(
                    pattern=pattern,
                    command=command,
                    enabled=enabled,
                    kind=kind,
                    states=states,
                )
            )
        return specs

    def save(self) -> None:
        save_triggers(self.specs())
"""Configuration dialogs for hotkeys and keyword quick responses.

``HotkeyDialog`` edits the nine hotkeys of one profile (v0.4.0: the
keypad belongs to the profile, not the app): a user-definable name and a
multi-line command box - every non-empty line is sent in order when the
button is pressed, so no separator character is needed.  The caller owns
persistence (the dialog just edits and returns the entries).
``KeywordDialog`` edits [keyword, response] pairs that mMud auto-sends
when the keyword appears in server text; it persists to the per-user
config directory.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from profiles import (
    DEFAULT_HOTKEY_NAMES,
    HOTKEY_COUNT,
    load_keywords,
    save_keywords,
)
from i18n import tr


class HotkeyDialog(QDialog):
    """Name + multi-line command for each of the nine hotkeys.

    Edited entries are passed in (a profile's own set, or the empty
    1-9 defaults); :meth:`entries` hands the edited list back and the
    caller persists it - the global hotkeys.json is retired.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        entries: Optional[list[dict[str, str]]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Hotkeys"))
        saved = entries if entries is not None else []
        layout = QVBoxLayout(self)

        header = QGridLayout()
        header.addWidget(QLabel(tr("Name")), 0, 0)
        header.addWidget(QLabel(tr("Command (one per line)")), 0, 1)
        layout.addLayout(header)

        grid = QGridLayout()
        self._name_edits: list[QLineEdit] = []
        self._command_edits: list[QPlainTextEdit] = []
        for index in range(HOTKEY_COUNT):
            name = saved[index]["name"] if index < len(saved) else (
                DEFAULT_HOTKEY_NAMES[index]
            )
            command = saved[index]["command"] if index < len(saved) else ""
            name_edit = QLineEdit(name)
            command_edit = QPlainTextEdit()
            command_edit.setPlainText(command)
            command_edit.setFixedHeight(56)
            command_edit.setPlaceholderText(tr("commands sent, top to bottom"))
            grid.addWidget(name_edit, index, 0)
            grid.addWidget(command_edit, index, 1)
            self._name_edits.append(name_edit)
            self._command_edits.append(command_edit)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def entries(self) -> list[dict[str, str]]:
        return [
            {
                "name": name.text().strip() or DEFAULT_HOTKEY_NAMES[index],
                "command": command.toPlainText(),
            }
            for index, (name, command) in enumerate(
                zip(self._name_edits, self._command_edits)
            )
        ]


class KeywordDialog(QDialog):
    """A small [keyword, response] table with add/delete rows."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Keyword Responses"))
        layout = QVBoxLayout(self)
        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels(
            [tr("Keyword"), tr("Response")]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        for keyword, response in load_keywords():
            self._add_row(keyword, response)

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

    def _add_row(self, keyword: str, response: str) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(keyword))
        self._table.setItem(row, 1, QTableWidgetItem(response))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def save(self) -> None:
        pairs = []
        for row in range(self._table.rowCount()):
            keyword = self._table.item(row, 0)
            response = self._table.item(row, 1)
            kw = keyword.text().strip() if keyword else ""
            resp = response.text().strip() if response else ""
            if kw and resp:
                pairs.append([kw, resp])
        save_keywords(pairs)
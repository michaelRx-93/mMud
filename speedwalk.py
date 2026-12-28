"""zMUD-style speedwalking: direction parsing and named-path storage.

:func:`parse_speedwalk` expands a player-typed direction string (``2n e 3s``)
into the list of directions to send; :class:`SpeedwalkStore` keeps the named
paths recorded with ``#PATH`` (persisted to ``paths.json``).  A session pane
plays a path back at the configured speed (the ``speedwalk_ms`` setting) when
the player types ``.pathname`` or ``.directions``.

The parsing half is pure logic (no Qt) so it is trivially unit-testable.
"""

from __future__ import annotations

import json
import os
import re
from typing import Optional

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import settings as user_settings
from i18n import tr
from profiles import config_dir, write_private_json

#: Milliseconds between speedwalk directions when never configured.
DEFAULT_SPEEDWALK_MS = 250

#: Direction aliases mapped to the canonical direction sent to the MUD: the
#: eight classic compass points, the four diagonals, up/down and the in/out
#: extras.  (User-defined custom exits are a mapping-era follow-up.)
DIRECTIONS: dict[str, str] = {
    "n": "north",
    "north": "north",
    "s": "south",
    "south": "south",
    "e": "east",
    "east": "east",
    "w": "west",
    "west": "west",
    "u": "up",
    "up": "up",
    "d": "down",
    "down": "down",
    "ne": "northeast",
    "northeast": "northeast",
    "nw": "northwest",
    "northwest": "northwest",
    "se": "southeast",
    "southeast": "southeast",
    "sw": "southwest",
    "southwest": "southwest",
    "in": "in",
    "out": "out",
}

#: One speedwalk token: an optional repeat count then a direction alias.
_TOKEN_RE = re.compile(r"^(\d*)([A-Za-z]+)$")


def parse_speedwalk(text: str) -> list[str]:
    """Expand a speedwalk string into the directions to send.

    Tokens are whitespace-separated; each is an optional repeat count
    followed by a direction alias (``3s`` = south three times, ``n`` =
    north).  Unknown tokens are skipped rather than sent, so a stray word
    never becomes a command.  Returns the canonical directions in order; an
    empty list when nothing parses (the caller then treats the line as
    ordinary text).
    """
    directions: list[str] = []
    for token in text.split():
        match = _TOKEN_RE.match(token)
        if match is None:
            continue
        count_text, alias = match.group(1), match.group(2).lower()
        direction = DIRECTIONS.get(alias)
        if direction is None:
            continue  # not a direction: skip it
        count = int(count_text) if count_text else 1
        directions.extend([direction] * count)
    return directions


def speedwalks_path() -> str:
    return os.path.join(config_dir(), "paths.json")


class SpeedwalkStore:
    """Named speedwalk paths (``#PATH`` recordings), persisted to disk."""

    def __init__(self) -> None:
        self._paths: dict[str, str] = {}

    def add(self, name: str, directions: str) -> None:
        self._paths[name] = directions

    def get(self, name: str) -> str:
        return self._paths.get(name, "")

    def remove(self, name: str) -> None:
        self._paths.pop(name, None)

    def has(self, name: str) -> bool:
        return name in self._paths

    def names(self) -> list[str]:
        return list(self._paths)

    def load(self) -> None:
        """Read ``paths.json`` (missing or corrupt file = empty)."""
        self._paths = {}
        try:
            with open(speedwalks_path(), encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            self._paths = {str(k): str(v) for k, v in raw.items()}

    def save(self) -> None:
        """Write the paths back (best effort; never raises)."""
        try:
            write_private_json(speedwalks_path(), self._paths)
        except OSError:
            pass


def speedwalk_delay_ms() -> int:
    """The configured milliseconds between speedwalk directions."""
    try:
        return max(0, int(user_settings.get_setting("speedwalk_ms")))
    except (TypeError, ValueError):
        return DEFAULT_SPEEDWALK_MS


class SpeedwalkDialog(QDialog):
    """Set the speedwalk speed and manage the recorded paths."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Speedwalk"))
        layout = QVBoxLayout(self)

        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel(tr("Speed (ms per direction):")))
        self._speed_spin = QSpinBox()
        self._speed_spin.setRange(0, 5000)
        self._speed_spin.setValue(speedwalk_delay_ms())
        speed_row.addWidget(self._speed_spin)
        speed_row.addStretch(1)
        layout.addLayout(speed_row)

        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels([tr("Name"), tr("Directions")])
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self._table)

        store = SpeedwalkStore()
        store.load()
        for name in store.names():
            self._add_row(name, store.get(name))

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

    def _add_row(self, name: str, directions: str) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(name))
        self._table.setItem(row, 1, QTableWidgetItem(directions))

    def _delete_row(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def paths(self) -> dict[str, str]:
        paths: dict[str, str] = {}
        for row in range(self._table.rowCount()):
            name_item = self._table.item(row, 0)
            directions_item = self._table.item(row, 1)
            name = name_item.text().strip() if name_item else ""
            directions = (
                directions_item.text().strip() if directions_item else ""
            )
            if name:
                paths[name] = directions
        return paths

    def save(self) -> None:
        user_settings.set_setting("speedwalk_ms", self._speed_spin.value())
        store = SpeedwalkStore()
        for name, directions in self.paths().items():
            store.add(name, directions)
        store.save()
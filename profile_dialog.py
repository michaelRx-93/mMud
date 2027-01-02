"""Profile manager dialog modelled on zMUD's Character Database.

Left: the stored-profile list (ID / Char / Title).  Right: a tabbed
editor (Connection / Notes).  Bottom: New / Copy / Delete on the left and
Connect / Cancel on the right.  Double-clicking a row connects to it.
"""

from __future__ import annotations

import dataclasses
from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from profiles import Profile, new_uid
from connection_check import ConnectionCheckDialog
from i18n import tr


class ProfileDialog(QDialog):
    """Saved-profile editor.  Callers read :meth:`profiles`,
    :meth:`selected_profile` and :meth:`connect_requested` after accept.
    """

    def __init__(
        self,
        profiles: list[Profile],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Profiles"))
        self.resize(880, 500)
        self._profiles = profiles
        self._selected: Optional[Profile] = None
        self._connect_mode = False
        self._loading = False

        root = QVBoxLayout(self)
        body = QHBoxLayout()
        root.addLayout(body, 1)

        # -- left: stored list --------------------------------------------
        left = QVBoxLayout()
        left.addWidget(QLabel(tr("Saved Profiles:")))
        hint = QLabel(tr("Double-click a profile below to connect to it."))
        hint.setWordWrap(True)
        left.addWidget(hint)
        self._list = QTreeWidget()
        self._list.setColumnCount(2)
        self._list.setHeaderLabels(["Title", "Char"])
        self._list.setRootIsDecorated(False)
        self._list.currentItemChanged.connect(self._on_item_changed)
        self._list.itemDoubleClicked.connect(self._on_double_click)
        left.addWidget(self._list, 1)
        row_buttons = QHBoxLayout()
        self._new_button = QPushButton(tr("New"))
        self._copy_button = QPushButton(tr("Copy"))
        self._delete_button = QPushButton(tr("Delete"))
        row_buttons.addWidget(self._new_button)
        row_buttons.addWidget(self._copy_button)
        row_buttons.addWidget(self._delete_button)
        left.addLayout(row_buttons)
        body.addLayout(left, 1)

        # -- right: tabbed editor ------------------------------------------
        self._tabs = QTabWidget()
        connection = QWidget()
        form = QFormLayout(connection)
        self._title_edit = QLineEdit()
        self._host_edit = QLineEdit()
        self._host_edit.setPlaceholderText("e.g. saint.spike.tw")
        # v0.4.0: Check/Test sits left of the Host field - DNS, ping,
        # handshake and RTT, run off the GUI thread.
        self._check_button = QPushButton(tr("Check/Test"))
        host_row = QHBoxLayout()
        host_row.addWidget(self._check_button)
        host_row.addWidget(self._host_edit, stretch=1)
        self._port_spin = QSpinBox()
        self._port_spin.setRange(1, 65535)
        self._transport_combo = QComboBox()
        self._transport_combo.addItems(["Telnet", "SSH"])
        self._character_edit = QLineEdit()
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.Password)
        self._auto_login_check = QCheckBox("Auto-login when prompts are seen")
        self._auto_reconnect_check = QCheckBox(
            tr("Auto-reconnect after an unexpected disconnect")
        )
        # v0.4.0: the explicit "authenticate the SSH tunnel" switch -
        # off (the default for new profiles) connects without SSH
        # credentials; profiles that already carry them migrate to on.
        self._ssh_auth_check = QCheckBox(tr("SSH user auth"))
        self._ssh_user_edit = QLineEdit()
        self._ssh_pass_edit = QLineEdit()
        self._ssh_pass_edit.setEchoMode(QLineEdit.Password)
        self._ssh_key_edit = QLineEdit()
        self._ssh_key_edit.setPlaceholderText(tr("optional private key path"))
        self._ssh_rows: list[tuple[QLabel, QWidget]] = []

        form.addRow(tr("Title:"), self._title_edit)
        form.addRow(tr("Host:"), host_row)
        form.addRow(tr("Port:"), self._port_spin)
        form.addRow(tr("Transport:"), self._transport_combo)
        form.addRow("", self._ssh_auth_check)
        form.addRow(tr("Character:"), self._character_edit)
        form.addRow(tr("Password:"), self._password_edit)
        form.addRow("", self._auto_login_check)
        form.addRow("", self._auto_reconnect_check)
        for label_key, widget in (
            ("SSH user:", self._ssh_user_edit),
            ("SSH pass:", self._ssh_pass_edit),
            ("SSH key:", self._ssh_key_edit),
        ):
            label = QLabel(tr(label_key))
            form.addRow(label, widget)
            self._ssh_rows.append((label, widget))
        self._tabs.addTab(connection, tr("Connection"))

        notes = QWidget()
        notes_layout = QVBoxLayout(notes)
        self._comments_edit = QPlainTextEdit()
        notes_layout.addWidget(self._comments_edit)
        self._tabs.addTab(notes, tr("Notes"))
        body.addWidget(self._tabs, 2)

        # -- bottom buttons -------------------------------------------------
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self._connect_button = QPushButton(tr("Connect"))
        self._cancel_button = QPushButton(tr("Cancel"))
        bottom.addWidget(self._connect_button)
        bottom.addWidget(self._cancel_button)
        root.addLayout(bottom)

        self._new_button.clicked.connect(self._on_new)
        self._copy_button.clicked.connect(self._on_copy)
        self._delete_button.clicked.connect(self._on_delete)
        self._connect_button.clicked.connect(self._on_connect)
        self._cancel_button.clicked.connect(self.reject)
        self._check_button.clicked.connect(self._on_check)

        self._title_edit.textChanged.connect(self._write_fields)
        self._host_edit.textChanged.connect(self._write_fields)
        self._port_spin.valueChanged.connect(self._write_fields)
        self._transport_combo.currentIndexChanged.connect(self._write_fields)
        self._transport_combo.currentIndexChanged.connect(
            self._update_ssh_rows
        )
        self._ssh_auth_check.toggled.connect(self._write_fields)
        self._ssh_auth_check.toggled.connect(self._update_ssh_rows)
        self._character_edit.textChanged.connect(self._write_fields)
        self._password_edit.textChanged.connect(self._write_fields)
        self._auto_login_check.toggled.connect(self._write_fields)
        self._auto_reconnect_check.toggled.connect(self._write_fields)
        self._ssh_user_edit.textChanged.connect(self._write_fields)
        self._ssh_pass_edit.textChanged.connect(self._write_fields)
        self._ssh_key_edit.textChanged.connect(self._write_fields)
        self._comments_edit.textChanged.connect(self._write_fields)

        self._populate()

    def _update_ssh_rows(self) -> None:
        """Apply the v0.4.0 SSH visibility rules.

        Transport=Telnet: the SSH auth switch and every SSH row are greyed
        out / hidden.  Transport=SSH: the auth switch is live, and the
        credential rows appear only while it is checked (unchecked = the
        tunnel connects without SSH credentials).
        """
        ssh = self._transport_combo.currentIndex() == 1
        authed = ssh and self._ssh_auth_check.isChecked()
        self._ssh_auth_check.setEnabled(ssh)
        for label, widget in self._ssh_rows:
            widget.setVisible(authed)
            label.setVisible(authed)

    def _on_check(self) -> None:
        """Check/Test: DNS -> ping -> handshake -> RTT (worker thread)."""
        host = self._host_edit.text().strip()
        if not host:
            return
        transport = (
            "ssh" if self._transport_combo.currentIndex() == 1 else "telnet"
        )
        dialog = ConnectionCheckDialog(
            host, self._port_spin.value(), transport, self
        )
        dialog.exec()

    # -- public API ---------------------------------------------------------

    def profiles(self) -> list[Profile]:
        return self._profiles

    def selected_profile(self) -> Optional[Profile]:
        return self._selected

    def connect_requested(self) -> bool:
        return self._connect_mode

    # -- list handling --------------------------------------------------------

    def _populate(self) -> None:
        selected = self._selected
        self._list.blockSignals(True)
        self._list.clear()
        items = []
        for profile in self._profiles:
            item = QTreeWidgetItem([profile.title, profile.character])
            self._list.addTopLevelItem(item)
            items.append(item)
        # Select by the internal uid (unique by construction), falling back
        # to the first row when nothing matches.
        index = 0
        for i, profile in enumerate(self._profiles):
            if selected is not None and profile.uid == selected.uid:
                index = i
                break
        if items:
            self._list.setCurrentItem(items[index])
        self._list.blockSignals(False)
        if self._profiles:
            self._selected = self._profiles[index]
            self._load_fields(self._selected)
        else:
            self._selected = None
            self._load_fields(Profile())

    def _on_item_changed(self, current, _previous) -> None:  # noqa: ANN001
        if self._loading or current is None:
            return
        row = self._list.indexOfTopLevelItem(current)
        if 0 <= row < len(self._profiles):
            self._selected = self._profiles[row]
            self._load_fields(self._selected)

    def _on_double_click(self, item) -> None:  # noqa: ANN001
        self._write_fields()
        if self._selected is not None and self._selected.host:
            self._connect_mode = True
            self.accept()

    # -- field <-> profile ----------------------------------------------------

    def _load_fields(self, profile: Profile) -> None:
        self._loading = True
        self._title_edit.setText(profile.title)
        self._host_edit.setText(profile.host)
        self._port_spin.setValue(profile.port)
        self._transport_combo.setCurrentIndex(1 if profile.transport == "ssh" else 0)
        self._character_edit.setText(profile.character)
        self._password_edit.setText(profile.password)
        self._auto_login_check.setChecked(profile.auto_login)
        self._auto_reconnect_check.setChecked(profile.auto_reconnect)
        self._ssh_auth_check.setChecked(profile.ssh_auth)
        self._ssh_user_edit.setText(profile.ssh_username)
        self._ssh_pass_edit.setText(profile.ssh_password)
        self._ssh_key_edit.setText(profile.ssh_key_file)
        self._comments_edit.setPlainText(profile.comments)
        self._loading = False
        self._update_ssh_rows()

    def _write_fields(self) -> None:
        if self._loading or self._selected is None:
            return
        self._selected.title = self._title_edit.text()
        self._selected.host = self._host_edit.text().strip()
        self._selected.port = self._port_spin.value()
        self._selected.transport = (
            "ssh" if self._transport_combo.currentIndex() == 1 else "telnet"
        )
        self._selected.character = self._character_edit.text().strip()
        self._selected.password = self._password_edit.text()
        self._selected.auto_login = self._auto_login_check.isChecked()
        self._selected.auto_reconnect = self._auto_reconnect_check.isChecked()
        self._selected.ssh_auth = self._ssh_auth_check.isChecked()
        self._selected.ssh_username = self._ssh_user_edit.text().strip()
        self._selected.ssh_password = self._ssh_pass_edit.text()
        self._selected.ssh_key_file = self._ssh_key_edit.text().strip()
        self._selected.comments = self._comments_edit.toPlainText()

    # -- buttons ----------------------------------------------------------------

    def _on_new(self) -> None:
        self._write_fields()
        profile = Profile(uid=new_uid())
        self._profiles.append(profile)
        self._selected = profile
        self._populate()

    def _on_copy(self) -> None:
        if self._selected is None:
            return
        clone = dataclasses.replace(
            self._selected,
            uid=new_uid(),
            login_prompts=list(self._selected.login_prompts),
            # Security: a copy must not carry credentials - the new profile
            # starts empty and the user enters their own.
            ssh_username="",
            ssh_password="",
            ssh_key_file="",
            password="",
        )
        self._profiles.append(clone)
        self._selected = clone
        self._populate()

    def _on_delete(self) -> None:
        if self._selected is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete profile",
            f"Delete profile {self._selected.title or '(untitled)'!r}?",
        )
        if answer != QMessageBox.Yes:
            return
        self._profiles.remove(self._selected)
        self._selected = None
        self._populate()

    def _on_connect(self) -> None:
        self._write_fields()
        if self._selected is not None and self._selected.host:
            self._connect_mode = True
            self.accept()
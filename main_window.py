"""Session panes for mMud.

Each MUD session is a :class:`SessionWindow` pane - an embeddable widget
(split-capable output page, hotkey row, command input) hosted inside the
application frame's MDI area (see ``frame_window``).  All network I/O runs
on the pane's own daemon thread with an asyncio event loop; the GUI thread
talks to it only through Qt signals, so incoming server traffic can never
disturb the text the user is typing.

Extras: idle keep-alive (a blank line every 30s of no input), numbered
hotkeys above the input, and keyword quick responses.
"""

from __future__ import annotations

import asyncio
import getpass
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ansi_parser import (
    DEFAULT_FG,
    AnsiParser,
    AnsiStyle,
    Segment,
    luminance,
    resolve_colors,
)
from color_map_dialog import ColorMapDialog
from history_buffer import HistoryBuffer
import i18n
from i18n import tr
from login_watcher import LoginWatcher
from profile_dialog import ProfileDialog
from profiles import (
    Profile,
    load_hotkeys,
    load_keywords,
    load_profiles,
    save_profiles,
)
from quick_dialogs import HotkeyDialog
from ssh_client import SSHClient
from telnet_client import TelnetClient

#: Light text used on dark pages when the server sent no colour.
_LIGHT_TEXT = "#e8e8e8"

#: Seconds of input silence before the keep-alive blank line is sent.
IDLE_PREVENTION_SECONDS = 30.0


def default_username() -> str:
    """Best-effort local username for the SSH dialog's default."""
    try:
        return getpass.getuser()
    except Exception:
        return ""


@dataclass
class ConnectionSpec:
    """Everything needed to (re)open a connection."""

    transport: str = "telnet"  # "telnet" or "ssh"
    host: str = ""
    port: int = 23
    username: str = ""  # SSH username (optional: the tunnel may need none)
    password: str = ""  # SSH password (optional)
    key_file: str = ""  # optional unencrypted private key
    character: str = ""  # MUD login name, validated inside the tunnel
    character_password: str = ""
    auto_login: bool = False
    background: str = "#000000"


class ConnectDialog(QDialog):
    """Modal dialog asking for transport, host, port and SSH credentials.

    The SSH rows are hidden while Telnet is selected.  Credentials are kept
    in memory only (so Reconnect can replay them); nothing is written to
    disk.
    """

    def __init__(
        self,
        spec: ConnectionSpec,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Connect to MUD"))
        form = QFormLayout(self)

        self._transport_combo = QComboBox()
        self._transport_combo.addItems(["Telnet", "SSH"])
        self._transport_combo.setCurrentIndex(1 if spec.transport == "ssh" else 0)

        self._host_edit = QLineEdit(spec.host)
        self._host_edit.setPlaceholderText(tr("e.g. mud.example.org"))
        self._port_spin = QSpinBox()
        self._port_spin.setRange(1, 65535)
        self._port_spin.setValue(spec.port)
        self._user_edit = QLineEdit(spec.username or default_username())
        self._password_edit = QLineEdit(spec.password)
        self._password_edit.setEchoMode(QLineEdit.Password)
        self._key_edit = QLineEdit(spec.key_file)
        self._key_edit.setPlaceholderText(tr("optional private key path"))

        self._user_label = QLabel(tr("Username:"))
        self._password_label = QLabel(tr("Password:"))
        self._key_label = QLabel(tr("Key file:"))

        form.addRow(tr("Transport:"), self._transport_combo)
        form.addRow(tr("Host:"), self._host_edit)
        form.addRow(tr("Port:"), self._port_spin)
        form.addRow(self._user_label, self._user_edit)
        form.addRow(self._password_label, self._password_edit)
        form.addRow(self._key_label, self._key_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self._transport_combo.currentIndexChanged.connect(self._on_transport_changed)
        self._on_transport_changed()

    def _on_transport_changed(self) -> None:
        ssh = self.transport == "ssh"
        for widget in (
            self._user_label,
            self._user_edit,
            self._password_label,
            self._password_edit,
            self._key_label,
            self._key_edit,
        ):
            widget.setVisible(ssh)
        # Swap the default port when the field still holds the other
        # transport's default.
        if ssh and self._port_spin.value() == 23:
            self._port_spin.setValue(22)
        elif not ssh and self._port_spin.value() == 22:
            self._port_spin.setValue(23)

    @property
    def transport(self) -> str:
        return "ssh" if self._transport_combo.currentIndex() == 1 else "telnet"

    def spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            transport=self.transport,
            host=self._host_edit.text().strip(),
            port=self._port_spin.value(),
            username=self._user_edit.text().strip(),
            password=self._password_edit.text(),
            key_file=self._key_edit.text().strip(),
        )


class CommandInput(QLineEdit):
    """Single-line command input with history recall on Up/Down.

    The recall behaviour is injected by the session pane through the two
    callbacks below; this widget never talks to the network itself.  When
    the callbacks are installed, Up/Down are always consumed so the cursor
    never jumps around inside a single-line box.  A right-click pastes the
    clipboard directly (no menu).
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.on_history_up: Optional[Callable[[], None]] = None
        self.on_history_down: Optional[Callable[[], None]] = None
        self.on_key: Optional[Callable[[], None]] = None

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        """Right-click in the command box pastes the clipboard directly."""
        clip = QApplication.clipboard().text()
        if clip:
            self.insert(clip)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.on_key is not None:
            self.on_key()
        if event.key() == Qt.Key_Up and self.on_history_up is not None:
            self.on_history_up()
            return
        if event.key() == Qt.Key_Down and self.on_history_down is not None:
            self.on_history_down()
            return
        super().keyPressEvent(event)


class _EventLoopThread(threading.Thread):
    """Daemon thread that owns the asyncio event loop used for network I/O."""

    def __init__(self) -> None:
        super().__init__(name="mMud-network", daemon=True)
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()

    def run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self._ready.set()
        self.loop.run_forever()

    def wait_ready(self, timeout: float = 5.0) -> bool:
        return self._ready.wait(timeout)

    def stop(self) -> None:
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except RuntimeError:
            pass  # loop already closed/stopped
        self.join(timeout=3.0)


class SessionWindow(QWidget):
    """One MUD session pane: split-capable output, hotkeys, input."""

    text_received = Signal(str)
    status_changed = Signal(str)
    network_status = Signal(str)
    session_title = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.auto_scroll = True
        # QMdiArea sizes subwindows from sizeHint; without a floor the
        # pane would collapse to almost nothing inside the frame.
        self.setMinimumSize(360, 220)

        self._history = HistoryBuffer()
        self._parser = AnsiParser()
        self._client: Optional[TelnetClient | SSHClient] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[_EventLoopThread] = None
        self._last_spec = ConnectionSpec()
        self._profiles: list[Profile] = []
        self._current_profile: Optional[Profile] = None
        self._watcher = LoginWatcher()
        self._captured_prompts = 0
        self._default_fg = DEFAULT_FG
        self._page_background = "#000000"
        self._adjusting_scroll = False
        self._frozen_scroll = 0
        self._split_active = False
        self._keywords = load_keywords()
        self._hotkeys = load_hotkeys()

        self._build_ui()

        self.text_received.connect(self._on_text)
        self.network_status.connect(self._on_status)
        self._apply_background(self._last_spec.background)
        self._set_status(tr("Disconnected."))

    # -- UI construction ----------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Output: two read-only views sharing one document inside a
        # splitter.  Normally only the bottom (live) pane is shown;
        # scrolling up splits the page (see _on_scroll).
        self._top_edit = QTextEdit(self)
        self._top_edit.setObjectName("outputTop")
        self._top_edit.setReadOnly(True)
        self._bottom_edit = QTextEdit(self)
        self._bottom_edit.setObjectName("outputLog")
        self._bottom_edit.setReadOnly(True)
        self._bottom_edit.setDocument(self._top_edit.document())
        self._bottom_edit.document().setMaximumBlockCount(5000)
        self._output = self._bottom_edit  # live pane; tests/scripts use this

        self._splitter = QSplitter(Qt.Vertical)
        self._splitter.addWidget(self._top_edit)
        self._splitter.addWidget(self._bottom_edit)
        self._splitter.setStretchFactor(0, 1)
        # Collapsed state: the splitter stays in the layout (hiding a
        # QSplitter itself breaks layout on some platforms); the top pane
        # is hidden and the handle width zeroed instead.
        self._splitter.setHandleWidth(0)
        self._top_edit.setVisible(False)
        layout.addWidget(self._splitter, stretch=1)

        # Hotkey row above the input: user-named buttons (default 1-0)
        # plus a config button.  Each button may send several lines.
        hotkey_row = QHBoxLayout()
        self._hotkey_buttons: list[QPushButton] = []
        for index, entry in enumerate(self._hotkeys):
            button = QPushButton(entry["name"])
            button.setFixedWidth(52)
            button.clicked.connect(
                lambda _checked, i=index: self._on_hotkey(i)
            )
            hotkey_row.addWidget(button)
            self._hotkey_buttons.append(button)
        hotkey_row.addStretch(1)
        self._hotkey_config_button = QPushButton(tr("Hotkeys..."))
        self._hotkey_config_button.clicked.connect(self._on_hotkey_config)
        hotkey_row.addWidget(self._hotkey_config_button)
        layout.addLayout(hotkey_row)

        self._input = CommandInput(self)
        self._input.setObjectName("commandInput")
        self._input.setPlaceholderText(tr("Type a command and press Enter"))
        self._input.returnPressed.connect(self._submit_command)
        self._input.on_history_up = self._recall_up
        self._input.on_history_down = self._recall_down
        self._input.on_key = self._reset_idle
        layout.addWidget(self._input)

        self._top_edit.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self._bottom_edit.verticalScrollBar().valueChanged.connect(self._on_scroll)

        # Clicking anywhere in the output (a child widget) also puts the
        # cursor in the input box; a pane-level mousePressEvent alone
        # never sees clicks that land on the text edits.  The re-focus is
        # deferred so it lands *after* the edit handled the press (the edit
        # would otherwise steal focus back immediately).
        self.installEventFilter(self)
        self._top_edit.installEventFilter(self)
        self._bottom_edit.installEventFilter(self)
        # The log is read-only and must never hold focus: if it did, typed
        # keys would be swallowed silently instead of reaching the input.
        self._top_edit.setFocusPolicy(Qt.NoFocus)
        self._bottom_edit.setFocusPolicy(Qt.NoFocus)
        # Selections are copied to the clipboard when the mouse is
        # released (copyAvailable only fires once, at the first character
        # of a drag, so it cannot be used for this).

        # Idle keep-alive: after IDLE_PREVENTION_SECONDS of input silence,
        # send a blank line so the server does not time us out.
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(int(IDLE_PREVENTION_SECONDS * 1000))
        self._idle_timer.timeout.connect(self._idle_keepalive)

        i18n.on_language_change(self._refresh_chrome)

    # -- status / output ----------------------------------------------------

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        """Keep the cursor in the input box.

        * Window activation (clicking the app) focuses the input.
        * Mouse presses on the output edits re-focus the input, deferred so
          the edit's own press handling cannot steal focus back.
        """
        if event.type() == QEvent.WindowActivate and watched is self:
            self._input.setFocus()
        elif (
            event.type() == QEvent.MouseButtonPress
            and watched is not self._input
        ):
            QTimer.singleShot(0, self._input.setFocus)
        elif (
            event.type() == QEvent.MouseMove
            and watched in (self._top_edit, self._bottom_edit)
            and event.buttons() & Qt.LeftButton
        ):
            # Mid-drag: copy the (growing) selection at idle so the
            # clipboard ends up with the final text even if the release
            # event takes a different path on some platforms.
            QTimer.singleShot(0, lambda w=watched: self._copy_selection(w))
        elif (
            event.type() == QEvent.MouseButtonRelease
            and watched in (self._top_edit, self._bottom_edit)
        ):
            # End of a drag/word/line selection: copy it automatically.
            self._copy_selection(watched)
        return super().eventFilter(watched, event)

    def _copy_selection(self, edit) -> None:
        """Copy the edit's current selection, if any (idempotent).

        Verifies the clipboard really received the text and falls back to
        setting it directly, so platform quirks in ``copy()`` cannot leave
        the clipboard empty or stale.
        """
        cursor = edit.textCursor()
        if not cursor.hasSelection():
            return
        edit.copy()
        text = cursor.selection().toPlainText()
        if QApplication.clipboard().text() != text:
            QApplication.clipboard().setText(text)

    def _refresh_chrome(self) -> None:
        """Live-update pane labels after a language switch."""
        self._input.setPlaceholderText(tr("Type a command and press Enter"))
        if self._hotkey_config_button is not None:
            self._hotkey_config_button.setText(tr("Hotkeys..."))

    def _set_status(self, message: str) -> None:
        self.status_changed.emit(message)

    def _on_status(self, message: str) -> None:
        """Slot: status messages from the network thread (also logged)."""
        self._set_status(message)
        self._append_plain(message + "\n")
        if message.startswith("Connected"):
            self._reset_idle()

    def _append_plain(self, text: str) -> None:
        cursor = self._output.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(self._default_fg))
        cursor.insertText(text, fmt)
        self._follow_output()

    def _on_text(self, text: str) -> None:
        """Slot: raw server text from the network thread."""
        for segment in self._parser.feed(text):
            self._append_segment(segment)
        self._handle_login(text)
        self._fire_keywords(text)

    def _append_segment(self, segment: Segment) -> None:
        cursor = self._output.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(segment.text, self._format_for(segment.style))
        self._follow_output()

    def _follow_output(self) -> None:
        """Scroll the live pane to the bottom when auto-scroll is on."""
        if self.auto_scroll:
            bar = self._output.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _on_scroll(self, _value: int) -> None:
        """Split the page when the user scrolls up; collapse when both panes
        sit at the bottom again.  The splitter line stays draggable."""
        if self._adjusting_scroll:
            return
        bar = self._output.verticalScrollBar()
        top_bar = self._top_edit.verticalScrollBar()
        if bar.value() < bar.maximum() - 2 and bar.value() > 0:
            if not self.auto_scroll:
                return  # free scrolling in a single pane
            # Freeze the inspected region on top, keep the tail live below.
            # Remember the spot now; the split is positioned after the
            # layout pass (a resize makes the live pane chase its cursor).
            self._frozen_scroll = bar.value()
            self._adjusting_scroll = True
            if not self._split_active:
                self._split_active = True
                self._top_edit.setVisible(True)
                self._splitter.setHandleWidth(5)
            QTimer.singleShot(0, self._position_split)
        elif (
            self._split_active
            and bar.value() >= bar.maximum() - 2
            and top_bar.value() >= top_bar.maximum() - 2
        ):
            self._adjusting_scroll = True
            self._split_active = False
            self._top_edit.setVisible(False)
            self._splitter.setHandleWidth(0)
            self._adjusting_scroll = False

    def _position_split(self) -> None:
        """Place the frozen pane after the splitter has been laid out."""
        top_bar = self._top_edit.verticalScrollBar()
        bar = self._output.verticalScrollBar()
        top_bar.setValue(min(self._frozen_scroll, top_bar.maximum()))
        bar.setValue(bar.maximum())
        self._adjusting_scroll = False

    def _format_for(self, style: AnsiStyle) -> QTextCharFormat:
        fmt = QTextCharFormat()
        # Resolve against the real page color so uncolored text and
        # auto-contrast behave correctly on any user-chosen background.
        fg, bg = resolve_colors(
            style.fg, style.bg if style.bg is not None else self._page_background,
            style.inverse,
        )
        fmt.setForeground(QColor(fg))
        if bg is not None:
            fmt.setBackground(QColor(bg))
        if style.bold:
            fmt.setFontWeight(QFont.Bold)
        if style.underline:
            fmt.setFontUnderline(True)
        return fmt

    def _apply_background(self, hex_color: str) -> None:
        """Set the output page color and switch the ANSI palette to match."""
        self._page_background = hex_color
        style = f"background-color: {hex_color};"
        self._top_edit.setStyleSheet(style)
        self._bottom_edit.setStyleSheet(style)
        dark = luminance(hex_color) < 128
        self._parser.set_dark_mode(dark)
        self._default_fg = _LIGHT_TEXT if dark else DEFAULT_FG

    # -- hotkeys / keywords / idle -------------------------------------------

    def _on_hotkey(self, index: int) -> None:
        """Send every non-empty line of the hotkey's command, top to bottom."""
        if index >= len(self._hotkeys):
            return
        command = self._hotkeys[index]["command"]
        if not command.strip():
            return
        self._reset_idle()
        for line in command.splitlines():
            if line.strip():
                self._send_line(line)

    def _on_hotkey_config(self) -> None:
        dialog = HotkeyDialog(self)
        if dialog.exec() == QDialog.Accepted:
            dialog.save()
            self.reload_quick_config()

    def _fire_keywords(self, text: str) -> None:
        """Auto-send the configured response when a keyword is caught."""
        for keyword, response in self._keywords:
            if keyword and keyword in text and response:
                self._send_line(response)

    def reload_quick_config(self) -> None:
        """Re-read keywords and hotkey names after a config dialog saved."""
        self._keywords = load_keywords()
        self._hotkeys = load_hotkeys()
        for button, entry in zip(self._hotkey_buttons, self._hotkeys):
            button.setText(entry["name"])

    def _reset_idle(self) -> None:
        if self._client is not None and self._client.is_connected:
            self._idle_timer.start()

    def _idle_keepalive(self) -> None:
        if self._send_line(""):
            self._idle_timer.start()

    # -- command input / history --------------------------------------------

    def _submit_command(self) -> None:
        command = self._input.text()
        if self._client is None or not self._client.is_connected:
            # Session ended (or never opened): Enter triggers a reconnect
            # instead of complaining; the typed text is kept.
            if self._last_spec.host:
                self._set_status(tr("Session ended - reconnecting..."))
                self._connect(self._last_spec)
            else:
                self._set_status(tr("Not connected - use File -> Connect..."))
            return
        self._reset_idle()
        self._watcher.user_typed()
        if not command.strip():
            self._send_line("")  # bare line, like a terminal
            return
        # Like zMUD, ";" separates commands: "l;buy re;put re back"
        # sends three lines in order.
        for part in (p.strip() for p in command.split(";")):
            if part:
                self._send_line(part)
        self._history.add(command)
        # Keep the command visible and selected so pressing Enter again
        # simply repeats it.
        self._input.selectAll()

    def _send_line(self, line: str) -> bool:
        """Queue *line* on the network thread; False when not connected."""
        if self._client is None or not self._client.is_connected:
            return False
        assert self._loop is not None
        future = asyncio.run_coroutine_threadsafe(
            self._client.send_command(line), self._loop
        )
        future.add_done_callback(self._report_send_error)
        return True

    def _report_send_error(self, future: Future) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is not None:
            self.network_status.emit(
                tr("Failed to send command: {error}", error=exc)
            )

    def _recall_up(self) -> None:
        result = self._history.up(self._input.text())
        if result is not None:
            self._set_input(result[1])

    def _recall_down(self) -> None:
        result = self._history.down()
        if result is not None:
            self._set_input(result[1])

    def _set_input(self, text: str) -> None:
        self._input.setText(text)
        self._input.setCursorPosition(len(text))

    # -- auto login -----------------------------------------------------------

    def _handle_login(self, text: str) -> None:
        """Feed the login watcher; auto-send credentials and capture prompts."""
        action = self._watcher.feed(text)
        if action is not None:
            if len(self._watcher.prompts) > self._captured_prompts:
                self._captured_prompts = len(self._watcher.prompts)
                if self._current_profile is not None:
                    self._current_profile.login_prompts = list(
                        self._watcher.prompts
                    )
                    self._persist_current_profile()
            if not self._last_spec.auto_login:
                return
            if action == "username" and self._last_spec.character:
                self._send_line(self._last_spec.character)
            elif action == "password" and self._last_spec.character_password:
                self._send_line(self._last_spec.character_password)

    def _persist_current_profile(self) -> None:
        if self._current_profile is None:
            return
        for i, profile in enumerate(self._profiles):
            if profile.id == self._current_profile.id:
                self._profiles[i] = self._current_profile
                break
        else:
            self._profiles.append(self._current_profile)
        save_profiles(self._profiles)

    # -- connection management ------------------------------------------------

    def _on_connect_menu(self) -> None:
        dialog = ConnectDialog(self._last_spec, self)
        if dialog.exec() == QDialog.Accepted and dialog.spec().host:
            self._connect(dialog.spec())

    def _on_reconnect(self) -> None:
        if self._last_spec.host:
            self._connect(self._last_spec)
        else:
            self._on_connect_menu()

    def _on_disconnect(self) -> None:
        self._teardown_client()
        self._set_status("Disconnected.")

    def _on_background_menu(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._last_spec.background), self, "Output background color"
        )
        if color.isValid():
            self._last_spec.background = color.name()
            self._apply_background(color.name())
            if self._current_profile is not None:
                self._current_profile.background = color.name()
                self._persist_current_profile()

    def _on_color_map_menu(self) -> None:
        dark = luminance(self._last_spec.background) < 128
        dialog = ColorMapDialog(dark, self)
        dialog.exec()  # changes persist via Apply/OK inside the dialog

    def _on_profiles_menu(self) -> None:
        dialog = ProfileDialog(load_profiles(), self)
        if dialog.exec() != QDialog.Accepted:
            return
        self._profiles = dialog.profiles()
        save_profiles(self._profiles)
        profile = dialog.selected_profile()
        if dialog.connect_requested() and profile is not None and profile.host:
            self._connect(
                ConnectionSpec(
                    transport=profile.transport,
                    host=profile.host,
                    port=profile.port,
                    username=profile.ssh_username,
                    password=profile.ssh_password,
                    key_file=profile.ssh_key_file,
                    character=profile.character,
                    character_password=profile.password,
                    auto_login=profile.auto_login,
                    background=profile.background,
                ),
                profile,
            )

    def _connect(
        self,
        spec: ConnectionSpec,
        profile: Optional[Profile] = None,
    ) -> None:
        self._teardown_client()
        self._parser.reset()
        self._last_spec = spec
        self._current_profile = profile
        self._watcher = LoginWatcher()
        self._captured_prompts = 0
        self._apply_background(spec.background)
        self._set_status(
            tr(
                "Connecting to {host}:{port} ({transport}) ...",
                host=spec.host,
                port=spec.port,
                transport=spec.transport.upper(),
            )
        )
        self.session_title.emit(
            f"{spec.character or 'session'} ({spec.host}:{spec.port})"
        )

        if not self._ensure_loop_thread():
            self._set_status("Failed to start the network thread.")
            return
        assert self._loop is not None

        if spec.transport == "ssh":
            self._client = SSHClient(
                spec.host,
                spec.port,
                spec.username,
                spec.password,
                spec.key_file,
                on_text=self.text_received.emit,
                on_status=self.network_status.emit,
            )
        else:
            self._client = TelnetClient(
                spec.host,
                spec.port,
                on_text=self.text_received.emit,
                on_status=self.network_status.emit,
            )
        asyncio.run_coroutine_threadsafe(self._connect_coroutine(), self._loop)

    def _ensure_loop_thread(self) -> bool:
        """Start (or reuse) the network thread; True when its loop is usable."""
        if self._loop_thread is not None and self._loop_thread.is_alive():
            return True
        thread = _EventLoopThread()
        thread.start()
        if not thread.wait_ready():
            return False
        self._loop_thread = thread
        self._loop = thread.loop
        return True

    async def _connect_coroutine(self) -> None:
        assert self._client is not None
        try:
            await self._client.connect()
        except ConnectionError as exc:
            self.network_status.emit(str(exc))
        except Exception as exc:  # surface anything unexpected, never crash
            self.network_status.emit(tr("Could not connect: {error}", error=exc))

    def _teardown_client(self) -> None:
        self._idle_timer.stop()
        client, self._client = self._client, None
        if client is None:
            return
        if self._loop is not None and self._loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(client.aclose(), self._loop)
            except RuntimeError:
                pass

    # -- focus ------------------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        """Clicking anywhere in the pane puts the cursor in the input box."""
        super().mousePressEvent(event)
        self._input.setFocus()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._teardown_client()
        if self._loop_thread is not None:
            self._loop_thread.stop()
        super().closeEvent(event)
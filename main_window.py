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
import os
import re
import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt, QTimer, QPoint, QRect, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QKeySequence,
    QPalette,
    QPainter,
    QPixmap,
    QShortcut,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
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
    strip_ansi,
)
from appearance import FontDialog, build_font, load_appearance
from background import (
    DEFAULT_TRANSPARENCY,
    alpha_for_transparency,
    fit_rect,
    load_background_settings,
    load_pixmap,
)
from color_map_dialog import ColorMapDialog
from completion import Completer, WORD_BANK_LIMIT, words_from_text
from disconnect_dialog import DisconnectDialog
from gauges import GaugeRow, load_gauges
from history_buffer import HistoryBuffer
import i18n
from i18n import tr
import settings as user_settings
from login_watcher import LoginWatcher
from macros import MacroSpec, is_valid_keys, load_macros
from profile_dialog import ProfileDialog
from profiles import (
    DEFAULT_HOTKEY_NAMES,
    HOTKEY_COUNT,
    Profile,
    default_hotkeys,
    load_keywords,
    load_profiles,
    save_profiles,
)
from quick_dialogs import HotkeyDialog
from rtt import RttBar, RttMeter
from session_log import SessionLogger, default_log_path
from ssh_client import SSHClient
from telnet_client import TelnetClient
from scripting import AliasStore, interpret_command
from speedwalk import SpeedwalkStore, parse_speedwalk, speedwalk_delay_ms
from timers import AlarmScheduler, TimerBar, TimerSpec
from triggers import (
    TriggerSpec,
    load_on_inputs,
    load_triggers,
    match_on_input,
    match_trigger,
    substitute_captures,
    trigger_matches,
)
from variables import VariableStore, substitute_variables

#: Light text used on dark pages when the server sent no colour.
_LIGHT_TEXT = "#e8e8e8"

#: Seconds of input silence before the keep-alive blank line is sent.
IDLE_PREVENTION_SECONDS = 30.0

#: Seconds between auto-reconnect retries after an unexpected drop.
#: zMUD-style: one fixed interval (the profile checkbox is the opt-out).
RECONNECT_INTERVAL_SECONDS = 15


#: ZMUD-style escape notation: "^[" stands for the ESC character (0x1b).
_ESCAPE_NOTATION_RE = re.compile(r"\^\[")

#: ESC immediately followed by a CSI parameter byte (0x30-0x3f) or final
#: byte (0x40-0x7e) but *not* its "[" (0x5b): a colour sequence written
#: without the bracket ("^[31m", "^[m") that still needs one.
_CSI_NEEDS_BRACKET_RE = re.compile(r"\x1b(?=[\x30-\x3f\x40-\x5a\x5c-\x7e])")

#: A complete CSI escape run (SGR colours etc.) - kept atomic when a
#: command line is split, so the ";" inside "38;5;75" never breaks it.
_CSI_RUN_RE = re.compile(r"\x1b\[[\x30-\x3f]*[\x20-\x2f]*[\x40-\x7e]")


def expand_escapes(text: str) -> str:
    """Replace the ZMUD-style ``^[`` notation with a real ESC (0x1b).

    ``^[`` is the Ctrl-key notation for ESC alone (like ``^M`` for CR),
    so a CSI sequence is ``^[[31m``.  A sequence written without its
    bracket (``^[31m``, ``^[m``) still gets one inserted, so ``^[31m``
    and ``^[[31m`` both mean red and ``^[m`` and ``^[[m`` both reset.
    Lets commands carry ANSI colours - ``cname ^[38;5;75m蘭吉爾斯^[m``
    is sent as one line with real escape sequences the MUD understands.
    """
    text = _ESCAPE_NOTATION_RE.sub("\x1b", text)
    return _CSI_NEEDS_BRACKET_RE.sub("\x1b[", text)


def split_commands(command: str) -> list[str]:
    """Split a command box into the lines to send.

    ``^[`` is expanded to a real ESC first, then ``;`` (the zMUD
    separator used by the input box) and newlines split - but never
    inside an ANSI escape sequence, so ``cname ^[38;5;75m名字^[m``
    stays one command instead of being chopped at the ";" of the colour
    code, and never inside a ``{…}`` body, so ``#ALIAS g {look;get
    gold}`` keeps its whole body intact (zMUD grouping).  Empty parts
    are dropped.  Used by the input box, triggers and timers.
    """
    text = expand_escapes(command)
    parts: list[str] = []
    current: list[str] = []
    index = 0
    length = len(text)
    depth = 0  # "{…}" nesting: separators inside a body belong to it
    while index < length:
        char = text[index]
        if char == "\x1b":
            run = _CSI_RUN_RE.match(text, index)
            if run is not None:
                current.append(run.group(0))  # colour codes are atomic
                index = run.end()
                continue
            current.append(char)  # lone ESC: keep it, move on
            index += 1
            continue
        if char == "{":
            depth += 1
            current.append(char)
            index += 1
            continue
        if char == "}":
            depth = max(0, depth - 1)  # an unbalanced "}" never goes negative
            current.append(char)
            index += 1
            continue
        if depth == 0 and (char == ";" or char == "\n"):
            part = "".join(current).strip()
            if part:
                parts.append(part)
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def copy_selection_to_clipboard(edit: QTextEdit) -> None:
    """Copy *edit*'s selection to the clipboard (idempotent, verified).

    ``copy()`` is tried first; when the clipboard still does not hold the
    selection the text is set directly, so platform quirks in ``copy()``
    can never leave the clipboard empty or stale.
    """
    cursor = edit.textCursor()
    if not cursor.hasSelection():
        return
    text = cursor.selection().toPlainText()
    clip = QApplication.clipboard()
    if clip.text() == text:
        return
    edit.copy()
    if clip.text() != text:
        clip.setText(text)


class _LogEdit(QTextEdit):
    """Output pane that auto-copies its selection (zMUD-style).

    Selecting text in the log copies it to the clipboard as soon as the
    mouse button comes up - or while a drag is still growing the
    selection.  The pane's ``copyAvailable`` monitor is the backstop for
    platforms where these events take a different route.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._copy_scheduled = False

    def _auto_copy_soon(self) -> None:
        """Coalesce the many singleShot copies a fast drag would queue."""
        if self._copy_scheduled:
            return
        self._copy_scheduled = True

        def run() -> None:
            self._copy_scheduled = False
            copy_selection_to_clipboard(self)

        QTimer.singleShot(0, run)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        super().mouseReleaseEvent(event)
        # Drag, double-click word and triple-click line all end here.
        self._auto_copy_soon()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        super().mouseMoveEvent(event)
        if event.buttons() & Qt.LeftButton:
            self._auto_copy_soon()


@dataclass
class ConnectionSpec:
    """Everything needed to (re)open a connection."""

    transport: str = "telnet"  # "telnet" or "ssh"
    host: str = ""
    port: int = 23
    username: str = ""  # SSH username (optional: the tunnel may need none)
    password: str = ""  # SSH password (optional)
    key_file: str = ""  # optional unencrypted private key
    ssh_auth: bool = False  # v0.4.0: authenticate the SSH tunnel (else none)
    character: str = ""  # MUD login name, validated inside the tunnel
    character_password: str = ""
    auto_login: bool = False
    # zMUD-style: retry every RECONNECT_INTERVAL_SECONDS after an
    # unexpected drop (the profile checkbox is the opt-out).
    auto_reconnect: bool = True
    background: str = "#e6e6e6"  # native gray (the app chrome)


def spec_from_profile(profile: Profile) -> ConnectionSpec:
    """Build the runtime connection spec for a saved profile.

    Shared by the profile-dialog connect flow and the launch flow, so
    both open exactly the same connection (including the auto-reconnect
    and auto-login settings).
    """
    return ConnectionSpec(
        transport=profile.transport,
        host=profile.host,
        port=profile.port,
        username=profile.ssh_username,
        password=profile.ssh_password,
        key_file=profile.ssh_key_file,
        ssh_auth=profile.ssh_auth,
        character=profile.character,
        character_password=profile.password,
        auto_login=profile.auto_login,
        auto_reconnect=profile.auto_reconnect,
        background=profile.background,
    )


class CommandInput(QLineEdit):
    """Single-line command input with history recall on Up/Down.

    The recall behaviour is injected by the session pane through the two
    callbacks below; this widget never talks to the network itself.  When
    the callbacks are installed, Up/Down are always consumed so the cursor
    never jumps around inside a single-line box.  Right-click pastes the
    clipboard directly while the zMUD-style "right-click pastes" option
    is on (off by default); with the option off the standard Qt menu is
    shown.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.on_history_up: Optional[Callable[[], None]] = None
        self.on_history_down: Optional[Callable[[], None]] = None
        self.on_key: Optional[Callable[[], None]] = None
        #: Tab / Shift+Tab completion (the argument says Shift was pressed).
        self.on_complete: Optional[Callable[[bool], None]] = None

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        """Right-click: paste the clipboard directly when enabled."""
        if user_settings.get_setting("right_click_paste"):
            clip = QApplication.clipboard().text()
            if clip:
                self.insert(clip)
            event.accept()
        else:
            super().contextMenuEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.on_key is not None:
            self.on_key()
        if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            if self.on_complete is not None:
                # Completion replaces focus travel: Tab never leaves the box.
                self.on_complete(bool(event.modifiers() & Qt.ShiftModifier))
                return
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
    #: Emitted when the server drops the link on its own (auto-reconnect).
    connection_lost = Signal()
    #: The disconnect dialog chose "close this session window" (v0.4.0).
    close_session = Signal()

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
        self._page_background = "#e6e6e6"  # native gray
        self._adjusting_scroll = False
        self._frozen_scroll = 0
        self._split_active = False
        self._keywords = load_keywords()
        # v0.4.0: the hotkey row belongs to the connected profile;
        # until one is associated the pane shows the empty 1-0 defaults.
        self._hotkeys = default_hotkeys()
        self._triggers = load_triggers()
        self._on_inputs = load_on_inputs()
        # Current state index of each multi-state trigger (by list position,
        # reset on reload); session-scoped, like the variables below.
        self._multistate_state: dict[int, int] = {}
        # zMUD scripting core (session-scoped, in-memory): "#VAR" variables
        # and "#ALIAS" definitions live as long as this pane.
        self._variables = VariableStore()
        self._aliases = AliasStore()
        # zMUD speedwalking + gauges (M3): recorded paths and the live
        # gauge specs.  The speedwalk queue/timer are built with the UI.
        self._speedwalks = SpeedwalkStore()
        self._speedwalks.load()
        self._gauges = load_gauges()
        self._speedwalk_queue: list[str] = []
        # M4 session polish: per-session text log, one-shot #ALARM alarms,
        # key-bound macros, tab completion and auto-reconnect state.
        self._logger = SessionLogger()
        self._alarms = AlarmScheduler(self)
        self._alarms.fire_handler = self._fire_alarm
        self._macros = load_macros()
        self._macro_shortcuts: list[QShortcut] = []
        self._completer = Completer()
        self._recent_words: deque[str] = deque(maxlen=WORD_BANK_LIMIT)
        self._user_disconnected = False
        # v0.4.0: RTT estimation (command sent -> first server text) and
        # the disconnect-dialog guard (one dialog at a time per pane).
        self._rtt = RttMeter()
        self._disconnect_dialog: Optional[DisconnectDialog] = None
        # v0.3.0 backdrop: the configured image (None when unset or
        # corrupt), its fit mode and the terminal transparency; refreshed
        # by _apply_background and painted by paintEvent.
        self._bg_pixmap: Optional[QPixmap] = None
        self._bg_path = ""
        self._bg_fit = "fill"
        self._bg_transparency = DEFAULT_TRANSPARENCY
        self._user_fg: Optional[str] = None
        #: (monotonic time, line) of commands this pane just sent; used to
        #: break trigger echo loops (a command containing its own pattern).
        self._sent_guard: deque[tuple[float, str]] = deque(maxlen=32)
        #: Selection-poll state for the auto-copy monitor (see
        #: _on_copy_available / _monitor_copy).
        self._last_copied_text: Optional[str] = None
        self._copy_stable_ticks = 0

        self._build_ui()

        self.text_received.connect(self._on_text)
        self.network_status.connect(self._on_status)
        self.connection_lost.connect(self._on_connection_lost)
        self._apply_background(self._last_spec.background)
        self._set_status(tr("Disconnected."))
        self._install_macros()

    # -- UI construction ----------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Output: two read-only views sharing one document inside a
        # splitter.  Normally only the bottom (live) pane is shown;
        # scrolling up splits the page (see _on_scroll).  Both are
        # _LogEdit so a mouse selection auto-copies (zMUD-style).
        self._top_edit = _LogEdit(self)
        self._top_edit.setObjectName("outputTop")
        self._top_edit.setReadOnly(True)
        self._bottom_edit = _LogEdit(self)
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

        # Bottom cluster (v0.4.0): the hotkey row, timers, gauges, the RTT
        # bar and the command input pinned together just above the window
        # bottom.  The output above keeps all remaining space (stretch=1),
        # so the timer/trigger area sits right above the input instead of
        # floating under the output.
        bottom_cluster = QVBoxLayout()
        bottom_cluster.setContentsMargins(0, 0, 0, 0)
        bottom_cluster.setSpacing(6)

        # Hotkey row (1-0 + Hotkeys...): user-named buttons that send
        # their command lines; the row belongs to the connected profile.
        bottom_cluster.addLayout(self._build_hotkey_row())

        # Repeat timers (zMUD-style); hidden while no timers are configured.
        self._timer_bar = TimerBar(self)
        self._timer_bar.fire_handler = self._fire_timer
        bottom_cluster.addWidget(self._timer_bar)

        # zMUD gauges (HP/mana/status bars); hidden while none configured.
        self._gauge_row = GaugeRow(self)
        self._gauge_row.reload(self._gauges)
        bottom_cluster.addWidget(self._gauge_row)

        # Latency bar (3x taller, color only up to the current latency).
        self._rtt_bar = RttBar(self)
        bottom_cluster.addWidget(self._rtt_bar)

        # Input row: the H history button + the command input.
        input_row = QHBoxLayout()
        self._history_button = QPushButton("H", self)
        self._history_button.setFixedWidth(30)
        self._history_button.setToolTip(tr("Recent commands"))
        self._history_button.clicked.connect(self._show_history_menu)
        input_row.addWidget(self._history_button)
        self._input = CommandInput(self)
        self._input.setObjectName("commandInput")
        self._input.setPlaceholderText(tr("Type a command and press Enter"))
        self._input.returnPressed.connect(self._submit_command)
        self._input.on_history_up = self._recall_up
        self._input.on_history_down = self._recall_down
        self._input.on_key = self._reset_idle
        self._input.on_complete = self._complete_command
        input_row.addWidget(self._input, stretch=1)
        bottom_cluster.addLayout(input_row)
        layout.addLayout(bottom_cluster)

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
        # Right-click on the output: paste the clipboard into the command
        # box when the option is on (default off), otherwise a menu with
        # Copy - the manual fallback next to the automatic copy.
        for edit in (self._top_edit, self._bottom_edit):
            edit.setContextMenuPolicy(Qt.CustomContextMenu)
            edit.customContextMenuRequested.connect(
                lambda _pos, e=edit: self._on_log_context_menu(e, _pos)
            )

        # Auto-copy backstop: copyAvailable fires once when a selection
        # appears and once when it disappears; while a selection lives, a
        # short poll keeps the clipboard in sync as the selection grows -
        # mouse-event delivery alone proved unreliable across platforms.
        self._copy_monitor = QTimer(self)
        self._copy_monitor.setInterval(150)
        self._copy_monitor.timeout.connect(self._monitor_copy)
        for edit in (self._top_edit, self._bottom_edit):
            edit.copyAvailable.connect(self._on_copy_available)

        # Idle keep-alive: after IDLE_PREVENTION_SECONDS of input silence,
        # send a blank line so the server does not time us out.
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(int(IDLE_PREVENTION_SECONDS * 1000))
        self._idle_timer.timeout.connect(self._idle_keepalive)

        # Speedwalk playback: sends one queued direction per tick at the
        # configured speed (see _start_speedwalk / _speedwalk_tick).
        self._speedwalk_timer = QTimer(self)
        self._speedwalk_timer.timeout.connect(self._speedwalk_tick)

        i18n.on_language_change(self._refresh_chrome)
        self.apply_appearance()

    # -- status / output ----------------------------------------------------

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        """Keep the cursor in the input box.

        * Window activation (clicking the app) focuses the input.
        * Mouse presses on the output edits re-focus the input, deferred so
          the edit's own press handling cannot steal focus back.

        Auto-copy of output selections lives in :class:`_LogEdit` and the
        ``copyAvailable`` monitor instead - mouse-event delivery on the
        read-only log proved unreliable across platforms.
        """
        if event.type() == QEvent.WindowActivate and watched is self:
            self._input.setFocus()
        elif (
            event.type() == QEvent.MouseButtonPress
            and watched is not self._input
        ):
            QTimer.singleShot(0, self._input.setFocus)
        return super().eventFilter(watched, event)

    def _on_copy_available(self, available: bool) -> None:
        """Track selections: poll the clipboard while one is alive."""
        if available:
            # Force the first poll tick to copy (a new selection always
            # wins, even when its text equals an older one).
            self._last_copied_text = None
            self._copy_stable_ticks = 0
            self._copy_monitor.start()
        else:
            self._copy_monitor.stop()

    def _monitor_copy(self) -> None:
        """Keep the clipboard in sync with whichever pane holds a selection.

        Polls while a selection is alive; once the selection stops changing
        for ~1.2 s the polling stops (the copy is final by then), so a
        lingering selection can never stomp the clipboard of another
        application.
        """
        for edit in (self._top_edit, self._bottom_edit):
            cursor = edit.textCursor()
            if not cursor.hasSelection():
                continue
            text = cursor.selection().toPlainText()
            if text == self._last_copied_text:
                self._copy_stable_ticks += 1
                if self._copy_stable_ticks >= 8:  # ~1.2 s unchanged
                    self._copy_monitor.stop()
                return
            self._last_copied_text = text
            self._copy_stable_ticks = 0
            copy_selection_to_clipboard(edit)

    def _on_log_context_menu(self, edit: QTextEdit, pos) -> None:
        """Right-click on the output: paste, or the Copy/Logging menu.

        With the zMUD-style "right-click pastes" option on, the clipboard
        is inserted into the command box directly (the log itself is
        read-only); with the option off a small menu offers Copy plus the
        v0.4.0 logging toggle - "Start Logging..." asks where the
        (ANSI-style) log goes, then keeps writing until stopped or the
        session window closes.
        """
        if user_settings.get_setting("right_click_paste"):
            clip = QApplication.clipboard().text()
            if clip:
                self._input.insert(clip)
            return
        menu = QMenu(self)
        copy_action = menu.addAction(tr("Copy"))
        copy_action.setEnabled(bool(edit.textCursor().hasSelection()))
        menu.addSeparator()
        stop_action = None
        start_action = None
        if self._logger.is_active:
            stop_action = menu.addAction(tr("Stop Logging"))
        else:
            start_action = menu.addAction(tr("Start Logging..."))
        chosen = menu.exec(edit.mapToGlobal(pos))
        if chosen is copy_action:
            edit.copy()
        elif chosen is stop_action:
            self._stop_logging()
        elif chosen is start_action:
            self._start_logging_dialog()

    def _stop_logging(self) -> None:
        self._logger.stop()
        self._append_plain(tr("Session logging stopped.") + "\n")

    def _start_logging_dialog(self) -> None:
        """Ask where the (ANSI-style) log goes, then keep writing to it."""
        chosen, _filter = QFileDialog.getSaveFileName(
            self,
            tr("Save log file"),
            default_log_path(),
            "Log files (*.log);;All files (*)",
        )
        if not chosen:
            return
        self._logger.timestamp = bool(
            user_settings.get_setting("log_timestamps")
        )
        self._logger.raw = True  # ANSI log style: escape codes are kept
        target = self._logger.start(chosen)
        if target:
            self._append_plain(tr("Logging to {path}.", path=target) + "\n")
        else:
            self._append_plain(tr("Could not start session logging.") + "\n")

    def _refresh_chrome(self) -> None:
        """Live-update pane labels after a language switch."""
        self._input.setPlaceholderText(tr("Type a command and press Enter"))
        if self._hotkey_config_button is not None:
            self._hotkey_config_button.setText(tr("Hotkeys..."))
        self._timer_bar.refresh_labels()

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
        self._logger.write(text)
        self._recent_words.extend(words_from_text(text))
        # RTT sample: the first server text after a send completes one.
        self._rtt.note_text()
        self._rtt_bar.set_value(self._rtt.value)
        for segment in self._parser.feed(text):
            self._append_segment(segment)
        self._handle_login(text)
        self._fire_keywords(text)
        self._fire_triggers(text)
        self._gauge_row.update_from(text)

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
        if style.fg is None and self._user_fg:
            # The personal text colour applies to uncolored text only;
            # server-chosen ANSI colours always win.  The contrast guard
            # still applies so the choice can never make text invisible.
            fg = self._user_fg
            if bg is not None and abs(luminance(fg) - luminance(bg)) < 60:
                fg = _LIGHT_TEXT if luminance(bg) < 128 else DEFAULT_FG
        fmt.setForeground(QColor(fg))
        if bg is not None:
            fmt.setBackground(QColor(bg))
        if style.bold:
            fmt.setFontWeight(QFont.Bold)
        if style.underline:
            fmt.setFontUnderline(True)
        return fmt

    def _apply_background(self, hex_color: str) -> None:
        """Set the output page color and switch the ANSI palette to match.

        With a background image configured (and loadable) the page edits
        get a translucent ``#AARRGGBB`` background so the image - painted
        behind them by :meth:`paintEvent` - shows through the text; a
        missing or corrupt file falls back to the solid color, so the
        feature can never break a session.
        """
        self._page_background = hex_color
        path, fit, transparency = load_background_settings()
        if path != self._bg_path or self._bg_pixmap is None:
            self._bg_path = path
            self._bg_pixmap = load_pixmap(path)  # None: missing/corrupt
        self._bg_fit = fit
        self._bg_transparency = transparency
        if self._bg_pixmap is not None:
            alpha = alpha_for_transparency(transparency)
            color = QColor(hex_color)
            style = (
                f"background-color: #{alpha:02x}"
                f"{color.red():02x}{color.green():02x}{color.blue():02x};"
            )
        else:
            style = f"background-color: {hex_color};"
        self._top_edit.setStyleSheet(style)
        self._bottom_edit.setStyleSheet(style)
        dark = luminance(hex_color) < 128
        self._parser.set_dark_mode(dark)
        auto_fg = _LIGHT_TEXT if dark else DEFAULT_FG
        # The personal text colour (Options -> Font...) wins over the
        # theme default for uncolored text.
        self._default_fg = self._user_fg or auto_fg
        self.update()  # repaint the backdrop (image or solid color)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        """Paint the page backdrop: the solid color, plus the image.

        The whole window is first painted with the system default chrome
        gray (the app palette's Window color) so the bottom cluster -
        hotkey row, timer bar, gauges, RTT bar, H button + input row -
        never inherits the page background; only the output area (the
        splitter) is painted with the profile's background.  The image is
        clipped to the splitter area only: the keypad, RTT bar and
        command input below stay solid.  It is scaled per the fit mode
        (``fill`` covers and crops, ``fit`` letterboxes, ``stretch``
        ignores proportions); the translucent edits composite over it.
        """
        super().paintEvent(event)
        painter = QPainter(self)
        try:
            app = QApplication.instance()
            chrome = "#e6e6e6"
            if app is not None:
                chrome = app.palette().color(QPalette.Window).name()
            painter.fillRect(self.rect(), QColor(chrome))
            area = self._splitter.geometry()
            painter.fillRect(area, QColor(self._page_background))
            pixmap = self._bg_pixmap
            if pixmap is not None and not pixmap.isNull():
                painter.save()
                painter.setClipRect(area)
                x, y, w, h = fit_rect(
                    pixmap.width(),
                    pixmap.height(),
                    area.width(),
                    area.height(),
                    self._bg_fit,
                )
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                painter.drawPixmap(
                    QRect(area.x() + x, area.y() + y, w, h), pixmap
                )
                painter.restore()
        finally:
            painter.end()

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
                self._send_line(self._expand_text(line))

    def _build_hotkey_row(self) -> QHBoxLayout:
        """The single-row hotkey strip: 1-0 + Hotkeys...

        The row sits above the timer bar and edits the *connected
        profile's* hotkeys (the Hotkeys... button stays disabled while
        no profile is associated).
        """
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self._hotkey_buttons: list[QPushButton] = []
        for index in range(HOTKEY_COUNT):
            button = QPushButton(DEFAULT_HOTKEY_NAMES[index])
            button.setFixedWidth(46)
            button.clicked.connect(
                lambda _checked, i=index: self._on_hotkey(i)
            )
            row.addWidget(button)
            self._hotkey_buttons.append(button)
        row.addStretch(1)
        self._hotkey_config_button = QPushButton(tr("Hotkeys..."))
        self._hotkey_config_button.clicked.connect(self._on_hotkey_config)
        row.addWidget(self._hotkey_config_button)
        self._refresh_keypad()
        return row

    def _refresh_keypad(self) -> None:
        """Sync the keypad labels + the Setting button with the profile."""
        for index, button in enumerate(self._hotkey_buttons):
            entry = (
                self._hotkeys[index] if index < len(self._hotkeys) else None
            )
            button.setText(
                entry["name"]
                if entry
                else DEFAULT_HOTKEY_NAMES[index]
            )
        # Hotkey settings belong to a profile: nothing to edit until one
        # is connected, so the Setting button stays greyed out.
        self._hotkey_config_button.setEnabled(
            self._current_profile is not None
        )

    def _on_hotkey_config(self) -> None:
        """Edit the connected profile's ten hotkeys (per-profile)."""
        if self._current_profile is None:
            return  # the Setting button is disabled without a profile
        dialog = HotkeyDialog(self, self._hotkeys)
        if dialog.exec() == QDialog.Accepted:
            self._hotkeys = dialog.entries()
            self._current_profile.hotkeys = self._hotkeys
            self._persist_current_profile()
            self._refresh_keypad()

    def _fire_keywords(self, text: str) -> None:
        """Auto-send the configured response when a keyword is caught."""
        for keyword, response in self._keywords:
            if keyword and keyword in text and response:
                self._send_line(self._expand_text(response))

    def _fire_triggers(self, text: str) -> None:
        """Send configured commands when server text matches (zMUD-style).

        Matching is per visible line (ANSI escapes stripped), like zMUD
        triggers.  Lines identical to a command this pane just sent are
        skipped for two seconds, so a command that contains its own
        trigger pattern cannot echo-loop.  Trigger kinds: "auto" and
        "regex" match the line directly; "multistate" steps a per-session
        state machine (see :meth:`_fire_multistate`).
        """
        plain = strip_ansi(text)
        if not plain.strip():
            return
        now = time.monotonic()
        while self._sent_guard and now - self._sent_guard[0][0] > 2.0:
            self._sent_guard.popleft()
        guard = {line for _, line in self._sent_guard}
        for line in plain.splitlines():
            for index, trigger in enumerate(self._triggers):
                if not trigger.enabled or line in guard:
                    continue
                if trigger.kind == "multistate":
                    self._fire_multistate(trigger, index, line, now)
                else:
                    self._fire_trigger_command(trigger, line, now)

    def _fire_trigger_command(
        self, trigger: TriggerSpec, line: str, now: float
    ) -> None:
        """Match one auto/regex trigger and send its commands.

        For a "regex" trigger the capture groups are substituted into the
        command first (``%1``-``%9``), exactly like zMUD.
        """
        hit = match_trigger(trigger, line)
        if not hit.matched:
            return
        command = trigger.command
        if trigger.kind == "regex":
            command = substitute_captures(command, hit.captures)
        for part in split_commands(command):
            sent = self._expand_text(part)
            if self._send_line(sent):
                self._sent_guard.append((now, sent))

    def _fire_multistate(
        self, trigger: TriggerSpec, index: int, line: str, now: float
    ) -> None:
        """Step a multi-state trigger's state machine on *line*.

        The current state's pattern is matched with the usual wildcard /
        substring rules; on a match its commands are sent and the state
        advances (wrapping around at the end).  The state lives in this
        pane only and is reset by :meth:`reload_config`.
        """
        states = trigger.states
        if not states:
            return
        current = self._multistate_state.get(index, 0)
        if current >= len(states):
            current = 0
        state = states[current]
        if not state.pattern or not trigger_matches(state.pattern, line):
            return
        for part in split_commands(state.command):
            sent = self._expand_text(part)
            if self._send_line(sent):
                self._sent_guard.append((now, sent))
        self._multistate_state[index] = (current + 1) % len(states)

    def _fire_timer(self, spec: TimerSpec) -> None:
        """A repeat timer reached zero: send its commands, it restarts."""
        for part in split_commands(spec.command):
            self._send_line(self._expand_text(part))
        self._reset_idle()
        self._set_status(tr("Timer {name} fired.", name=spec.name))

    def reload_config(self) -> None:
        """Re-read quick config after a dialog saved."""
        self._keywords = load_keywords()
        self._triggers = load_triggers()
        self._on_inputs = load_on_inputs()
        # Multi-state positions refer to the trigger list, which may have
        # just changed; start the state machines fresh.
        self._multistate_state = {}
        self._speedwalks.load()
        self._gauges = load_gauges()
        self._gauge_row.reload(self._gauges)
        self._macros = load_macros()
        self._install_macros()
        # Hotkeys are per-profile now (v0.4.0): resync the row with
        # whatever the connected profile carries.
        self._refresh_keypad()
        self._timer_bar.reload()
        self.apply_appearance()

    def apply_appearance(self) -> None:
        """Apply the saved personal font/colour (Options -> Font...)."""
        appearance = load_appearance()
        font = build_font(appearance)
        default_font = QApplication.font()
        for edit in (self._top_edit, self._bottom_edit):
            edit.setFont(font if font is not None else default_font)
        self._input.setFont(font if font is not None else default_font)
        self._user_fg = appearance.text_color or None
        self._apply_background(self._page_background)

    def _reset_idle(self) -> None:
        if self._client is not None and self._client.is_connected:
            self._idle_timer.start()

    def _idle_keepalive(self) -> None:
        if self._send_line(""):
            self._idle_timer.start()

    # -- speedwalk -----------------------------------------------------------

    def _try_speedwalk(self, command: str) -> bool:
        """Interpret a leading-"." line as a speedwalk; True if handled.

        The body is either a recorded path name (played back as recorded)
        or a speedwalk string ("2n e 3s").  When neither resolves to a
        direction the line is left for normal processing, so a stray "."
        never swallows a command.
        """
        body = command.strip()[1:].strip()
        if not body:
            return False
        if self._speedwalks.has(body):
            directions = parse_speedwalk(self._speedwalks.get(body))
        else:
            directions = parse_speedwalk(body)
        if not directions:
            return False  # not a speedwalk: send it as ordinary text
        self._start_speedwalk(directions)
        return True

    def _start_speedwalk(self, directions: list[str]) -> None:
        """Queue *directions* and play them back at the configured speed."""
        self._speedwalk_queue = list(directions)
        self._speedwalk_timer.setInterval(speedwalk_delay_ms())
        self._speedwalk_timer.start()
        self._speedwalk_tick()  # send the first direction immediately

    def _speedwalk_tick(self) -> None:
        """Send the next queued direction; stop when the queue drains."""
        if not self._speedwalk_queue:
            self._speedwalk_timer.stop()
            return
        direction = self._speedwalk_queue.pop(0)
        self._send_line(direction)
        if not self._speedwalk_queue:
            self._speedwalk_timer.stop()

    # -- session logging / alarms / macros / completion ----------------------

    def _start_session_log(self, path: str = "") -> None:
        """Begin logging this session, honouring the saved log options."""
        self._logger.timestamp = bool(
            user_settings.get_setting("log_timestamps")
        )
        self._logger.raw = bool(user_settings.get_setting("log_raw"))
        target = self._logger.start(path)
        if target:
            self._append_plain(tr("Logging to {path}.", path=target) + "\n")
        else:
            self._append_plain(tr("Could not start session logging.") + "\n")

    def _handle_log_command(self, args: str) -> None:
        """Act on ``#LOG``: ``on`` / ``off`` / a file path (empty = on)."""
        args = args.strip()
        if args.lower() == "off":
            self._logger.stop()
            self._append_plain(tr("Session logging stopped.") + "\n")
        elif not args or args.lower() == "on":
            self._start_session_log()
        else:
            self._start_session_log(os.path.expanduser(args))

    def _fire_alarm(self, command: str) -> None:
        """A one-shot ``#ALARM`` reached zero: send its command, once."""
        for part in split_commands(command):
            self._send_line(self._expand_text(part))
        self._reset_idle()
        self._set_status(tr("Alarm fired."))

    def _install_macros(self) -> None:
        """(Re)bind the configured macros; stale shortcuts are removed.

        A macro whose key sequence Qt cannot parse - or whose command is
        empty - is never bound, so a typo can never swallow a keystroke.
        """
        for shortcut in self._macro_shortcuts:
            shortcut.deleteLater()
        self._macro_shortcuts = []
        for spec in self._macros:
            if not is_valid_keys(spec.keys) or not spec.command.strip():
                continue
            shortcut = QShortcut(QKeySequence(spec.keys.strip()), self)
            shortcut.activated.connect(
                lambda _checked, m=spec: self._fire_macro(m)
            )
            self._macro_shortcuts.append(shortcut)

    def _fire_macro(self, spec: MacroSpec) -> None:
        """A macro's key combination: send its text like a hotkey does."""
        self._reset_idle()
        for part in split_commands(spec.command):
            self._send_line(self._expand_text(part))

    def _complete_command(self, shift: bool) -> None:
        """Tab completes from history; Shift+Tab from recent server words.

        Only the word before the cursor is replaced, so ``go north`` stays
        intact while ``no`` completes to ``north``.  With nothing matching
        the keystroke does nothing (the line is never mangled).
        """
        text = self._input.text()
        pos = self._input.cursorPosition()
        words = text[:pos].split()
        if not words:
            return  # nothing typed yet: there is no prefix to complete
        prefix = words[-1]
        if shift:
            candidates = list(reversed(self._recent_words))  # newest first
        else:
            candidates = list(reversed(self._history.entries))
        completion = self._completer.next(prefix, candidates)
        if completion is None:
            return
        start = pos - len(prefix)
        self._set_input(text[:start] + completion + text[pos:])

    # -- auto-reconnect --------------------------------------------------------

    def _on_connection_lost(self) -> None:
        """An unexpected drop: ask the user what to do next.

        The disconnect dialog carries the 15 s countdown itself; when it
        runs out - or the dialog is dismissed without a choice - the
        default action reconnects the same session (zMUD-style).  Manual
        disconnects and opted-out profiles never get the dialog.
        """
        if (
            self._user_disconnected
            or not self._last_spec.auto_reconnect
            or self._disconnect_dialog is not None
        ):
            return
        dialog = DisconnectDialog(
            self,
            load_profiles(),
            self._current_profile,
            RECONNECT_INTERVAL_SECONDS,
        )
        self._disconnect_dialog = dialog
        dialog.exec()
        action = dialog.action()
        self._disconnect_dialog = None
        if action == DisconnectDialog.CLOSE_WINDOW:
            self.close_session.emit()
        elif action == DisconnectDialog.QUIT:
            QApplication.instance().quit()
        else:
            self._connect(self._last_spec, self._current_profile)

    # -- command input / history --------------------------------------------

    def _expand_text(self, text: str) -> str:
        """Apply zMUD alias expansion and ``@name`` variable substitution.

        Used by every automation sender (hotkeys, keywords, triggers,
        timers) so configured commands can reference variables and other
        aliases, exactly like zMUD.
        """
        text = self._aliases.expand(text)
        return substitute_variables(text, self._variables)

    def _interpret_local(self, line: str) -> bool:
        """Run a zMUD ``#command`` locally; True when it was consumed.

        ``#ECHO`` prints its text to the output page; the other ``#command``s
        (variables, aliases, arithmetic) mutate the session stores.  A line
        that is not a known command is left for the normal send path.
        """
        result = interpret_command(
            line,
            self._variables,
            self._aliases,
            self._speedwalks,
            self._alarms,
        )
        if result.echo:
            self._append_plain(result.echo + "\n")
        if result.command == "PATH":
            self._speedwalks.save()  # #PATH recordings persist to paths.json
        if result.command == "LOG":
            self._handle_log_command(result.payload)
        return result.consumed

    def _submit_command(self) -> None:
        command = self._input.text()
        self._completer.reset()  # a new line starts a fresh completion cycle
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
        # zMUD speedwalk: a leading "." plays a recorded path or walks the
        # directions that follow it, at the configured speed.  When the
        # line does not resolve to directions it falls through to normal
        # processing (sent as ordinary text).
        if command.strip().startswith("."):
            if self._try_speedwalk(command):
                self._history.add(command)
                self._input.clear()
                return
        # zMUD automation: aliases expand first (an alias may expand to
        # several "; "-separated commands), a "#command" runs locally and is
        # never sent, and "@name" variables are substituted into what remains.
        # ";" still splits the result into ordered lines, and escape sequences
        # stay atomic (a colour code's own ";" never chops a command in half).
        had_plain_command = False
        for part in split_commands(self._aliases.expand(command)):
            if self._interpret_local(part):
                continue
            had_plain_command = True
            # zMUD ON INPUT: a configured rule may rewrite or cancel the
            # line before it reaches the server.
            on_input = match_on_input(self._on_inputs, part)
            if on_input is not None:
                if not on_input.command.strip():
                    continue  # cancelled: nothing is sent
                part = on_input.command
            self._send_line(substitute_variables(part, self._variables))
        self._history.add(command)
        if had_plain_command:
            # Keep the command visible and selected so pressing Enter again
            # simply repeats it.
            self._input.selectAll()
        else:
            # The line was consumed by "#command"s; there is nothing to repeat.
            self._input.clear()

    def _send_line(self, line: str) -> bool:
        """Queue *line* on the network thread; False when not connected.

        The ZMUD-style ``^[`` notation is expanded to a real ESC here,
        so every sender (input, hotkeys, keywords, triggers, timers,
        auto-login) can carry ANSI colours.
        """
        if self._client is None or not self._client.is_connected:
            return False
        line = expand_escapes(line)
        assert self._loop is not None
        future = asyncio.run_coroutine_threadsafe(
            self._client.send_command(line), self._loop
        )
        future.add_done_callback(self._report_send_error)
        self._rtt.note_send()  # the next server text completes one sample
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

    def _show_history_menu(self) -> None:
        """The H button: the session's recent commands, newest first."""
        menu = QMenu(self)
        entries = self._history.recent(20)
        if not entries:
            empty = menu.addAction(tr("(no commands yet)"))
            empty.setEnabled(False)
        else:
            for entry in entries:
                shown = entry if len(entry) <= 48 else entry[:45] + "..."
                action = menu.addAction(shown)
                action.triggered.connect(
                    lambda _checked, cmd=entry: self._run_history_command(cmd)
                )
        point = self._history_button.mapToGlobal(
            QPoint(0, self._history_button.height())
        )
        menu.exec(point)

    def _run_history_command(self, command: str) -> None:
        """Re-run a recent command through the full input pipeline."""
        self._input.setText(command)
        self._submit_command()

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
        # Match by the internal uid (unique by construction), so this can
        # never overwrite a different profile.
        for i, profile in enumerate(self._profiles):
            if profile.uid == self._current_profile.uid:
                self._profiles[i] = self._current_profile
                break
        else:
            self._profiles.append(self._current_profile)
        save_profiles(self._profiles)

    # -- connection management ------------------------------------------------

    def _on_reconnect(self) -> None:
        """Reconnect the previous session; pick a profile when there is none.

        With a previous session this simply reopens it (keeping the
        profile association so auto-login keeps persisting).  With no
        previous session - a brand-new pane - it opens the profile
        database, the same place File -> Connect... goes (zMUD's
        Reconnect opens its character database too).
        """
        if self._last_spec.host:
            self._connect(self._last_spec, self._current_profile)
        else:
            self._on_profiles_menu()

    def _on_disconnect(self) -> None:
        self._user_disconnected = True  # deliberate: never auto-reconnect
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
            self._connect(spec_from_profile(profile), profile)

    def _connect(
        self,
        spec: ConnectionSpec,
        profile: Optional[Profile] = None,
    ) -> None:
        self._teardown_client()
        self._user_disconnected = False  # a fresh connect may auto-retry
        self._parser.reset()
        self._last_spec = spec
        self._current_profile = profile
        # Per-profile hotkeys (v0.4.0): the row shows this profile's
        # set; a profile without any gets the empty 1-0 defaults.
        self._hotkeys = (
            list(profile.hotkeys) if profile.hotkeys else default_hotkeys()
        )
        self._refresh_keypad()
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
                on_closed=self.connection_lost.emit,
                ssh_auth=spec.ssh_auth,
            )
        else:
            self._client = TelnetClient(
                spec.host,
                spec.port,
                on_text=self.text_received.emit,
                on_status=self.network_status.emit,
                on_closed=self.connection_lost.emit,
            )
        if (
            user_settings.get_setting("session_log")
            and not self._logger.is_active
        ):
            self._start_session_log()  # one log file per session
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
            if self._last_spec.auto_reconnect:
                # The link never came up: back off and try again.
                self.connection_lost.emit()
        except Exception as exc:  # surface anything unexpected, never crash
            self.network_status.emit(tr("Could not connect: {error}", error=exc))
            if self._last_spec.auto_reconnect:
                self.connection_lost.emit()

    def _teardown_client(self) -> None:
        self._idle_timer.stop()
        self._speedwalk_timer.stop()
        self._speedwalk_queue = []
        self._rtt.reset()  # a fresh session starts with no RTT reading
        self._rtt_bar.set_value(None)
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
        self._alarms.cancel_all()
        self._logger.stop()
        self._copy_monitor.stop()
        if self._loop_thread is not None:
            self._loop_thread.stop()
        super().closeEvent(event)
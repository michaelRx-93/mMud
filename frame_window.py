"""Application frame for mMud.

``MudFrame`` is the single top-level window: a menu bar, a toolbar and a
QMdiArea in which every MUD session lives as its own child window
(the zMUD arrangement from image5.gif).  "New Session Window" adds another
child inside the same app instead of opening a separate one.

All chrome labels go through :mod:`i18n`; the Options -> Language menu
switches the GUI language live (the choice persists).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMessageBox,
    QToolBar,
)

import i18n
import meta
from appearance import FontDialog
from background import BackgroundDialog
from i18n import tr
from main_window import SessionWindow, spec_from_profile
from profile_dialog import ProfileDialog
from profiles import load_profiles, save_profiles
from quick_dialogs import KeywordDialog
from settings import get_setting, set_setting
from gauges import GaugeDialog
from macros import MacroDialog
from speedwalk import SpeedwalkDialog
from timers import TimerDialog
from triggers import OnInputDialog, TriggerDialog


class MudFrame(QMainWindow):
    """The app's main window; hosts session panes as MDI children."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("mMud")
        self.resize(1000, 700)

        self._mdi = QMdiArea()
        self._mdi.setViewMode(QMdiArea.SubWindowView)
        self.setCentralWidget(self._mdi)
        self._toolBar: Optional[QToolBar] = None
        self._pane_actions: list = []

        self._build_menus()
        self._build_toolbar()

        # Closing a subwindow emits subWindowActivated(None) (verified on
        # PySide6 6.12.1) - no subWindowClosed signal exists in this build,
        # so the close case is handled through _on_active_changed.
        self._mdi.subWindowActivated.connect(self._on_active_changed)
        i18n.on_language_change(self._refresh_language)
        # No session window here any more: app.py schedules
        # open_startup_profiles() once the frame is on screen, so launch
        # opens the profile database instead.  A cancelled launch leaves
        # the empty frame - Connect/Reconnect spin a pane up on demand.

    # -- UI -------------------------------------------------------------------

    def _build_menus(self) -> None:
        self._pane_actions = []
        file_menu = self.menuBar().addMenu(tr("&File"))
        new_action = file_menu.addAction(tr("New Session Window"))
        new_action.setShortcut("Ctrl+Shift+N")
        new_action.triggered.connect(self._new_session)
        connect_action = file_menu.addAction(tr("Connect..."))
        connect_action.setShortcut("Ctrl+O")
        connect_action.triggered.connect(self._delegate_profiles)
        reconnect_action = file_menu.addAction(tr("Reconnect"))
        reconnect_action.setShortcut("Ctrl+R")
        reconnect_action.triggered.connect(self._delegate_reconnect)
        disconnect_action = file_menu.addAction(tr("Disconnect"))
        disconnect_action.triggered.connect(self._delegate_disconnect)
        self._pane_actions.append(disconnect_action)
        file_menu.addSeparator()
        exit_action = file_menu.addAction(tr("Exit"))
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)

        options_menu = self.menuBar().addMenu(tr("&Options"))
        self._pane_actions.append(
            options_menu.addAction(
                tr("Background Color..."), self._delegate_background
            )
        )
        self._pane_actions.append(
            options_menu.addAction(
                tr("Foreground Mapping..."), self._delegate_colors
            )
        )
        self._pane_actions.append(
            options_menu.addAction(tr("Hotkeys..."), self._delegate_hotkeys)
        )
        options_menu.addAction(
            tr("Keyword Responses..."), self._delegate_keywords
        )
        options_menu.addAction(tr("Triggers..."), self._delegate_triggers)
        options_menu.addAction(tr("ON Input..."), self._delegate_on_input)
        options_menu.addAction(tr("Timers..."), self._delegate_timers)
        options_menu.addAction(tr("Gauges..."), self._delegate_gauges)
        options_menu.addAction(tr("Speedwalk..."), self._delegate_speedwalk)
        options_menu.addAction(tr("Macros..."), self._delegate_macros)
        options_menu.addAction(
            tr("Background Image..."), self._delegate_background_image
        )
        options_menu.addAction(tr("Font..."), self._delegate_font)
        options_menu.addSeparator()
        paste_action = options_menu.addAction(
            tr("Right-click Pastes Clipboard")
        )
        paste_action.setCheckable(True)
        paste_action.setChecked(bool(get_setting("right_click_paste")))
        paste_action.toggled.connect(self._on_right_click_paste)
        log_action = options_menu.addAction(tr("Log Session"))
        log_action.setCheckable(True)
        log_action.setChecked(bool(get_setting("session_log")))
        log_action.toggled.connect(self._on_log_session)
        timestamps_action = options_menu.addAction(tr("Log Timestamps"))
        timestamps_action.setCheckable(True)
        timestamps_action.setChecked(bool(get_setting("log_timestamps")))
        timestamps_action.toggled.connect(self._on_log_timestamps)
        raw_action = options_menu.addAction(tr("Log Raw (keep ANSI)"))
        raw_action.setCheckable(True)
        raw_action.setChecked(bool(get_setting("log_raw")))
        raw_action.toggled.connect(self._on_log_raw)
        profiles_action = options_menu.addAction(tr("Profiles..."))
        profiles_action.setShortcut("Ctrl+P")
        profiles_action.triggered.connect(self._delegate_profiles)

        language_menu = options_menu.addMenu(tr("Language"))
        for code, native in i18n.LANGUAGES:
            action = language_menu.addAction(native)
            action.setCheckable(True)
            action.setChecked(code == i18n.language())
            action.triggered.connect(
                lambda _checked, c=code: i18n.set_language(c)
            )

        view_menu = self.menuBar().addMenu(tr("&View"))
        clear_action = view_menu.addAction(tr("Clear Output"))
        clear_action.setShortcut("Ctrl+L")
        clear_action.triggered.connect(self._delegate_clear)
        self._pane_actions.append(clear_action)

        help_menu = self.menuBar().addMenu(tr("&Help"))
        about_action = help_menu.addAction(tr("About mMud"))
        about_action.triggered.connect(self._on_about)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        self._toolBar = toolbar
        self.addToolBar(toolbar)
        toolbar.addAction(tr("Connect"), self._delegate_profiles)
        disconnect_action = toolbar.addAction(
            tr("Disconnect"), self._delegate_disconnect
        )
        self._pane_actions.append(disconnect_action)
        toolbar.addAction(tr("Reconnect"), self._delegate_reconnect)
        toolbar.addAction(tr("New Window"), self._new_session)
        toolbar.addSeparator()
        clear_action = toolbar.addAction(tr("Clear"), self._delegate_clear)
        self._pane_actions.append(clear_action)
        self._auto_scroll_action = toolbar.addAction(tr("Auto-scroll"))
        self._auto_scroll_action.setCheckable(True)
        pane = self._active()
        self._auto_scroll_action.setChecked(pane.auto_scroll if pane else True)
        self._auto_scroll_action.toggled.connect(self._on_auto_scroll)
        self._pane_actions.append(self._auto_scroll_action)
        toolbar.addSeparator()
        background_action = toolbar.addAction(
            tr("Background..."), self._delegate_background
        )
        self._pane_actions.append(background_action)
        colors_action = toolbar.addAction(tr("Colors..."), self._delegate_colors)
        self._pane_actions.append(colors_action)
        hotkeys_action = toolbar.addAction(
            tr("Hotkeys..."), self._delegate_hotkeys
        )
        self._pane_actions.append(hotkeys_action)
        toolbar.addAction(tr("Profiles..."), self._delegate_profiles)
        self._update_pane_dependent_actions()

    def _update_pane_dependent_actions(self) -> None:
        """Gray out actions that need a session pane when none is open."""
        enabled = self._active() is not None
        for action in self._pane_actions:
            action.setEnabled(enabled)
        if not enabled and self._auto_scroll_action is not None:
            # No pane to show: an unchecked Auto-scroll reads as "off"
            # instead of looking active while disabled.
            self._auto_scroll_action.blockSignals(True)
            self._auto_scroll_action.setChecked(False)
            self._auto_scroll_action.blockSignals(False)

    def _refresh_language(self) -> None:
        """Rebuild chrome after a live language switch."""
        self.menuBar().clear()
        self._build_menus()
        if self._toolBar is not None:
            self.removeToolBar(self._toolBar)
            self._toolBar = None
        self._build_toolbar()

    # -- session management -----------------------------------------------------

    def _new_session(self) -> None:
        pane = SessionWindow()
        pane.status_changed.connect(self.statusBar().showMessage)
        sub = self._mdi.addSubWindow(pane)
        pane.session_title.connect(lambda title: sub.setWindowTitle(title))
        # v0.4.0: the disconnect dialog's "close this session window".
        pane.close_session.connect(lambda: sub.close())
        sub.setWindowTitle("session")
        # macOS/PySide6 quirks (verified on 6.12.1): an MDI subwindow
        # added AFTER the frame is shown stays hidden until it is shown
        # explicitly, and cascadeSubWindows() re-sizes every existing
        # subwindow to its sizeHint.  Show the new sub, remember the
        # sizes, and restore them on the next event-loop turn (the new
        # pane at its intended 700x460, the others exactly as they were).
        sub.show()
        remembered = [(s, s.size()) for s in self._mdi.subWindowList()]

        def restore_sizes() -> None:
            for widget, size in remembered:
                try:
                    if widget is sub:
                        widget.resize(700, 460)  # the new pane
                    else:
                        widget.resize(size)  # existing panes: as they were
                except RuntimeError:
                    pass  # the pane was closed before the restore ran

        QTimer.singleShot(0, restore_sizes)
        self._mdi.cascadeSubWindows()
        self._mdi.setActiveSubWindow(sub)
        self._update_pane_dependent_actions()

    def _active(self) -> Optional[SessionWindow]:
        sub = self._mdi.activeSubWindow()
        if sub is None:
            return None
        widget = sub.widget()
        return widget if isinstance(widget, SessionWindow) else None

    def _ensure_pane(self) -> Optional[SessionWindow]:
        """The active session pane, creating one when the MDI area is empty.

        Bug fix: with no session window open, Connect / Reconnect used to
        delegate to a nonexistent pane and silently do nothing.  They now
        spin up a pane first, so the action always has somewhere to land.
        """
        pane = self._active()
        if pane is None:
            self._new_session()
            pane = self._active()
        return pane

    def open_startup_profiles(self) -> None:
        """Launch flow: open the profile database instead of a session.

        Scheduled by ``app.py`` once the frame is on screen.  Choosing a
        profile creates a session window and connects it; cancelling
        leaves the empty frame on purpose (File -> Connect... and Ctrl+R
        still work - they create a pane via :meth:`_ensure_pane`).
        """
        dialog = ProfileDialog(load_profiles(), None)
        if dialog.exec() != QDialog.Accepted:
            return
        profiles = dialog.profiles()
        save_profiles(profiles)
        profile = dialog.selected_profile()
        if dialog.connect_requested() and profile is not None and profile.host:
            self._new_session()
            pane = self._active()
            if pane is not None:
                pane._connect(spec_from_profile(profile), profile)

    def _on_active_changed(self, _current: Optional[QMdiSubWindow]) -> None:
        pane = self._active()
        if pane is None:
            # A session window just closed: the pane-dependent actions
            # have nothing to land in - gray them out.
            self._update_pane_dependent_actions()
            return
        if self._auto_scroll_action is not None:
            self._auto_scroll_action.blockSignals(True)
            self._auto_scroll_action.setChecked(pane.auto_scroll)
            self._auto_scroll_action.blockSignals(False)
        self._update_pane_dependent_actions()
        pane._input.setFocus()  # type: ignore[attr-defined]

    def _on_auto_scroll(self, checked: bool) -> None:
        pane = self._active()
        if pane is not None:
            pane.auto_scroll = checked

    # -- delegations to the active pane ----------------------------------------

    def _delegate_reconnect(self) -> None:
        pane = self._ensure_pane()
        if pane is not None:
            pane._on_reconnect()

    def _delegate_disconnect(self) -> None:
        pane = self._active()
        if pane is not None:
            pane._on_disconnect()

    def _delegate_clear(self) -> None:
        pane = self._active()
        if pane is not None:
            pane._output.clear()  # type: ignore[attr-defined]

    def _delegate_background(self) -> None:
        pane = self._active()
        if pane is not None:
            pane._on_background_menu()  # type: ignore[attr-defined]

    def _delegate_colors(self) -> None:
        pane = self._active()
        if pane is not None:
            pane._on_color_map_menu()  # type: ignore[attr-defined]

    def _delegate_profiles(self) -> None:
        pane = self._ensure_pane()
        if pane is not None:
            pane._on_profiles_menu()  # type: ignore[attr-defined]

    def _delegate_hotkeys(self) -> None:
        # v0.4.0: hotkeys belong to a profile - this edits the active
        # pane's connected profile (the keypad's Setting button does the
        # same); with no pane there is nothing to edit.
        pane = self._active()
        if pane is not None:
            pane._on_hotkey_config()

    def _delegate_keywords(self) -> None:
        dialog = KeywordDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_triggers(self) -> None:
        dialog = TriggerDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_on_input(self) -> None:
        dialog = OnInputDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_timers(self) -> None:
        dialog = TimerDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_gauges(self) -> None:
        dialog = GaugeDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_speedwalk(self) -> None:
        dialog = SpeedwalkDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_macros(self) -> None:
        dialog = MacroDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_background_image(self) -> None:
        dialog = BackgroundDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _delegate_font(self) -> None:
        dialog = FontDialog(self)
        if dialog.exec():
            dialog.save()
            self._reload_config()

    def _on_right_click_paste(self, checked: bool) -> None:
        """Persist the zMUD-style right-click-paste option (default off)."""
        set_setting("right_click_paste", checked)

    def _on_log_session(self, checked: bool) -> None:
        """Persist the log-every-session option (default off)."""
        set_setting("session_log", checked)

    def _on_log_timestamps(self, checked: bool) -> None:
        """Persist the per-line timestamp option (default on)."""
        set_setting("log_timestamps", checked)

    def _on_log_raw(self, checked: bool) -> None:
        """Persist the keep-ANSI option (default off: log matches screen)."""
        set_setting("log_raw", checked)

    def _reload_config(self) -> None:
        for pane in (w.widget() for w in self._mdi.subWindowList()):
            if isinstance(pane, SessionWindow):
                pane.reload_config()

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            tr("About mMud"),
            f"<h3>{meta.APP_NAME} {meta.VERSION}</h3>"
            f"<p>{meta.DESCRIPTION}</p>"
            f"<p>Author: {meta.AUTHOR}<br>{meta.COPYRIGHT}</p>"
            "<p>PySide6 + paramiko</p>",
        )
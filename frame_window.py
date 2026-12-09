"""Application frame for mMud.

``MudFrame`` is the single top-level window: a menu bar, a toolbar and a
QMdiArea in which every MUD session lives as its own child window
(the zMUD arrangement from image5.gif).  "New Session Window" adds another
child inside the same app instead of opening a separate one.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMessageBox,
    QToolBar,
)

import meta
from main_window import SessionWindow
from quick_dialogs import HotkeyDialog, KeywordDialog


class MudFrame(QMainWindow):
    """The app's main window; hosts session panes as MDI children."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("mMud")
        self.resize(1000, 700)

        self._mdi = QMdiArea()
        self._mdi.setViewMode(QMdiArea.SubWindowView)
        self.setCentralWidget(self._mdi)

        self._build_menus()
        self._build_toolbar()

        self._mdi.subWindowActivated.connect(self._on_active_changed)
        self._new_session()

    # -- UI -------------------------------------------------------------------

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        new_action = file_menu.addAction("New Session Window")
        new_action.setShortcut("Ctrl+Shift+N")
        new_action.triggered.connect(self._new_session)
        connect_action = file_menu.addAction("Connect...")
        connect_action.setShortcut("Ctrl+O")
        connect_action.triggered.connect(self._delegate_connect)
        reconnect_action = file_menu.addAction("Reconnect")
        reconnect_action.setShortcut("Ctrl+R")
        reconnect_action.triggered.connect(self._delegate_reconnect)
        disconnect_action = file_menu.addAction("Disconnect")
        disconnect_action.triggered.connect(self._delegate_disconnect)
        file_menu.addSeparator()
        exit_action = file_menu.addAction("Exit")
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)

        options_menu = self.menuBar().addMenu("&Options")
        options_menu.addAction(
            "Background Color...", self._delegate_background
        )
        options_menu.addAction("Foreground Mapping...", self._delegate_colors)
        options_menu.addAction("Hotkeys...", self._delegate_hotkeys)
        options_menu.addAction(
            "Keyword Responses...", self._delegate_keywords
        )
        profiles_action = options_menu.addAction("Profiles...")
        profiles_action.setShortcut("Ctrl+P")
        profiles_action.triggered.connect(self._delegate_profiles)

        view_menu = self.menuBar().addMenu("&View")
        clear_action = view_menu.addAction("Clear Output")
        clear_action.setShortcut("Ctrl+L")
        clear_action.triggered.connect(self._delegate_clear)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = help_menu.addAction("About mMud")
        about_action.triggered.connect(self._on_about)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        self.addToolBar(toolbar)
        toolbar.addAction("Connect", self._delegate_connect)
        toolbar.addAction("Disconnect", self._delegate_disconnect)
        toolbar.addAction("Reconnect", self._delegate_reconnect)
        toolbar.addAction("New Window", self._new_session)
        toolbar.addSeparator()
        toolbar.addAction("Clear", self._delegate_clear)
        self._auto_scroll_action = toolbar.addAction("Auto-scroll")
        self._auto_scroll_action.setCheckable(True)
        self._auto_scroll_action.setChecked(True)
        self._auto_scroll_action.toggled.connect(self._on_auto_scroll)
        toolbar.addSeparator()
        toolbar.addAction("Background...", self._delegate_background)
        toolbar.addAction("Colors...", self._delegate_colors)
        toolbar.addAction("Hotkeys...", self._delegate_hotkeys)
        toolbar.addAction("Profiles...", self._delegate_profiles)

    # -- session management -----------------------------------------------------

    def _new_session(self) -> None:
        pane = SessionWindow()
        pane.status_changed.connect(self.statusBar().showMessage)
        sub = self._mdi.addSubWindow(pane)
        pane.session_title.connect(lambda title: sub.setWindowTitle(title))
        sub.setWindowTitle("session")
        sub.resize(700, 460)
        self._mdi.cascadeSubWindows()
        self._mdi.setActiveSubWindow(sub)

    def _active(self) -> Optional[SessionWindow]:
        sub = self._mdi.activeSubWindow()
        if sub is None:
            return None
        widget = sub.widget()
        return widget if isinstance(widget, SessionWindow) else None

    def _on_active_changed(self, _current: Optional[QMdiSubWindow]) -> None:
        pane = self._active()
        if pane is None:
            return
        self._auto_scroll_action.setChecked(pane.auto_scroll)
        pane._input.setFocus()  # type: ignore[attr-defined]

    def _on_auto_scroll(self, checked: bool) -> None:
        pane = self._active()
        if pane is not None:
            pane.auto_scroll = checked

    # -- delegations to the active pane ----------------------------------------

    def _delegate_connect(self) -> None:
        pane = self._active()
        if pane is not None:
            pane._on_connect_menu()  # type: ignore[attr-defined]

    def _delegate_reconnect(self) -> None:
        pane = self._active()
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
        pane = self._active()
        if pane is not None:
            pane._on_profiles_menu()  # type: ignore[attr-defined]

    def _delegate_hotkeys(self) -> None:
        dialog = HotkeyDialog(self)
        if dialog.exec():
            dialog.save()
            for pane in (w.widget() for w in self._mdi.subWindowList()):
                if isinstance(pane, SessionWindow):
                    pane.reload_quick_config()

    def _delegate_keywords(self) -> None:
        dialog = KeywordDialog(self)
        if dialog.exec():
            dialog.save()
            for pane in (w.widget() for w in self._mdi.subWindowList()):
                if isinstance(pane, SessionWindow):
                    pane.reload_quick_config()

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {meta.APP_NAME}",
            f"<h3>{meta.APP_NAME} {meta.VERSION}</h3>"
            f"<p>{meta.DESCRIPTION}</p>"
            f"<p>Author: {meta.AUTHOR}<br>{meta.COPYRIGHT}</p>"
            "<p>Built with PySide6 and paramiko.</p>",
        )
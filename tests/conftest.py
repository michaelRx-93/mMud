"""Shared pytest setup: headless Qt and repo-root imports.

The mMud modules live at the repository root (they are not a package), so
the root is put on ``sys.path`` here.  Qt runs offscreen so the session
integration tests never need a display.
"""

from __future__ import annotations

import os
import sys

# Qt must run headless in test runs (no display required).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Make the repo root importable (modules live there, not in a package).
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pytest


@pytest.fixture(scope="session")
def qapp():
    """One QApplication for the whole test session (offscreen)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app
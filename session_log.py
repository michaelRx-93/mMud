"""Per-session text logging (zMUD ``#LOG`` behaviour).

Each log is one plain-text file in ``<config dir>/logs/`` named after the
moment logging started.  By default every line written is ANSI-stripped, so
the file matches what was on screen; ``raw=True`` keeps the escape codes
instead.  ``timestamp=True`` prefixes each *complete* line with its local
time.

Partial lines (a chunk that ends mid-sentence) are buffered until the rest
arrives, so a timestamp never lands in the middle of a line.  Every file
operation is best effort: a log problem can never break a session.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime
from typing import Optional

from ansi_parser import strip_ansi
from profiles import config_dir


def logs_dir() -> str:
    """Directory holding the session log files (created on demand)."""
    path = os.path.join(config_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def default_log_path() -> str:
    """A fresh, timestamped log file name inside :func:`logs_dir`.

    The random suffix keeps two panes that start logging in the same
    second (or on different machines) from sharing one file.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    unique = uuid.uuid4().hex[:6]
    return os.path.join(logs_dir(), f"session-{stamp}-{unique}.log")


class SessionLogger:
    """Writes session text to one log file; safe to start/stop repeatedly."""

    def __init__(self, timestamp: bool = True, raw: bool = False) -> None:
        self.timestamp = timestamp
        self.raw = raw
        self._handle = None
        self._pending = ""  # bytes-safe remainder of an incomplete line

    # -- state -----------------------------------------------------------

    @property
    def is_active(self) -> bool:
        return self._handle is not None

    @property
    def path(self) -> Optional[str]:
        """The file being written, or ``None`` while inactive."""
        if self._handle is None:
            return None
        return self._handle.name

    # -- lifecycle ---------------------------------------------------------

    def start(self, path: str = "") -> Optional[str]:
        """Begin logging to *path* (default: a fresh timestamped file).

        Returns the path written to, or ``None`` when the file could not
        be opened.  Starts by replacing whatever was logged before.
        """
        self.stop()
        target = path or default_log_path()
        try:
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            self._handle = open(target, "a", encoding="utf-8")
        except OSError:
            self._handle = None
            return None
        self._pending = ""
        return target

    def stop(self) -> None:
        """Flush the partial line and close the file (idempotent)."""
        if self._handle is None:
            return
        try:
            if self._pending:
                self._handle.write(self._pending + "\n")
                self._pending = ""
            self._handle.close()
        except OSError:
            pass
        finally:
            self._handle = None

    # -- writing -----------------------------------------------------------

    def write(self, text: str) -> None:
        """Append one chunk of server text (ANSI-stripped unless raw).

        Complete lines are written immediately (optionally timestamped); a
        trailing fragment stays buffered until the next chunk or :meth:`stop`.
        """
        if self._handle is None or not text:
            return
        payload = text if self.raw else strip_ansi(text)
        try:
            lines = (self._pending + payload).split("\n")
            self._pending = ""
            for line in lines[:-1]:
                self._write_line(line)
            self._pending = lines[-1]
            self._handle.flush()
        except OSError:
            pass

    def _write_line(self, line: str) -> None:
        prefix = f"[{time.strftime('%H:%M:%S')}] " if self.timestamp else ""
        self._handle.write(prefix + line.rstrip("\r") + "\n")
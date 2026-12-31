"""Command history with non-destructive Up/Down recall.

The buffer keeps submitted commands and supports the classic recall dance
without ever destroying what the user is typing:

* The first ``Up`` press stashes the current input as a *draft*.
* ``Down`` walks forward again and, once past the newest entry, restores
  the draft verbatim (even if it is the empty string).

mMud never calls into the input widget from network callbacks, so incoming
server traffic can never wipe the draft; the only writer of the input box
is the user (or an explicit history action).
"""

from __future__ import annotations

from typing import Optional


class HistoryBuffer:
    """Bounded FIFO of submitted commands with draft-preserving recall."""

    def __init__(self, max_entries: int = 500) -> None:
        self._max_entries = max_entries
        self._entries: list[str] = []
        self._pos: Optional[int] = None  # None => not currently browsing
        self._draft: str = ""

    @property
    def entries(self) -> list[str]:
        """A copy of the stored commands, oldest first."""
        return list(self._entries)

    def recent(self, limit: int = 20) -> list[str]:
        """The newest *limit* commands, newest first (the H-button menu)."""
        return list(reversed(self._entries[-limit:]))

    def add(self, command: str) -> None:
        """Record a submitted command and reset browsing state.

        Empty/whitespace-only commands are ignored, and a command identical
        to the previous one is not duplicated (classic MUD behaviour).
        """
        if not command.strip():
            return
        if self._entries and self._entries[-1] == command:
            self._pos = None
            self._draft = ""
            return
        self._entries.append(command)
        if len(self._entries) > self._max_entries:
            del self._entries[0]
        self._pos = None
        self._draft = ""

    def up(self, current: str) -> Optional[tuple[int, str]]:
        """Step back one entry, remembering *current* as the draft.

        Returns ``(index, text)`` or ``None`` when the history is empty.
        Repeated presses stop at the oldest entry.
        """
        if not self._entries:
            return None
        if self._pos is None:
            self._draft = current
            self._pos = len(self._entries) - 1
        else:
            self._pos = max(0, self._pos - 1)
        return self._pos, self._entries[self._pos]

    def down(self) -> Optional[tuple[int, str]]:
        """Step forward one entry; past the newest entry the draft returns.

        Returns ``(index, text)`` where ``index == len(entries)`` means the
        draft slot, or ``None`` when the user was not browsing history.
        """
        if self._pos is None:
            return None
        if self._pos >= len(self._entries) - 1:
            self._pos = len(self._entries)
            return self._pos, self._draft
        self._pos += 1
        return self._pos, self._entries[self._pos]
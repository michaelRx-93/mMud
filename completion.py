"""Tab completion: history words and recent-MUD-text words (zMUD style).

Plain Tab completes the word being typed from the command *history*
(most recent first); Shift+Tab completes it from the words the server has
recently printed (a bounded word bank).  :class:`Completer` holds the
cycling state so repeated Tab presses walk through the matches instead of
always returning the first one.

Pure logic - no Qt - so it is trivially unit-testable.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from ansi_parser import strip_ansi

#: Punctuation trimmed off the ends of a word bank token ("goblin." ->
#: "goblin"), so completion matches the word, not its sentence position.
_EDGE_PUNCTUATION = ".,:;!?\"'()[]{}<>*"

#: How many recent words the bank keeps (bounded, newest last).
WORD_BANK_LIMIT = 2000

_WORD_RE = re.compile(r"\S+")


def words_from_text(text: str) -> list[str]:
    """Extract completion candidates from one chunk of server text.

    ANSI escapes are stripped first; tokens are split on whitespace and
    trimmed of surrounding punctuation.  Empty tokens are dropped.
    """
    words: list[str] = []
    for token in _WORD_RE.findall(strip_ansi(text)):
        word = token.strip(_EDGE_PUNCTUATION)
        if word:
            words.append(word)
    return words


class Completer:
    """Cycles through the candidates matching the word being typed.

    ``next(prefix, candidates)`` returns the completion for *prefix* or
    ``None`` when nothing matches.  A new prefix restarts the cycle at the
    first match; repeating the call with the same prefix advances to the
    next match (wrapping around).  Candidates are matched case
    insensitively, de-duplicated, and an exact match for the prefix is
    never offered (completing "look" onto "look" would do nothing).
    """

    def __init__(self) -> None:
        self._prefix: Optional[str] = None
        self._matches: list[str] = []
        self._index: int = -1

    def reset(self) -> None:
        """Forget the cycling state (called when a line is submitted)."""
        self._prefix = None
        self._matches = []
        self._index = -1

    def next(
        self, prefix: str, candidates: Iterable[str]
    ) -> Optional[str]:
        if prefix != self._prefix:
            self._prefix = prefix
            self._matches = self._find_matches(prefix, candidates)
            self._index = 0
        elif self._matches:
            self._index = (self._index + 1) % len(self._matches)
        if not self._matches:
            return None
        return self._matches[self._index]

    @staticmethod
    def _find_matches(
        prefix: str, candidates: Iterable[str]
    ) -> list[str]:
        lowered = prefix.lower()
        seen: set[str] = set()
        matches: list[str] = []
        for candidate in candidates:
            if not candidate:
                continue
            key = candidate.lower()
            if key == lowered or not key.startswith(lowered):
                continue
            if key in seen:
                continue  # duplicates add nothing to the cycle
            seen.add(key)
            matches.append(candidate)
        return matches
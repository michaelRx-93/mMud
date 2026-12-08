"""Detects a MUD's login prompts and drives auto-login.

Classic MUDs ask for the character name first and the password second.
The watcher inspects the fresh receive stream (before the user has sent
anything) and fires ``"username"`` / ``"password"`` once per prompt so the
window can reply with the stored credentials.  The first two prompts are
also reported so the window can capture them into the active profile --
the keywords of a successful first login are learned automatically.
"""

from __future__ import annotations

import re
from typing import Optional

#: ANSI escapes stripped before prompt analysis (colors on prompts).
_ANSI_RE = re.compile(
    r"\x1b\[[0-9;]*[a-zA-Z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
)

#: Prompt lines end with an ASCII or fullwidth colon.
_COLONS = (":", "：")


class LoginWatcher:
    """One instance per connection; replaced on reconnect."""

    def __init__(self) -> None:
        self._buffer = ""
        self._fresh = True
        self.prompts: list[str] = []

    def user_typed(self) -> None:
        """Stop auto-login once the user starts handling the prompts."""
        self._fresh = False

    def feed(self, text: str) -> Optional[str]:
        """Consume *text*; return ``"username"``/``"password"`` per prompt.

        Complete lines are checked first; because MUDs usually print the
        prompt *without* a trailing newline, the still-open tail counts as
        a prompt too.
        """
        if not self._fresh:
            return None
        text = _ANSI_RE.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
        self._buffer += text
        action: Optional[str] = None
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            fired = self._consider(line)
            if fired is not None:
                action = fired
        tail = self._buffer.strip()
        if tail and tail[-1] in _COLONS:
            fired = self._consider(tail)
            if fired is not None:
                action = fired
                # Prompt consumed; the next text is the reply echo.
                self._buffer = ""
        return action

    def _consider(self, line: str) -> Optional[str]:
        if len(self.prompts) >= 2:
            self._fresh = False
            return None
        stripped = line.strip()
        if not stripped or stripped[-1] not in _COLONS:
            return None
        self.prompts.append(stripped)
        self._fresh = len(self.prompts) < 2
        return "username" if len(self.prompts) == 1 else "password"
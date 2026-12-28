"""zMUD-style session variables: ``@name`` substitution and ``#VAR`` storage.

A :class:`VariableStore` holds the text/numeric variables of one session
pane.  zMUD variables are *session-scoped* - they live as long as the pane
and are not written to disk - so the store is plain in-memory state.

:func:`substitute_variables` expands ``@name`` references in outgoing text:
a **defined** variable is replaced by its value, while an **undefined**
``@name`` is left exactly as typed.  Keeping undefined references literal
means a stray ``@`` (an email address, a typo) can never silently erase
part of a command - the one place this deliberately differs from zMUD,
which blanks undefined variables.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

#: An ``@name`` reference: "@" then a letter/underscore followed by word
#: characters.  A bare "@" or "@123" never matches, so it stays literal.
_VAR_REF_RE = re.compile(r"@([A-Za-z_][A-Za-z0-9_]*)")


def _parse_number(text: str) -> Optional[float]:
    """Return *text* as a float when it is a plain number, else ``None``."""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _format_number(value: float) -> str:
    """Render a computed number the way zMUD would store it back."""
    if value.is_integer():
        return str(int(value))
    return f"{value:.10g}"


class VariableStore:
    """Text and numeric variables for one session (zMUD ``#VAR``)."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}
        self._numeric: set[str] = set()

    # -- basic access -------------------------------------------------------

    def set(self, name: str, value: str) -> None:
        """Store *value* under *name*, tracking whether it is numeric."""
        self._values[name] = value
        if _parse_number(value) is not None:
            self._numeric.add(name)
        else:
            self._numeric.discard(name)

    def get(self, name: str) -> str:
        """The value of *name* (``""`` when it was never defined)."""
        return self._values.get(name, "")

    def has(self, name: str) -> bool:
        """True when *name* was defined (even if its value is empty)."""
        return name in self._values

    def delete(self, name: str) -> None:
        """Remove *name* (zMUD ``#UNVAR``); a no-op when undefined."""
        self._values.pop(name, None)
        self._numeric.discard(name)

    def names(self) -> list[str]:
        """Every defined variable name (insertion order)."""
        return list(self._values)

    def is_numeric(self, name: str) -> bool:
        return name in self._numeric

    def number(self, name: str) -> Optional[float]:
        """The numeric value of *name*, or ``None`` if not numeric."""
        value = self._values.get(name)
        if value is None:
            return None
        return _parse_number(value)

    # -- arithmetic (zMUD "#ADD"/"#SUB"/"#MUL"/"#DIV") ----------------------

    def _apply(self, name: str, amount: str, op: Callable[[float, float], float]) -> bool:
        current = self.number(name)
        delta = _parse_number(amount)
        if current is None or delta is None:
            return False  # not numeric: leave the variable untouched
        self.set(name, _format_number(op(current, delta)))
        return True

    def add(self, name: str, amount: str) -> bool:
        return self._apply(name, amount, lambda a, b: a + b)

    def sub(self, name: str, amount: str) -> bool:
        return self._apply(name, amount, lambda a, b: a - b)

    def mul(self, name: str, amount: str) -> bool:
        return self._apply(name, amount, lambda a, b: a * b)

    def div(self, name: str, amount: str) -> bool:
        delta = _parse_number(amount)
        if delta == 0:
            return False  # division by zero: leave the variable untouched
        return self._apply(name, amount, lambda a, b: a / b)


def substitute_variables(text: str, store: VariableStore) -> str:
    """Expand ``@name`` references in *text* using *store*.

    Defined variables become their value; an undefined ``@name`` is returned
    unchanged so a stray ``@`` can never erase part of a command.
    """

    def replace(match: "re.Match[str]") -> str:
        name = match.group(1)
        if store.has(name):
            return store.get(name)
        return match.group(0)

    return _VAR_REF_RE.sub(replace, text)
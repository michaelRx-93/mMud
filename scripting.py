"""zMUD-style ``#command`` scripting: aliases and the local command parser.

:class:`AliasStore` holds ``#ALIAS`` definitions (name -> command body) and
expands a *leading* alias token in outgoing text.  :func:`interpret_command`
parses the ``#``-prefixed lines a player types (``#VAR``, ``#ALIAS``,
``#ADD`` ..., ``#ECHO``) and reports whether the line was a local command
(consumed, never sent to the MUD) or ordinary text for the normal send path.

This module is pure logic - no Qt - so it is trivially unit-testable.  An
unrecognised ``#`` line is deliberately **not** consumed: it is sent exactly
as before, so adding scripting can never change what an unknown line does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from variables import VariableStore


@dataclass
class InterpretResult:
    """Outcome of parsing one line as a zMUD ``#command``."""

    consumed: bool = False  # True: a local command, do not send it
    echo: str = ""  # text "#ECHO" wants printed to the output page
    command: str = ""  # which "#command" ran ("" when not consumed)
    payload: str = ""  # raw args for commands the pane acts on ("#LOG")


class AliasStore:
    """``#ALIAS`` name -> body definitions for one session."""

    #: How many nested alias expansions are allowed before giving up, so a
    #: self-referencing alias can never loop forever.
    MAX_DEPTH = 10

    def __init__(self) -> None:
        self._aliases: dict[str, str] = {}

    def add(self, name: str, body: str) -> None:
        self._aliases[name] = body

    def remove(self, name: str) -> None:
        self._aliases.pop(name, None)

    def has(self, name: str) -> bool:
        return name in self._aliases

    def get(self, name: str) -> str:
        return self._aliases.get(name, "")

    def names(self) -> list[str]:
        return list(self._aliases)

    def expand(self, text: str, _depth: int = 0) -> str:
        """Replace a leading alias token with its body (recursively).

        Only the *first* whitespace-delimited token is considered and it must
        match an alias name exactly, so ``go`` never expands the alias ``g``.
        A body that begins with another alias expands too, up to
        :attr:`MAX_DEPTH` levels, which keeps an alias calling itself from
        looping forever.
        """
        if _depth >= self.MAX_DEPTH:
            return text
        parts = text.split(None, 1)
        if not parts:
            return text
        token = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if token in self._aliases:
            body = self._aliases[token]
            joined = f"{body} {rest}".strip() if rest else body
            return self.expand(joined, _depth + 1)
        return text


#: A "#COMMAND" header: a "#" then letters, then the argument string.
_COMMAND_RE = re.compile(r"#([A-Za-z]+)\s*(.*)", re.DOTALL)


def interpret_command(
    line: str,
    variables: VariableStore,
    aliases: AliasStore,
    speedwalks: Any = None,
    alarms: Any = None,
) -> InterpretResult:
    """Parse *line* as a zMUD ``#command`` and run it against the stores.

    ``consumed`` is True when the line was a local command that must not be
    sent to the MUD.  Anything that is not a known command - including an
    unknown ``#`` line and a bare ``#`` - is left for the normal send path.
    ``speedwalks`` is an optional speedwalk store (a
    :class:`~speedwalk.SpeedwalkStore`) that ``#PATH`` records into, and
    ``alarms`` an optional alarm scheduler (a
    :class:`~timers.AlarmScheduler`) that ``#ALARM`` schedules on; both are
    typed loosely so this module stays free of Qt and store imports.
    """
    text = line.strip()
    if not text.startswith("#"):
        return InterpretResult(consumed=False)
    match = _COMMAND_RE.match(text)
    if match is None:
        return InterpretResult(consumed=False)  # a bare "#"
    command = match.group(1).upper()
    args = match.group(2).strip()

    result = _dispatch(command, args, variables, aliases, speedwalks, alarms)
    if result.consumed:
        result.command = command
    return result


def _dispatch(
    command: str,
    args: str,
    variables: VariableStore,
    aliases: AliasStore,
    speedwalks: Any,
    alarms: Any,
) -> InterpretResult:
    if command == "VAR":
        return _do_var(args, variables)
    if command == "UNVAR":
        return _do_unvar(args, variables)
    if command == "ALIAS":
        return _do_alias(args, aliases)
    if command == "UNALIAS":
        return _do_unalias(args, aliases)
    if command == "ADD":
        return _do_arith("add", args, variables)
    if command == "SUB":
        return _do_arith("sub", args, variables)
    if command == "MUL":
        return _do_arith("mul", args, variables)
    if command == "DIV":
        return _do_arith("div", args, variables)
    if command == "ECHO":
        return InterpretResult(consumed=True, echo=args)
    if command == "PATH":
        return _do_path(args, speedwalks)
    if command == "ALARM":
        return _do_alarm(args, alarms)
    if command == "LOG":
        # The pane owns the log file; it acts on the raw args ("on", "off"
        # or a path) itself.
        return InterpretResult(consumed=True, payload=args)
    # Unknown "#command": leave it for the normal send path (no behaviour
    # change for text that is not a known command).
    return InterpretResult(consumed=False)


def _do_alarm(args: str, alarms: Any) -> InterpretResult:
    """Schedule a one-shot alarm: ``#ALARM 30 {look east}``.

    The body may be brace-wrapped (zMUD style) or bare.  Bad or missing
    arguments are consumed silently (never sent to the MUD), and without a
    scheduler there is nothing to schedule - the line is still consumed so
    an ``#ALARM`` can never leak to the server.
    """
    if alarms is None:
        return InterpretResult(consumed=True)
    parts = args.split(None, 1)
    if not parts:
        return InterpretResult(consumed=True)
    try:
        seconds = int(parts[0])
    except ValueError:
        return InterpretResult(consumed=True)  # not a number: ignore
    body = parts[1] if len(parts) > 1 else ""
    if len(body) >= 2 and body.startswith("{") and body.endswith("}"):
        body = body[1:-1]
    alarms.schedule(seconds, body.strip())
    return InterpretResult(consumed=True)


def _do_path(args: str, speedwalks: Any) -> InterpretResult:
    """Record a named speedwalk path: ``#PATH temple {n e s}``.

    The body may be brace-wrapped (zMUD style) or bare; either way it is
    stored verbatim for :func:`~speedwalk.parse_speedwalk` to expand later.
    Without a store there is nothing to record, but the line is still
    consumed so it is never sent to the MUD.
    """
    if speedwalks is None:
        return InterpretResult(consumed=True)
    parts = args.split(None, 1)
    if not parts:
        return InterpretResult(consumed=True)
    name = parts[0]
    body = parts[1] if len(parts) > 1 else ""
    if len(body) >= 2 and body.startswith("{") and body.endswith("}"):
        body = body[1:-1]
    speedwalks.add(name, body.strip())
    return InterpretResult(consumed=True)


def _do_var(args: str, variables: VariableStore) -> InterpretResult:
    parts = args.split(None, 1)
    if not parts:
        return InterpretResult(consumed=True)
    name = parts[0]
    value = parts[1] if len(parts) > 1 else ""
    # zMUD wraps values in braces too: "#VAR hero {SANITY}" stores SANITY,
    # not "{SANITY}" (same rule as #ALIAS/#PATH/#ALARM bodies).
    if len(value) >= 2 and value.startswith("{") and value.endswith("}"):
        value = value[1:-1]
    variables.set(name, value)
    return InterpretResult(consumed=True)


def _do_unvar(args: str, variables: VariableStore) -> InterpretResult:
    name = args.strip()
    if name:
        variables.delete(name)
    return InterpretResult(consumed=True)


def _do_alias(args: str, aliases: AliasStore) -> InterpretResult:
    parts = args.split(None, 1)
    if not parts:
        return InterpretResult(consumed=True)
    name = parts[0]
    body = parts[1] if len(parts) > 1 else ""
    # zMUD wraps the body in braces: "#ALIAS g {look;get gold}".
    if len(body) >= 2 and body.startswith("{") and body.endswith("}"):
        body = body[1:-1]
    aliases.add(name, body)
    return InterpretResult(consumed=True)


def _do_unalias(args: str, aliases: AliasStore) -> InterpretResult:
    name = args.strip()
    if name:
        aliases.remove(name)
    return InterpretResult(consumed=True)


def _do_arith(op: str, args: str, variables: VariableStore) -> InterpretResult:
    parts = args.split(None, 1)
    if len(parts) < 2:
        return InterpretResult(consumed=True)
    name, amount = parts
    getattr(variables, op)(name, amount)
    return InterpretResult(consumed=True)
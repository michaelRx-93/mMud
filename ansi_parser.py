"""Incremental ANSI escape-sequence parser for mMud.

Raw server text is fed in chunks (possibly split mid-sequence) and comes
out as a list of :class:`Segment` objects: plain text plus the style that
was active when it arrived.  The GUI layer turns each segment into a
``QTextCharFormat``.

Design notes
------------
* The SGR colour subset commonly seen on MUDs is interpreted: reset,
  bold, underline, inverse, the classic 16 colours (30-37 / 40-47 /
  90-107), xterm-256 (``38;5;n`` / ``48;5;n``) and truecolor
  (``38;2;r;g;b`` / ``48;2;r;g;b``).  The standard 16 slots of the
  256-colour palette follow the theme mapping (including user edits);
  the colour cube and grayscale ramp are absolute values.  Other escape
  sequences (cursor movement, OSC window titles, DEC private modes, ...)
  are recognised and silently dropped so they never leak into the output
  log.
* Because mMud uses a *light* theme, :data:`FOREGROUND_COLORS` deliberately
  maps light/bright ANSI colours (bright yellow, bright white, bright
  cyan, ...) to darker, high-contrast equivalents so text stays readable
  on a light gray background.
* :func:`resolve_colors` applies a final readability pass (auto-contrast
  for dark backgrounds) without needing Qt, which keeps this module
  testable on its own.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

from profiles import config_dir

# ---------------------------------------------------------------------------
# Escape-sequence recognition
# ---------------------------------------------------------------------------

#: Complete escape sequences we recognise: CSI (SGR etc.), OSC, two-char.
_SEQUENCE_RE = re.compile(
    r"\x1b\[[\x30-\x3f]*[\x20-\x2f]*[\x40-\x7e]"   # CSI ... final byte
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"          # OSC ... BEL or ST
    r"|\x1b[@-Z\\-_]"                              # two-character escape
)

#: C0/C1 control characters removed from visible text (tab/newline kept).
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

#: One or more CRs before an LF collapse to a single newline.  MUDs emit
#: CRLF; over an SSH PTY the gateway's ONLCR adds another CR (CR CR LF),
#: which a real terminal renders as one line break.
_CR_LF_RE = re.compile(r"\r+\n")

# ---------------------------------------------------------------------------
# Light-theme palette
# ---------------------------------------------------------------------------

#: Foreground colours for SGR 30-37 and 90-97, tuned for a light gray page.
FOREGROUND_COLORS: dict[int, str] = {
    30: "#1a1a1a",  # black
    31: "#b3261e",  # red           -> dark red
    32: "#1e7b34",  # green         -> dark green
    33: "#8a6d00",  # yellow        -> olive (readable on light gray)
    34: "#1f3fa8",  # blue
    35: "#7b2d8e",  # magenta       -> purple
    36: "#0e7490",  # cyan          -> dark cyan
    37: "#4a4a4a",  # white         -> dark gray (white-on-light is unreadable)
    90: "#7a7a7a",  # bright black   -> mid gray
    91: "#c62828",  # bright red     -> darker red
    92: "#2e7d32",  # bright green   -> darker green
    93: "#9a7d0a",  # bright yellow  -> dark yellow
    94: "#1565c0",  # bright blue    -> darker blue
    95: "#6a1b9a",  # bright magenta -> darker purple
    96: "#00838f",  # bright cyan    -> darker cyan
    97: "#37474f",  # bright white   -> blue-gray
}

#: Background colours for SGR 40-47 and 100-107.
BACKGROUND_COLORS: dict[int, str] = {
    40: "#1a1a1a",
    41: "#b3261e",
    42: "#1e7b34",
    43: "#8a6d00",
    44: "#1f3fa8",
    45: "#7b2d8e",
    46: "#0e7490",
    47: "#f5f5f5",  # white background stays light
    100: "#4a4a4a",
    101: "#c62828",
    102: "#2e7d32",
    103: "#9a7d0a",
    104: "#1565c0",
    105: "#6a1b9a",
    106: "#00838f",
    107: "#37474f",
}

#: Default text colour when the server did not pick one.
DEFAULT_FG = "#1a1a1a"

#: The light-gray background used by the output log / status bar.
DEFAULT_WIDGET_BG = "#e6e6e6"

_LIGHT_TEXT = "#e8e8e8"

#: Dark-theme palettes, used when the page background is dark (e.g. black).
#: On a dark page the classic bright ANSI colours are already readable, so
#: these stay close to conventional terminal colours.
DARK_FOREGROUND_COLORS: dict[int, str] = {
    30: "#8b949e",
    31: "#f85149",
    32: "#3fb950",
    33: "#d29922",
    34: "#58a6ff",
    35: "#bc8cff",
    36: "#39c5cf",
    37: "#c9d1d9",
    90: "#9ca3af",
    91: "#ff7b72",
    92: "#7ee787",
    93: "#f2cc60",
    94: "#79c0ff",
    95: "#d2a8ff",
    96: "#56d4dd",
    97: "#f0f6fc",
}

DARK_BACKGROUND_COLORS: dict[int, str] = {
    40: "#0d1117",
    41: "#da3633",
    42: "#238636",
    43: "#9e6a03",
    44: "#1f6feb",
    45: "#8957e5",
    46: "#147d86",
    47: "#f0f6fc",
    100: "#6e7681",
    101: "#f85149",
    102: "#56d364",
    103: "#e3b341",
    104: "#79c0ff",
    105: "#d2a8ff",
    106: "#56d4dd",
    107: "#f0f6fc",
}

#: SGR codes that terminate a 38/48 extended-colour parameter run.
_SIMPLE_SGR = (
    frozenset({0, 1, 4, 7, 22, 24, 27, 39, 49})
    | frozenset(FOREGROUND_COLORS)
    | frozenset(BACKGROUND_COLORS)
)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class AnsiStyle:
    """The SGR state that was active for a piece of text."""

    fg: Optional[str] = None  # hex "#rrggbb", None = theme default
    bg: Optional[str] = None  # hex "#rrggbb", None = transparent
    bold: bool = False
    underline: bool = False
    inverse: bool = False


@dataclass(frozen=True)
class Segment:
    """A run of text plus the style that was active when it arrived."""

    text: str
    style: AnsiStyle


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


#: A corrupted ESC: the replacement character U+FFFD sitting immediately
#: before a CSI bracket.  Some MUDs (saint.spike.tw among them) emit colour
#: codes whose ESC (0x1b) byte is mangled in transit; a lossy decode surfaces
#: the bad byte as U+FFFD right before the bracket (``<U+FFFD>[31m``).  The
#: lookahead keeps the "[", so only the U+FFFD is rewritten.
_CORRUPTED_ESC_RE = re.compile("\ufffd(?=\\[)")


def repair_corrupted_escapes(text: str) -> str:
    """Restore ESC bytes that a lossy decode turned into U+FFFD.

    When a U+FFFD sits immediately before a ``[`` it is treated as the ESC it
    was meant to be, so a colour sequence is recognised and rendered instead
    of leaking the replacement character into the output.  A U+FFFD anywhere
    else (not before a bracket) is left untouched.
    """
    return _CORRUPTED_ESC_RE.sub("\x1b", text)


def strip_ansi(text: str) -> str:
    """Remove escape sequences and normalise line endings.

    The result is the *visible* text - what the trigger matcher should
    see rather than the raw escape-laden stream.  CR handling matches
    :meth:`AnsiParser._text_segments` (CRLF collapses, stray CR is a
    carriage return and is dropped).
    """
    text = repair_corrupted_escapes(text)
    text = _SEQUENCE_RE.sub("", text)
    text = _CR_LF_RE.sub("\n", text)
    return text.replace("\r", "")


def luminance(hex_color: str) -> float:
    """Approximate perceived brightness of ``#rrggbb`` (0-255 scale)."""
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def resolve_colors(
    fg: Optional[str],
    bg: Optional[str],
    inverse: bool = False,
) -> tuple[str, Optional[str]]:
    """Resolve an :class:`AnsiStyle` into concrete colors to render with.

    Applies the light-theme rules: inverse is swapped, a missing foreground
    becomes dark text (or light text on a dark background), and any
    foreground/background pair that is too similar gets auto-corrected so
    text never disappears.
    """
    if inverse:
        fg, bg = bg, fg
        if fg is None and bg is None:
            fg, bg = _LIGHT_TEXT, "#3c3c3c"
    if fg is None:
        if bg is not None and luminance(bg) < 128:
            fg = _LIGHT_TEXT
        else:
            fg = DEFAULT_FG
    if bg is not None and abs(luminance(fg) - luminance(bg)) < 60:
        # Not enough contrast: flip the foreground to the opposite pole.
        fg = _LIGHT_TEXT if luminance(bg) < 128 else DEFAULT_FG
    return fg, bg


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def _safe_int(token: str) -> int:
    return int(token) if token.isdigit() else 0


def _clamp8(value: int) -> int:
    """Clamp an SGR colour component to 0-255."""
    return max(0, min(255, value))


def _cube_level(level: int) -> int:
    """The 6x6x6 colour-cube component value (0-5 -> 0/95/.../255)."""
    return 0 if level == 0 else 55 + 40 * level


def _xterm256(index: int, table: dict[int, str], base_code: int) -> str:
    """Resolve an xterm-256 palette index to ``#rrggbb``.

    Indices 0-15 follow *table* - the theme's 16-colour palette, keyed by
    the classic SGR codes ``base_code``+0-7 and ``base_code``+60+8-15
    (30/40 for the normal, 90/100 for the bright slots).  Indices
    16-231 are the 6x6x6 colour cube and 232-255 the grayscale ramp;
    both are absolute values independent of the page theme.
    """
    index = _clamp8(index)
    if index < 16:
        if index < 8:
            code = base_code + index
        else:
            code = base_code + 60 + (index - 8)
        # The tables always hold all 16 slots; the fallback is only a
        # belt-and-braces guard so a malformed mapping cannot crash.
        return table.get(code, "#808080")
    if index < 232:
        cube = index - 16
        r = _cube_level(cube // 36)
        g = _cube_level((cube % 36) // 6)
        b = _cube_level(cube % 6)
        return f"#{r:02x}{g:02x}{b:02x}"
    grey = 8 + (index - 232) * 10
    return f"#{grey:02x}{grey:02x}{grey:02x}"


def _skip_extended_color(codes: list[int], index: int) -> int:
    """Return the index of the last code of an unparseable 38/48 run.

    Fallback for malformed extended-colour runs (unknown kind or missing
    parameters): the sub-parameters must still be swallowed so they are
    not mistaken for SGR codes (e.g. ``38;7;1;33m`` must still apply the
    trailing ``33``).
    """
    cursor = index + 1
    while cursor < len(codes) and codes[cursor] not in _SIMPLE_SGR:
        cursor += 1
    return cursor - 1


def _is_partial_sequence(text: str) -> bool:
    """True when *text* could still grow into a complete escape sequence."""
    if not text.startswith("\x1b"):
        return False
    body = text[1:]
    if not body:
        return True  # lone ESC held back for the next chunk
    if body[0] == "[":
        return bool(re.fullmatch(r"\[[\x30-\x3f]*[\x20-\x2f]*", body))
    if body[0] == "]":
        return "\x07" not in body and "\x1b\\" not in body
    return False  # two-character escapes are always complete


class AnsiParser:
    """Incremental parser turning raw MUD text into styled segments.

    One instance per connection; :meth:`reset` reuses it on reconnect.
    Not thread-safe, but only ever touched from the GUI thread.
    """

    def __init__(self, dark: bool = False) -> None:
        self._buffer = ""
        self._style = AnsiStyle()
        self._dark = dark

    def set_dark_mode(self, dark: bool) -> None:
        """Switch the SGR palette to match a dark or light page background.

        The palettes are module-level dicts (editable at runtime by the
        foreground-mapping dialog), so only the theme flag is stored here.
        """
        self._dark = dark

    def reset(self) -> None:
        """Forget any half-received sequence and the active style."""
        self._buffer = ""
        self._style = AnsiStyle()

    def feed(self, data: str) -> list[Segment]:
        """Consume one chunk of server text and return styled segments."""
        if not data and not self._buffer:
            return []
        text = repair_corrupted_escapes(self._buffer + data)
        self._buffer = ""
        segments: list[Segment] = []
        pos = 0
        for match in _SEQUENCE_RE.finditer(text):
            if match.start() > pos:
                segments.extend(self._text_segments(text[pos : match.start()]))
            self._apply_sequence(match.group(0))
            pos = match.end()

        tail = text[pos:]
        hold_from = _find_partial_start(tail)
        if hold_from != -1:
            segments.extend(self._text_segments(tail[:hold_from]))
            self._buffer = tail[hold_from:]
        else:
            segments.extend(self._text_segments(tail))
        return segments

    # -- internals ---------------------------------------------------------

    def _text_segments(self, text: str) -> list[Segment]:
        # Terminal line semantics: any CR run before an LF (CRLF, or the
        # CR CR LF an ONLCR gateway produces) is one line break; a stray
        # CR is a carriage return (cursor to column 0, next text overwrites
        # in place), so it is dropped rather than counted as a newline.
        text = _CR_LF_RE.sub("\n", text)
        text = text.replace("\r", "")
        text = _CONTROL_RE.sub("", text)
        if not text:
            return []
        # copy.copy so later style changes never mutate emitted segments
        return [Segment(text, copy.copy(self._style))]

    def _apply_sequence(self, sequence: str) -> None:
        if sequence.startswith("\x1b[") and sequence.endswith("m"):
            self._apply_sgr(sequence[2:-1])
        # Any other recognised sequence is deliberately ignored.

    def _apply_sgr(self, params: str) -> None:
        fg_map = DARK_FOREGROUND_COLORS if self._dark else FOREGROUND_COLORS
        bg_map = DARK_BACKGROUND_COLORS if self._dark else BACKGROUND_COLORS
        codes = [0] if not params else [_safe_int(p) for p in params.split(";")]
        index = 0
        while index < len(codes):
            code = codes[index]
            if code == 0:
                self._style = AnsiStyle()
            elif code == 1:
                self._style.bold = True
            elif code == 4:
                self._style.underline = True
            elif code == 7:
                self._style.inverse = True
            elif code == 22:
                self._style.bold = False
            elif code == 24:
                self._style.underline = False
            elif code == 27:
                self._style.inverse = False
            elif code in fg_map:
                self._style.fg = fg_map[code]
            elif code == 39:
                self._style.fg = None
            elif code in bg_map:
                self._style.bg = bg_map[code]
            elif code == 49:
                self._style.bg = None
            elif code in (38, 48):
                index = self._apply_extended_color(
                    codes,
                    index,
                    fg_map if code == 38 else bg_map,
                    30 if code == 38 else 40,
                )
            index += 1

    def _apply_extended_color(
        self,
        codes: list[int],
        index: int,
        table: dict[int, str],
        base_code: int,
    ) -> int:
        """Apply one 38/48 extended-colour run; return its last index.

        ``38;5;n`` / ``48;5;n`` select an xterm-256 palette colour and
        ``38;2;r;g;b`` / ``48;2;r;g;b`` a truecolor.  The standard 16
        palette slots follow *table* (the theme's mapping, including
        user edits).  Malformed runs fall back to :func:`_skip_extended_color`
        so their parameters are never mistaken for SGR codes -
        ``38;5;196;33m`` still applies the trailing ``33``.
        """
        kind = codes[index + 1] if index + 1 < len(codes) else None
        if kind == 5:
            number = codes[index + 2] if index + 2 < len(codes) else None
            if number is None:
                return index + 1  # truncated "38;5": nothing to apply
            color = _xterm256(number, table, base_code)
            if base_code == 30:
                self._style.fg = color
            else:
                self._style.bg = color
            return index + 2
        if kind == 2:
            if index + 5 > len(codes):
                return len(codes) - 1  # truncated truecolor: swallow rest
            r = _clamp8(codes[index + 2])
            g = _clamp8(codes[index + 3])
            b = _clamp8(codes[index + 4])
            color = f"#{r:02x}{g:02x}{b:02x}"
            if base_code == 30:
                self._style.fg = color
            else:
                self._style.bg = color
            return index + 4  # the run spans 38;2;r;g;b (5 codes)
        # Unknown or malformed kind: swallow until the next simple code.
        return _skip_extended_color(codes, index)


def _find_partial_start(tail: str) -> int:
    """Index in *tail* where an unfinished escape sequence begins, else -1.

    All *complete* sequences have already been consumed by the caller, so
    every ESC left in the tail either starts an unfinished sequence (hold
    it back for the next chunk) or is stray garbage (dropped later by the
    control-character filter).
    """
    search = 0
    while True:
        esc = tail.find("\x1b", search)
        if esc == -1:
            return -1
        if _is_partial_sequence(tail[esc:]):
            return esc
        search = esc + 1


# ---------------------------------------------------------------------------
# Foreground color mapping persistence (Foreground Mapping dialog)
# ---------------------------------------------------------------------------

_LIGHT_FG_DEFAULTS: dict[int, str] = dict(FOREGROUND_COLORS)
_DARK_FG_DEFAULTS: dict[int, str] = dict(DARK_FOREGROUND_COLORS)


def reset_color_map(dark: bool) -> None:
    """Restore the built-in foreground mapping for one theme."""
    target = DARK_FOREGROUND_COLORS if dark else FOREGROUND_COLORS
    defaults = _DARK_FG_DEFAULTS if dark else _LIGHT_FG_DEFAULTS
    target.clear()
    target.update(defaults)


def _colors_path() -> str:
    return os.path.join(config_dir(), "colors.json")


def save_color_map() -> None:
    """Persist the current foreground mappings (best effort)."""
    try:
        with open(_colors_path(), "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "light": {str(k): v for k, v in FOREGROUND_COLORS.items()},
                    "dark": {str(k): v for k, v in DARK_FOREGROUND_COLORS.items()},
                },
                handle,
                indent=2,
            )
    except OSError:
        pass


def load_color_map() -> None:
    """Apply any saved foreground mappings at startup (missing file = no-op)."""
    try:
        with open(_colors_path(), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return
    for key, target in (("light", FOREGROUND_COLORS), ("dark", DARK_FOREGROUND_COLORS)):
        section = raw.get(key)
        if isinstance(section, dict):
            for code, value in section.items():
                try:
                    target[int(code)] = str(value)
                except (KeyError, TypeError, ValueError):
                    continue
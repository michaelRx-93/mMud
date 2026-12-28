"""Minimal asyncio Telnet client for mMud.

Implements just enough of RFC 854 to behave as a polite MUD client:
IAC sequences are stripped from the input stream, subnegotiations are
skipped, and option requests get a simple refusal (WILL -> DONT,
DO -> WONT).  No option is ever accepted, which keeps the client tiny
and avoids MXP/GMCP/NAWS side-quests.

Incoming bytes are decoded as UTF-8; if a server turns out to speak a
legacy encoding the decoder falls back (Big5 / GB18030 / CP1252 /
Latin-1) so Chinese MUD output still renders instead of crashing.
"""

from __future__ import annotations

import asyncio
import codecs
import os
from typing import Callable, Optional

import i18n
from i18n import tr

# Telnet protocol constants (RFC 854), verified against CPython's old
# telnetlib so the values are authoritative.
IAC = 255
DONT = 254
DO = 253
WONT = 252
WILL = 251
SB = 250
GA = 249
EL = 248
EC = 247
AYT = 246
AO = 245
IP = 244
BRK = 243
DM = 242
NOP = 241
SE = 240

#: Two-byte commands that carry no option and are simply skipped.
_SIMPLE_COMMANDS = frozenset({NOP, DM, BRK, IP, AO, AYT, EC, EL, GA, SE})

#: Optional raw-bytes capture for debugging line endings: set the
#: MUD_RAW_DUMP environment variable to a file path and every payload
#: (post-strip, pre-decode) is appended there.
_RAW_DUMP = os.environ.get("MUD_RAW_DUMP")


def dump_raw(payload: bytes) -> None:
    """Append *payload* to $MUD_RAW_DUMP when set (debug aid, never raises)."""
    if not _RAW_DUMP:
        return
    try:
        with open(_RAW_DUMP, "ab") as handle:
            handle.write(payload)
    except OSError:
        pass


class TelnetStripper:
    """Strips Telnet IAC sequences out of a byte stream.

    :meth:`feed` returns the printable payload and accumulates any polite
    replies that :meth:`take_response` hands back for the client to write.
    Incomplete IAC sequences that straddle chunk boundaries are held in an
    internal buffer until the rest arrives.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._response = bytearray()

    def take_response(self) -> bytes:
        """Return (and clear) the negotiated replies queued so far."""
        data = bytes(self._response)
        self._response.clear()
        return data

    def feed(self, data: bytes) -> bytes:
        """Process *data*, returning the payload with IAC sequences removed."""
        self._buffer.extend(data)
        buf = self._buffer
        out = bytearray()
        index = 0
        count = len(buf)
        while index < count:
            byte = buf[index]
            if byte != IAC:
                out.append(byte)
                index += 1
                continue
            if index + 1 >= count:
                break  # need the next byte to interpret the command
            command = buf[index + 1]
            if command == IAC:  # escaped 0xFF data byte
                out.append(IAC)
                index += 2
                continue
            if command in (WILL, WONT, DO, DONT):
                if index + 2 >= count:
                    break  # option byte still arriving
                option = buf[index + 2]
                if command == WILL:
                    self._response += bytes((IAC, DONT, option))
                elif command == DO:
                    self._response += bytes((IAC, WONT, option))
                # WONT/DONT are ignored, matching telnetlib's default.
                index += 3
                continue
            if command == SB:
                end = buf.find(bytes((IAC, SE)), index + 2)
                if end == -1:
                    break  # subnegotiation still arriving
                index = end + 2
                continue
            if command in _SIMPLE_COMMANDS:
                index += 2
                continue
            index += 2  # unknown two-byte command: skip it
        del buf[:index]
        return bytes(out)


class StreamingDecoder:
    """Incremental byte-to-text decoder with legacy-encoding fallback.

    Tries UTF-8 first; on the first invalid sequence it permanently sticks
    to the next candidate that works (Big5 for traditional Chinese,
    GB18030 for simplified, CP1252, then Latin-1 as the never-fails last
    resort).  Partial multi-byte characters straddling chunk boundaries are
    handled by the incremental decoders themselves.
    """

    CANDIDATES = ("utf-8", "big5", "gb18030", "cp1252", "latin-1")

    def __init__(self) -> None:
        self._index = 0
        self._decoder = codecs.getincrementaldecoder(self.CANDIDATES[0])()

    @property
    def encoding(self) -> str:
        """Name of the encoding currently in use."""
        return self.CANDIDATES[self._index]

    @property
    def fell_back(self) -> bool:
        """True once a non-UTF-8 encoding had to be used."""
        return self._index > 0

    def decode(self, data: bytes) -> str:
        """Decode *data*, falling back through the candidate list on error."""
        while True:
            try:
                return self._decoder.decode(data)
            except UnicodeDecodeError:
                if self._index + 1 >= len(self.CANDIDATES):
                    return data.decode("latin-1", "replace")  # safety net
                self._index += 1
                self._decoder = codecs.getincrementaldecoder(
                    self.CANDIDATES[self._index]
                )()


class TelnetClient:
    """Asyncio Telnet client wired to plain callbacks.

    The GUI owns the event loop this runs on (via ``_EventLoopThread`` in
    ``main_window``) and marshals calls with
    ``asyncio.run_coroutine_threadsafe``.  ``on_text`` / ``on_status`` are
    invoked from the network thread; mMud passes Qt signals, which marshal
    safely back to the GUI thread.
    """

    CONNECT_TIMEOUT = 10.0

    def __init__(
        self,
        host: str,
        port: int,
        on_text: Callable[[str], None],
        on_status: Callable[[str], None],
        on_closed: Optional[Callable[[], None]] = None,
    ) -> None:
        self._host = host
        self._port = port
        self._on_text = on_text
        self._on_status = on_status
        self._on_closed = on_closed
        self._manual_close = False
        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._read_task: Optional[asyncio.Task[None]] = None
        self._stripper = TelnetStripper()
        self._decoder = StreamingDecoder()
        self._fallback_reported = False

    @property
    def is_connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    @property
    def encoding(self) -> str:
        """The encoding the receive decoder settled on."""
        return self._decoder.encoding

    async def connect(self) -> None:
        """Open the connection and start the read loop.

        Raises :class:`ConnectionError` (with a human-readable message) on
        any failure so the GUI can surface it in the status bar.
        """
        self._stripper = TelnetStripper()
        self._decoder = StreamingDecoder()
        self._fallback_reported = False
        self._manual_close = False
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port),
                timeout=self.CONNECT_TIMEOUT,
            )
        except (OSError, asyncio.TimeoutError) as exc:
            raise ConnectionError(f"{type(exc).__name__}: {exc}") from exc
        self._read_task = asyncio.create_task(self._read_loop())
        self._on_status(
            tr("Connected to {host}:{port}.", host=self._host, port=self._port)
        )

    async def send_command(self, command: str) -> None:
        """Send one command line (CRLF-terminated, UTF-8 encoded)."""
        if not self.is_connected or self._writer is None:
            raise ConnectionError("not connected")
        self._writer.write((command + "\r\n").encode("utf-8"))
        await self._writer.drain()

    async def aclose(self) -> None:
        """Cancel the read loop and close the socket (idempotent).

        Marks the close as manual so an unexpected-disconnect notification
        (used by auto-reconnect) is never raised for a deliberate close.
        """
        self._manual_close = True
        if self._read_task is not None:
            self._read_task.cancel()
            self._read_task = None
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except (OSError, RuntimeError):
                pass
            self._writer = None
            self._reader = None

    def _notify_closed(self) -> None:
        """Report an *unexpected* disconnect (never a manual ``aclose``).

        Used by auto-reconnect: the pane learns the session died on its own
        and can schedule a retry.  Qt signals are passed as the callback, so
        this is safe to call from the network thread.
        """
        if not self._manual_close and self._on_closed is not None:
            self._on_closed()

    async def _read_loop(self) -> None:
        assert self._reader is not None and self._writer is not None
        try:
            while True:
                chunk = await self._reader.read(4096)
                if not chunk:
                    self._on_status(tr("Connection closed by the server."))
                    self._notify_closed()
                    break
                payload = self._stripper.feed(chunk)
                dump_raw(payload)
                response = self._stripper.take_response()
                if response:
                    self._writer.write(response)
                    await self._writer.drain()
                if not payload:
                    continue
                text = self._decoder.decode(payload)
                if self._decoder.fell_back and not self._fallback_reported:
                    self._fallback_reported = True
                    self._on_status(
                        tr(
                            "Server is not sending UTF-8; fell back to {encoding}.",
                            encoding=self._decoder.encoding,
                        )
                    )
                if text:
                    self._on_text(text)
        except asyncio.CancelledError:
            raise
        except (ConnectionResetError, OSError) as exc:
            self._on_status(tr("Connection error: {error}", error=exc))
            self._notify_closed()
        finally:
            if self._writer is not None:
                self._writer.close()
"""SSH transport for mMud.

Wraps :mod:`paramiko` so a MUD can be reached through an SSH gateway
(``ssh mud.example.org -p 2222``) with the same callback surface as
:class:`telnet_client.TelnetClient`.  paramiko is blocking, so every
blocking call is offloaded to the running event loop's executor; the reader
runs as a task that awaits those offloaded ``recv`` calls.

Policy choices (deliberately small):
* Host keys are auto-accepted (``AutoAddPolicy``), the same behaviour as
  ``ssh -o StrictHostKeyChecking=accept-new``.
* Auth: a public-key file when given, otherwise a password.  Encrypted
  keys are not supported.
* The session channel is an ``invoke_shell()`` PTY session so the MUD
  behaves as if attached to a terminal (colors etc.); commands are
  terminated with ``\\r``, exactly like a real ssh client's Enter key.
"""

from __future__ import annotations

import asyncio
import socket
from typing import Callable, Optional

import paramiko

import i18n
from i18n import tr
from telnet_client import StreamingDecoder, TelnetStripper, dump_raw


def load_private_key(path: str) -> paramiko.PKey:
    """Load an unencrypted private key, trying the common key types.

    Raises :class:`ValueError` with a human-readable message when the file
    is missing, of an unknown type, or encrypted.
    """
    loaders = (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey)
    last_error: Optional[Exception] = None
    for key_class in loaders:
        try:
            return key_class.from_private_key_file(path)
        except Exception as exc:  # wrong type, missing, or encrypted
            last_error = exc
    raise ValueError(f"could not load key file {path!r}: {last_error}")


class SSHClient:
    """Asyncio-friendly SSH client mirroring :class:`TelnetClient`'s API.

    ``on_text`` / ``on_status`` are invoked from the network thread; mMud
    passes Qt signals, which marshal safely back to the GUI thread.
    """

    CONNECT_TIMEOUT = 10.0

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        key_file: str,
        on_text: Callable[[str], None],
        on_status: Callable[[str], None],
        on_closed: Optional[Callable[[], None]] = None,
        ssh_auth: bool = False,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._key_file = key_file
        self._ssh_auth = ssh_auth
        self._on_text = on_text
        self._on_status = on_status
        self._on_closed = on_closed
        self._session: Optional[paramiko.SSHClient | paramiko.Transport] = None
        self._channel: Optional[paramiko.Channel] = None
        self._read_task: Optional[asyncio.Task[None]] = None
        self._closing = False
        self._stripper = TelnetStripper()
        self._decoder = StreamingDecoder()
        self._fallback_reported = False

    @property
    def is_connected(self) -> bool:
        return self._channel is not None and not self._closing

    @property
    def encoding(self) -> str:
        """The encoding the receive decoder settled on."""
        return self._decoder.encoding

    async def connect(self) -> None:
        """Open the SSH session; raises :class:`ConnectionError` on failure."""
        self._closing = False
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self._open_blocking)
        except Exception as exc:
            raise ConnectionError(f"{type(exc).__name__}: {exc}") from exc
        self._read_task = asyncio.create_task(self._read_loop())
        self._on_status(
            tr(
                "Connected to {host}:{port} via SSH.",
                host=self._host,
                port=self._port,
            )
        )

    async def send_command(self, command: str) -> None:
        """Send one command line, terminated with ``\\r`` like a real ssh."""
        if not self.is_connected or self._channel is None:
            raise ConnectionError("not connected")
        loop = asyncio.get_running_loop()
        payload = (command + "\r").encode("utf-8")
        await loop.run_in_executor(None, self._channel.sendall, payload)

    async def aclose(self) -> None:
        """Cancel the read loop and close the channel/transport (idempotent)."""
        self._closing = True
        if self._read_task is not None:
            self._read_task.cancel()
            self._read_task = None
        if self._channel is not None:
            try:
                self._channel.close()
            except Exception:
                pass
            self._channel = None
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass
            self._session = None

    # -- internals ----------------------------------------------------------

    def _open_blocking(self) -> None:
        """All blocking paramiko work, run on an executor thread."""
        self._stripper = TelnetStripper()
        self._decoder = StreamingDecoder()
        self._fallback_reported = False

        if self._ssh_auth and (self._key_file or self._password):
            client, channel = self._open_with_credentials(
                pkey=load_private_key(self._key_file) if self._key_file else None,
                password=self._password or None,
            )
            self._session = client
        else:
            # Telnet over an SSH tunnel: the MUD validates the character
            # name inside the tunnel, so no SSH credentials are needed.
            sock = socket.create_connection(
                (self._host, self._port), self.CONNECT_TIMEOUT
            )
            transport = paramiko.Transport(sock)
            try:
                transport.start_client(timeout=self.CONNECT_TIMEOUT)
                transport.auth_none(self._username)
                channel = transport.open_session(timeout=self.CONNECT_TIMEOUT)
            except Exception:
                transport.close()
                raise
            channel.settimeout(0.5)
            channel.get_pty()  # let the MUD think it is on a terminal
            self._session = transport
        self._channel = channel

    def _open_with_credentials(
        self,
        password: Optional[str] = None,
        pkey: Optional[paramiko.PKey] = None,
    ) -> tuple[paramiko.SSHClient, paramiko.Channel]:
        """Open a session with explicit credentials via SSHClient."""
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                self._host,
                port=self._port,
                username=self._username,
                password=password,
                pkey=pkey,
                timeout=self.CONNECT_TIMEOUT,
                banner_timeout=self.CONNECT_TIMEOUT,
                auth_timeout=self.CONNECT_TIMEOUT,
                allow_agent=False,
                look_for_keys=False,
            )
            channel = client.invoke_shell()  # session channel with a PTY
            channel.settimeout(0.5)
        except Exception:
            client.close()
            raise
        return client, channel

    def _safe_recv(self, size: int) -> Optional[bytes]:
        """Blocking ``recv`` for the executor.

        Returns ``b""`` on end-of-stream (or any error), and ``None`` on a
        timeout tick so the reader keeps looping.  The channel timeout keeps
        these executor threads from blocking forever, which would otherwise
        hang interpreter shutdown.
        """
        if self._channel is None:
            return None
        try:
            return self._channel.recv(size)
        except socket.timeout:
            return None
        except Exception:
            return b""

    def _notify_closed(self) -> None:
        """Report an *unexpected* disconnect (never a manual ``aclose``).

        Used by auto-reconnect; ``_closing`` marks deliberate closes.  Qt
        signals are passed as the callback, so calling from the network
        thread is safe.
        """
        if not self._closing and self._on_closed is not None:
            self._on_closed()

    async def _read_loop(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            while not self._closing:
                data = await loop.run_in_executor(None, self._safe_recv, 4096)
                if data is None:
                    continue  # timeout tick: poll again
                if data == b"":
                    if not self._closing:
                        self._on_status(tr("Connection closed by the server."))
                        self._notify_closed()
                    break
                payload = self._stripper.feed(data)
                dump_raw(payload)
                response = self._stripper.take_response()
                if response and self._channel is not None:
                    await loop.run_in_executor(
                        None, self._channel.sendall, response
                    )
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
        except Exception as exc:
            if not self._closing:
                self._on_status(tr("Connection error: {error}", error=exc))
                self._notify_closed()
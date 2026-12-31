"""Check/Test: DNS -> ping -> handshake -> RTT, off the GUI thread.

The Check/Test button beside the Host field runs the four diagnostics
in order and shows each result.  Ping is best effort: many MUD hosts
filter ICMP (saint.muds.uk does), so a failed ping is reported and the
check continues - it is never fatal to the test.  The handshake step
opens a real TCP connection (plus the SSH banner when the transport is
SSH) and times it; that timing doubles as the RTT reading.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QListWidget,
    QVBoxLayout,
)

from i18n import tr

#: Seconds each network step may take before it is called a failure.
TIMEOUT = 5.0


@dataclass
class CheckResult:
    """One diagnostic step's outcome (``step`` is an i18n key)."""

    step: str
    ok: bool
    detail: str


def check_dns(host: str) -> CheckResult:
    """Resolve *host*; the detail lists the addresses found."""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        return CheckResult("DNS", False, f"{type(exc).__name__}: {exc}")
    addresses = sorted({info[4][0] for info in infos})
    return CheckResult("DNS", bool(addresses), ", ".join(addresses))


def check_ping(host: str) -> CheckResult:
    """One ICMP echo; filtered hosts simply report as unreachable."""
    if sys.platform == "win32":
        command = ["ping", "-n", "1", "-w", "2000", host]
    else:
        command = ["ping", "-c", "1", "-W", "2", host]
    try:
        finished = subprocess.run(
            command, capture_output=True, timeout=TIMEOUT + 2.0
        )
    except (OSError, subprocess.TimeoutExpired):
        return CheckResult("Ping", False, tr("blocked or unreachable"))
    if finished.returncode == 0:
        return CheckResult("Ping", True, tr("reachable"))
    return CheckResult("Ping", False, tr("blocked or unreachable"))


def check_handshake(
    host: str, port: int, transport: str
) -> tuple[CheckResult, Optional[float]]:
    """Open a real connection; SSH also reads the server banner.

    Returns the result plus the connect time in ms (``None`` on failure)
    - the RTT step reuses it, so the probe never opens two sockets.
    """
    started = time.perf_counter()
    try:
        sock = socket.create_connection((host, port), timeout=TIMEOUT)
    except OSError as exc:
        return (
            CheckResult("Handshake", False, f"{type(exc).__name__}: {exc}"),
            None,
        )
    elapsed = (time.perf_counter() - started) * 1000.0
    try:
        if transport == "ssh":
            sock.settimeout(TIMEOUT)
            banner = sock.recv(100).decode("ascii", "replace")
            if not banner.startswith("SSH-"):
                sock.close()
                return (
                    CheckResult(
                        "Handshake", False, tr("no SSH banner on the port")
                    ),
                    elapsed,
                )
        sock.close()
    except OSError:
        pass  # the connect itself succeeded; the banner is a bonus
    return CheckResult("Handshake", True, f"{elapsed:.0f} ms"), elapsed


def check_rtt(elapsed_ms: Optional[float]) -> CheckResult:
    """The round-trip reading derived from the handshake connect time."""
    if elapsed_ms is None:
        return CheckResult("RTT", False, "--")
    return CheckResult("RTT", True, f"{elapsed_ms:.0f} ms")


def run_checks(
    host: str, port: int, transport: str
) -> list[CheckResult]:
    """Run all four steps in order (blocking; call off the GUI thread).

    A failed ping never stops the check - the remaining steps still run.
    """
    results = [check_dns(host)]
    results.append(check_ping(host))
    _handshake, elapsed = check_handshake(host, port, transport)
    results.append(_handshake)
    results.append(check_rtt(elapsed))
    return results


class _CheckWorker(QThread):
    """Runs :func:`run_checks` on a worker thread; emits the results."""

    done = Signal(list)

    def __init__(self, host: str, port: int, transport: str) -> None:
        super().__init__()
        self._host = host
        self._port = port
        self._transport = transport

    def run(self) -> None:  # pragma: no cover - thread body
        self.done.emit(run_checks(self._host, self._port, self._transport))


class ConnectionCheckDialog(QDialog):
    """Shows the four Check/Test results as they arrive."""

    def __init__(
        self,
        host: str,
        port: int,
        transport: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Connection test"))
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        header = QLabel(f"{host}:{port} ({transport.upper()})")
        layout.addWidget(header)
        self._list = QListWidget()
        for step in ("DNS", "Ping", "Handshake", "RTT"):
            self._list.addItem(f"{tr(step)} ...")
        layout.addWidget(self._list)
        self._worker = _CheckWorker(host, port, transport)
        self._worker.done.connect(self._on_results)
        self._worker.start()

    def _on_results(self, results: list) -> None:  # noqa: ANN001
        self._list.clear()
        for result in results:
            status = tr("OK") if result.ok else tr("Failed")
            self._list.addItem(f"{tr(result.step)}: {status} - {result.detail}")

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._worker.wait(1000)  # never leave the probe thread dangling
        super().closeEvent(event)
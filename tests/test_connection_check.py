"""Unit tests: the Check/Test diagnostics (v0.4.0) - no real network.

Every probe function is stubbed, so the suite stays hermetic; the real
steps are exercised by the user via the dialog's Check/Test button.
"""

from __future__ import annotations

import time

import connection_check
from connection_check import CheckResult, ConnectionCheckDialog


def _spin(qapp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.02)


def test_run_checks_order_is_dns_ping_handshake_rtt(monkeypatch):
    calls = []

    def fake_dns(host):
        calls.append("DNS")
        return CheckResult("DNS", True, "1.2.3.4")

    def fake_ping(host):
        calls.append("Ping")
        return CheckResult("Ping", False, "blocked or unreachable")

    def fake_handshake(host, port, transport):
        calls.append("Handshake")
        return CheckResult("Handshake", True, "10 ms"), 10.0

    monkeypatch.setattr(connection_check, "check_dns", fake_dns)
    monkeypatch.setattr(connection_check, "check_ping", fake_ping)
    monkeypatch.setattr(connection_check, "check_handshake", fake_handshake)
    results = connection_check.run_checks("h", 22, "ssh")
    # A failed ping never stops the check.
    assert calls == ["DNS", "Ping", "Handshake"]
    assert [r.step for r in results] == ["DNS", "Ping", "Handshake", "RTT"]
    assert results[3].ok
    assert "10 ms" in results[3].detail


def test_dialog_shows_four_results(qapp, monkeypatch):
    canned = [
        CheckResult("DNS", True, "1.2.3.4"),
        CheckResult("Ping", False, "blocked or unreachable"),
        CheckResult("Handshake", True, "10 ms"),
        CheckResult("RTT", True, "10 ms"),
    ]
    monkeypatch.setattr(
        connection_check,
        "run_checks",
        lambda host, port, transport: canned,
    )
    dialog = ConnectionCheckDialog("h", 22, "ssh")
    _spin(qapp, 1.0)
    assert dialog._list.count() == 4
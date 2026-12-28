"""Unit tests: M4 session logging.

Every test monkeypatches ``config_dir`` to a ``tmp_path`` so nothing is
ever written to the real user config.
"""

from __future__ import annotations

import os

import session_log
from session_log import SessionLogger, default_log_path, logs_dir


def test_logs_dir_created_under_config(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    path = logs_dir()
    assert path == os.path.join(str(tmp_path), "logs")
    assert os.path.isdir(path)


def test_default_path_unique_per_call(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    first = default_log_path()
    second = default_log_path()
    assert first != second  # same-second starts never share a file
    assert first.startswith(os.path.join(str(tmp_path), "logs"))
    assert first.endswith(".log")


def test_write_strips_ansi_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=False)
    path = log.start()
    assert path is not None and log.is_active
    log.write("\x1b[31mHello\x1b[0m world\r\n")
    log.stop()
    with open(path, encoding="utf-8") as handle:
        assert handle.read() == "Hello world\n"


def test_raw_mode_keeps_ansi(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=False, raw=True)
    path = log.start()
    log.write("\x1b[31mRed\x1b[0m\r\n")
    log.stop()
    with open(path, encoding="utf-8") as handle:
        assert handle.read() == "\x1b[31mRed\x1b[0m\n"


def test_timestamp_prefix(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=True)
    path = log.start()
    log.write("line one\r\n")
    log.stop()
    with open(path, encoding="utf-8") as handle:
        content = handle.read()
    assert content.startswith("[")
    assert content.endswith("] line one\n")


def test_partial_line_buffered_until_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=False)
    path = log.start()
    log.write("Hello")
    with open(path, encoding="utf-8") as handle:
        assert handle.read() == ""  # nothing complete yet
    log.write(" world\r\n")
    with open(path, encoding="utf-8") as handle:
        assert handle.read() == "Hello world\n"
    log.stop()


def test_stop_flushes_partial_line(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=False)
    path = log.start()
    log.write("tail without a newline")
    log.stop()
    with open(path, encoding="utf-8") as handle:
        assert handle.read() == "tail without a newline\n"
    assert not log.is_active


def test_start_replaces_active_log(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger(timestamp=False)
    first = log.start()
    log.write("first session\r\n")
    second = log.start()
    assert second != first
    assert log.is_active
    log.stop()
    with open(first, encoding="utf-8") as handle:
        assert handle.read() == "first session\n"  # closed, frozen


def test_stop_and_write_while_inactive_are_noops(tmp_path, monkeypatch):
    monkeypatch.setattr(session_log, "config_dir", lambda: str(tmp_path))
    log = SessionLogger()
    log.stop()  # never started: must not raise
    log.write("ignored")  # inactive: dropped
    assert not log.is_active
    assert log.path is None
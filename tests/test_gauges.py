"""Unit tests: M3 gauge value extraction and spec persistence.

Persistence tests monkeypatch ``config_dir`` to a ``tmp_path`` so they never
read or write the real user config.
"""

from __future__ import annotations

import gauges
from gauges import GaugeSpec, extract_gauge_value, load_gauges, save_gauges


# -- value extraction ---------------------------------------------------------


def test_extract_capture_group():
    assert extract_gauge_value(r"HP: (\d+)/100", "HP: 75/100") == 75.0


def test_extract_whole_match_when_no_group():
    assert extract_gauge_value(r"\d+", "You have 42 points") == 42.0


def test_extract_no_match_is_none():
    assert extract_gauge_value(r"mana: (\d+)", "HP: 75") is None


def test_extract_invalid_regex_is_none():
    # A bad pattern must not crash; the gauge is simply left unchanged.
    assert extract_gauge_value(r"[unclosed", "x") is None


def test_extract_empty_pattern_is_none():
    assert extract_gauge_value("", "x") is None


def test_extract_non_numeric_token_is_none():
    assert extract_gauge_value(r"(\w+)", "HP: seventy") is None


# -- spec persistence ---------------------------------------------------------


def test_gauge_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(gauges, "config_dir", lambda: str(tmp_path))
    specs = [
        GaugeSpec(label="HP", pattern=r"HP: (\d+)", maximum=100),
        GaugeSpec(label="MP", pattern=r"MP: (\d+)", maximum=50),
    ]
    save_gauges(specs)
    loaded = load_gauges()
    assert len(loaded) == 2
    assert loaded[0].label == "HP"
    assert loaded[0].pattern == r"HP: (\d+)"
    assert loaded[0].maximum == 100
    assert loaded[1].maximum == 50


def test_gauge_maximum_is_clamped_positive(tmp_path, monkeypatch):
    monkeypatch.setattr(gauges, "config_dir", lambda: str(tmp_path))
    save_gauges([GaugeSpec(label="HP", pattern=r"(\d+)", maximum=0)])
    loaded = load_gauges()
    assert loaded[0].maximum >= 1  # a zero/negative max is normalised
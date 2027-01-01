"""Unit tests: RTT estimation + the latency bar (v0.4.0)."""

from __future__ import annotations

import time

from rtt import MAX_MS, RttBar, RttMeter


def test_meter_starts_empty():
    meter = RttMeter()
    assert meter.value is None


def test_meter_samples_send_to_text():
    meter = RttMeter()
    meter.note_send()
    time.sleep(0.05)
    meter.note_text()
    assert meter.value is not None
    assert 20.0 <= meter.value < 2000.0  # a ~50 ms sample


def test_meter_text_without_send_is_ignored():
    meter = RttMeter()
    meter.note_text()
    assert meter.value is None


def test_meter_only_the_first_text_completes_a_sample():
    meter = RttMeter()
    meter.note_send()
    meter.note_text()
    first = meter.value
    meter.note_text()  # a second chunk must not overwrite the sample
    assert meter.value == first


def test_meter_reset_clears():
    meter = RttMeter()
    meter.note_send()
    meter.note_text()
    meter.reset()
    assert meter.value is None


def test_bar_renders_with_and_without_value(qapp):
    bar = RttBar()
    bar.set_value(None)
    bar.set_value(123.0)
    bar.set_value(MAX_MS + 500)  # far right: the needle clamps, no crash
    bar.grab()  # forces a paint
    assert bar._ms == MAX_MS + 500

def test_bar_is_three_times_taller(qapp):
    bar = RttBar()
    # 3x the original 18 px (v0.4.x).
    assert bar.minimumHeight() == 54


def test_bar_paints_across_the_scale(qapp):
    bar = RttBar()
    bar.resize(600, 54)
    bar.show()
    for ms in (5.0, 500.0, 1000.0, 2000.0, 5000.0):
        bar.set_value(ms)
        bar.grab()  # forces a paint
    bar.set_value(None)
    bar.grab()

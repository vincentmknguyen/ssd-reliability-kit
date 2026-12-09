import json
from pathlib import Path

import pytest

from kit.monitor import compare, make_record

SAMPLE = json.loads((Path(__file__).parent / "data" / "smart_sample.json").read_text())
BASE = make_record(SAMPLE)


def changed(**values):
    return {**BASE, **values}


def test_identical_readings_have_no_flags():
    assert compare(BASE, changed()) == []


def test_first_reading_has_no_flags_when_healthy():
    assert compare(None, BASE) == []


def test_normal_use_is_not_flagged():
    current = changed(
        temp_c=45,
        tb_written=BASE["tb_written"] + 0.5,
        data_units_read=BASE["data_units_read"] + 1000,
        power_on_hours=BASE["power_on_hours"] + 1,
        power_cycles=BASE["power_cycles"] + 1,
        percent_used=BASE["percent_used"] + 1,
    )
    assert compare(BASE, current) == []


@pytest.mark.parametrize(
    "key",
    [
        "tb_written",
        "data_units_read",
        "power_cycles",
        "power_on_hours",
        "unsafe_shutdowns",
    ],
)
def test_counter_going_down_is_flagged(key):
    flags = compare(BASE, changed(**{key: BASE[key] - 1}))
    assert len(flags) == 1
    assert flags[0].startswith(f"{key} went down")


@pytest.mark.parametrize(
    "key",
    ["media_errors", "num_err_log_entries", "unsafe_shutdowns", "warning_temp_time"],
)
def test_error_counter_going_up_is_flagged(key):
    flags = compare(BASE, changed(**{key: BASE[key] + 1}))
    assert flags == [f"{key} went up: {BASE[key]} -> {BASE[key] + 1}"]


def test_critical_warning_names_the_bits():
    # 0b1001 = bit 0 and bit 3.
    assert compare(None, changed(critical_warning=0b1001)) == [
        "critical_warning is 9: available spare below threshold, media is read-only"
    ]


@pytest.mark.parametrize("spare, flagged", [(100, False), (99, True), (50, True)])
def test_spare_against_threshold(spare, flagged):
    flags = compare(None, changed(available_spare=spare))
    assert any("threshold" in flag for flag in flags) is flagged


def test_spare_going_down_is_flagged():
    previous = changed(available_spare_threshold=10)
    current = changed(available_spare_threshold=10, available_spare=98)
    assert compare(previous, current) == ["available_spare went down: 100 -> 98"]


def test_percent_used_jump_is_flagged():
    flags = compare(BASE, changed(percent_used=BASE["percent_used"] + 2))
    assert flags == ["percent_used jumped: 3 -> 5"]


def test_rated_life_consumed_is_flagged():
    flags = compare(None, changed(percent_used=100))
    assert flags == ["percent_used is 100: rated life consumed"]


@pytest.mark.parametrize("temp, flagged", [(69, False), (70, True)])
def test_temperature_limit(temp, flagged):
    assert bool(compare(BASE, changed(temp_c=temp))) is flagged


def test_new_serial_skips_counter_checks():
    current = changed(serial="OTHER", power_cycles=1)
    assert compare(BASE, current) == ["drive serial number changed"]


def test_value_that_disappears_is_flagged():
    assert compare(BASE, changed(media_errors=None)) == [
        "media_errors is no longer reported"
    ]


def test_value_never_reported_is_skipped():
    both = changed(warning_temp_time=None)
    assert compare(both, both) == []

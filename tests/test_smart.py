import json
import subprocess
from pathlib import Path

import pytest

from kit import smart

SAMPLE = json.loads((Path(__file__).parent / "data" / "smart_sample.json").read_text())


def fake_run(monkeypatch, stdout, returncode=0):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(smart.subprocess, "run", run)


def test_parse_sample():
    assert smart.parse_health(SAMPLE) == {
        "model": "APPLE SSD AP0512Z",
        "serial": "SAMPLE0000000001",
        "firmware": "1234.100",
        "temp_c": 34,
        "percent_used": 3,
        "available_spare": 100,
        "tb_written": pytest.approx(202659135 * 512_000 / 1e12),
        "power_cycles": 412,
        "power_on_hours": 2874,
        "unsafe_shutdowns": 9,
        "media_errors": 0,
        "critical_warning": 0,
    }


def test_tb_written_from_sample():
    # 202,659,135 data units x 512,000 bytes, from the sample file, not the real drive.
    assert smart.parse_health(SAMPLE)["tb_written"] == pytest.approx(103.76147712)


def test_unreported_fields_are_none():
    record = smart.parse_health({})
    assert len(record) == 12
    assert all(value is None for value in record.values())


def test_zero_written_is_not_none():
    raw = {"nvme_smart_health_information_log": {"data_units_written": 0}}
    assert smart.parse_health(raw)["tb_written"] == 0


def test_run_returns_json(monkeypatch):
    fake_run(monkeypatch, json.dumps(SAMPLE))
    assert smart.run_smartctl() == SAMPLE


# Bit 2: a command failed. Bit 3: drive says it is failing.
@pytest.mark.parametrize("status", [4, 8])
def test_drive_problem_bits_keep_the_reading(monkeypatch, status):
    fake_run(monkeypatch, json.dumps(SAMPLE), returncode=status)
    assert smart.run_smartctl() == SAMPLE


@pytest.mark.parametrize("status", [1, 2, -9])
def test_fatal_exit_raises(monkeypatch, status):
    fake_run(monkeypatch, "{}", returncode=status)
    with pytest.raises(smart.SmartctlError):
        smart.run_smartctl()


def test_garbage_output_raises_smartctl_error(monkeypatch):
    # Exit status 0, so only the unreadable output can cause the error.
    fake_run(monkeypatch, "\x00!! garbage <not json> {{{", returncode=0)
    with pytest.raises(smart.SmartctlError, match="invalid JSON"):
        smart.run_smartctl()


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.TimeoutExpired("smartctl", 30)]
)
def test_launch_failures_raise(monkeypatch, error):
    def run(cmd, **kwargs):
        raise error

    monkeypatch.setattr(smart.subprocess, "run", run)
    with pytest.raises(smart.SmartctlError):
        smart.run_smartctl()

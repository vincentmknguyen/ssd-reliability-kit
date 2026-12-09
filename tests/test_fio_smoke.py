import json
import subprocess

import pytest

from kit import fio_smoke


def stats(iops, bw_kib_s, p99_ns, p9999_ns):
    return {
        "iops": iops,
        "bw": bw_kib_s,
        "clat_ns": {"percentile": {"99.000000": p99_ns, "99.990000": p9999_ns}},
    }


def fio_json(read, write, error=0):
    return json.dumps({"jobs": [{"error": error, "read": read, "write": write}]})


USED = stats(11553.4, 46213, 134144, 1499136)
UNUSED = {"iops": 0, "bw": 0, "clat_ns": {}}


def fake_run(monkeypatch, tmp_path, stdout, returncode=0):
    commands = []

    def run(cmd, **kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(fio_smoke.subprocess, "run", run)
    monkeypatch.setattr(fio_smoke, "TEST_FILE", str(tmp_path / "testfile"))
    return commands


@pytest.mark.parametrize("rw", ["randread", "read"])
def test_read_jobs_convert_units(monkeypatch, tmp_path, rw):
    fake_run(monkeypatch, tmp_path, fio_json(read=USED, write=UNUSED))
    assert fio_smoke.run_fio(rw) == {
        "iops": 11553.4,
        "bw_mib_s": pytest.approx(45.130, abs=0.001),  # 46213 KiB/s
        "p99_us": pytest.approx(134.144),
        "p9999_us": pytest.approx(1499.136),
    }


@pytest.mark.parametrize("rw", ["randwrite", "write"])
def test_write_jobs_use_write_stats(monkeypatch, tmp_path, rw):
    fake_run(monkeypatch, tmp_path, fio_json(read=UNUSED, write=USED))
    assert fio_smoke.run_fio(rw)["iops"] == 11553.4


@pytest.mark.parametrize(
    "rw, bs",
    [("randread", "4k"), ("randwrite", "4k"), ("read", "128k"), ("write", "128k")],
)
def test_command(monkeypatch, tmp_path, rw, bs):
    commands = fake_run(monkeypatch, tmp_path, fio_json(read=USED, write=USED))
    fio_smoke.run_fio(rw)
    for flag in (f"--rw={rw}", f"--bs={bs}", "--direct=1", "--runtime=60"):
        assert flag in commands[0]
    assert f"--filename={tmp_path / 'testfile'}" in commands[0]


def test_unknown_job_is_rejected():
    with pytest.raises(ValueError):
        fio_smoke.run_fio("trim")


@pytest.mark.parametrize(
    "stdout, returncode",
    [("garbage", 0), ("{}", 0), (fio_json(USED, USED, error=5), 0), ("", 1)],
)
def test_bad_results_raise(monkeypatch, tmp_path, stdout, returncode):
    fake_run(monkeypatch, tmp_path, stdout, returncode)
    with pytest.raises(fio_smoke.FioError):
        fio_smoke.run_fio("randread")

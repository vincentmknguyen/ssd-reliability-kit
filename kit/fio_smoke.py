"""Small fio performance check on a 1 GiB test file (TC-007)."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

# Always a regular file, never a raw device: the write jobs overwrite it.
TEST_FILE = "data/testfile"
RESULTS_FILE = "results/fio_smoke.jsonl"
SIZE = "1G"
RUNTIME_S = 60

# Block size for each job: small for random, large for sequential.
BLOCK_SIZES = {"randread": "4k", "randwrite": "4k", "read": "128k", "write": "128k"}


class FioError(RuntimeError):
    """fio could not produce a usable result."""


def build_command(rw):
    if rw not in BLOCK_SIZES:
        raise ValueError(f"rw must be one of {', '.join(BLOCK_SIZES)}, not {rw!r}")
    return [
        "fio",
        f"--name={rw}",
        f"--filename={TEST_FILE}",
        f"--size={SIZE}",
        f"--rw={rw}",
        f"--bs={BLOCK_SIZES[rw]}",
        "--iodepth=1",
        "--direct=1",
        f"--runtime={RUNTIME_S}",
        "--time_based",
        "--output-format=json",
    ]


def parse_fio(output, rw):
    """Pull IOPS, bandwidth and tail latency out of fio's JSON output."""
    try:
        job = json.loads(output)["jobs"][0]
        if job["error"]:
            raise FioError(f"fio job {rw} reported error {job['error']}")
        # fio fills in both sections; the unused one is all zeros.
        stats = job["write" if rw.endswith("write") else "read"]
        percentile = stats["clat_ns"]["percentile"]
        return {
            "iops": stats["iops"],
            "bw_mib_s": stats["bw"] / 1024,  # fio's bw is KiB/s
            "p99_us": percentile["99.000000"] / 1000,  # fio's clat is ns
            "p9999_us": percentile["99.990000"] / 1000,
        }
    except (json.JSONDecodeError, KeyError, IndexError) as exc:
        raise FioError(f"unexpected fio output for {rw}: {exc!r}") from exc


def run_fio(rw: str) -> dict:
    """Run one job and return {"iops", "bw_mib_s", "p99_us", "p9999_us"}."""
    command = build_command(rw)
    Path(TEST_FILE).parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=RUNTIME_S + 120
        )
    except FileNotFoundError as exc:
        raise FioError("fio not found; install it with `brew install fio`") from exc
    except subprocess.TimeoutExpired as exc:
        raise FioError(f"fio timed out running {rw}") from exc

    if result.returncode != 0:
        raise FioError(
            f"fio {rw} failed (exit status {result.returncode}): "
            f"{result.stderr.strip() or 'no message'}"
        )
    return parse_fio(result.stdout, rw)


def main():
    results = Path(RESULTS_FILE)
    results.parent.mkdir(parents=True, exist_ok=True)
    try:
        for rw, block_size in BLOCK_SIZES.items():
            record = {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "rw": rw,
                "bs": block_size,
                **run_fio(rw),
            }
            with results.open("a", encoding="utf-8") as out:
                out.write(json.dumps(record) + "\n")
            print(json.dumps(record), flush=True)
    except FioError as exc:
        raise SystemExit(f"error: {exc}")
    finally:
        Path(TEST_FILE).unlink(missing_ok=True)


if __name__ == "__main__":
    main()

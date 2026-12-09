"""Read NVMe SSD health with smartctl and turn it into a clean record (TC-001)."""

import json
import subprocess

DEFAULT_DEVICE = "disk0"
TIMEOUT_S = 30

# NVMe SMART log: 1 data unit = 1,000 x 512 bytes.
BYTES_PER_DATA_UNIT = 512_000
BYTES_PER_TB = 10**12

# smartctl's exit status is a bitmask. Bit 0 (bad command line) and bit 1
# (device open failed) mean there is no reading. Higher bits report problems
# with the drive itself, and those readings must be kept, not thrown away.
FATAL_EXIT_BITS = 0b11


class SmartctlError(RuntimeError):
    """smartctl could not produce a usable reading."""


def run_smartctl(device=DEFAULT_DEVICE, timeout=TIMEOUT_S):
    """Run `smartctl -j -a <device>` and return the parsed JSON. Read-only."""
    try:
        result = subprocess.run(
            ["smartctl", "-j", "-a", device],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise SmartctlError("smartctl not found; install smartmontools") from exc
    except subprocess.TimeoutExpired as exc:
        raise SmartctlError(f"smartctl timed out after {timeout} s") from exc

    try:
        raw = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SmartctlError(
            f"smartctl returned invalid JSON (exit status {result.returncode})"
        ) from exc

    # A negative return code means smartctl was killed by a signal.
    if result.returncode < 0 or result.returncode & FATAL_EXIT_BITS:
        messages = raw.get("smartctl", {}).get("messages", [])
        detail = "; ".join(m.get("string", "") for m in messages)
        raise SmartctlError(
            f"smartctl failed on {device} (exit status {result.returncode}): "
            f"{detail or 'no message'}"
        )

    return raw


def parse_health(raw):
    """Turn smartctl JSON into a flat record. Unreported fields are None."""
    log = raw.get("nvme_smart_health_information_log", {})
    units_written = log.get("data_units_written")

    return {
        "model": raw.get("model_name"),
        "serial": raw.get("serial_number"),
        "firmware": raw.get("firmware_version"),
        "temp_c": log.get("temperature"),
        "percent_used": log.get("percentage_used"),
        "available_spare": log.get("available_spare"),
        "tb_written": (
            None
            if units_written is None
            else units_written * BYTES_PER_DATA_UNIT / BYTES_PER_TB
        ),
        "power_cycles": log.get("power_cycles"),
        "power_on_hours": log.get("power_on_hours"),
        "unsafe_shutdowns": log.get("unsafe_shutdowns"),
        "media_errors": log.get("media_errors"),
        "critical_warning": log.get("critical_warning"),
    }


def main():
    try:
        record = parse_health(run_smartctl())
    except SmartctlError as exc:
        raise SystemExit(f"error: {exc}")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()

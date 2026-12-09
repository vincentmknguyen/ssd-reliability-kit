"""Log SSD health over time as JSON Lines and flag regressions (TC-002 to TC-006)."""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from kit import smart

DEFAULT_LOG = "data/health_log.jsonl"
DEFAULT_INTERVAL_S = 60
DEFAULT_DURATION_S = 3600

# TC-005: used when the drive does not report its own warning threshold (WCTEMP).
FALLBACK_TEMP_LIMIT_C = 70

# TC-004: lifetime counters, which must never go down.
LIFETIME_COUNTERS = (
    "tb_written",
    "data_units_read",
    "power_cycles",
    "power_on_hours",
    "unsafe_shutdowns",
    "media_errors",
    "num_err_log_entries",
)

# Counters where any increase is itself bad news.
ERROR_COUNTERS = (
    "media_errors",
    "num_err_log_entries",
    "unsafe_shutdowns",
    "warning_temp_time",
)

# NVMe Base Spec, SMART log byte 0. Bits 6 and 7 are reserved.
CRITICAL_WARNING_BITS = (
    "available spare below threshold",
    "temperature outside threshold",
    "reliability degraded",
    "media is read-only",
    "volatile memory backup failed",
    "persistent memory region is read-only",
)


def make_record(raw):
    """The 12 health fields, plus a timestamp and the extra values compare needs."""
    log = raw.get("nvme_smart_health_information_log", {})
    threshold = raw.get("nvme_composite_temperature_threshold", {})
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **smart.parse_health(raw),
        "available_spare_threshold": log.get("available_spare_threshold"),
        "data_units_read": log.get("data_units_read"),
        "num_err_log_entries": log.get("num_err_log_entries"),
        "warning_temp_time": log.get("warning_temp_time"),
        "temp_limit_c": threshold.get("warning", FALLBACK_TEMP_LIMIT_C),
    }


def compare(previous, current):
    """Return a list of problems in `current`. `previous` may be None.

    A check is skipped when a value it needs is None.
    """
    flags = []

    def value(record, key):
        return None if record is None else record.get(key)

    # Counters from two different drives cannot be compared.
    old_serial, new_serial = value(previous, "serial"), value(current, "serial")
    if old_serial and new_serial and old_serial != new_serial:
        flags.append("drive serial number changed")
        previous = None

    # Checks on the current reading alone.
    warning = value(current, "critical_warning")
    if warning:
        names = [
            name for bit, name in enumerate(CRITICAL_WARNING_BITS) if warning >> bit & 1
        ]
        flags.append(
            f"critical_warning is {warning}: {', '.join(names) or 'reserved bit set'}"
        )

    spare = value(current, "available_spare")
    spare_min = value(current, "available_spare_threshold")
    if spare is not None and spare_min is not None and spare <= spare_min:
        flags.append(f"available_spare {spare} is at or below threshold {spare_min}")

    used = value(current, "percent_used")
    if used is not None and used >= 100:
        flags.append(f"percent_used is {used}: rated life consumed")

    temp, limit = value(current, "temp_c"), value(current, "temp_limit_c")
    if temp is not None and limit is not None and temp >= limit:
        flags.append(f"temp_c {temp} is at or above the {limit} C limit")

    if previous is None:
        return flags

    # Checks against the previous reading.
    for key, old in previous.items():
        if old is not None and key in current and current[key] is None:
            flags.append(f"{key} is no longer reported")

    def pair(key):
        old, new = value(previous, key), value(current, key)
        return None if old is None or new is None else (old, new)

    for key in LIFETIME_COUNTERS:
        if (values := pair(key)) and values[1] < values[0]:
            flags.append(f"{key} went down: {values[0]} -> {values[1]}")

    for key in ERROR_COUNTERS:
        if (values := pair(key)) and values[1] > values[0]:
            flags.append(f"{key} went up: {values[0]} -> {values[1]}")

    if (values := pair("available_spare")) and values[1] < values[0]:
        flags.append(f"available_spare went down: {values[0]} -> {values[1]}")

    if (values := pair("percent_used")):
        old, new = values
        if new < old:
            flags.append(f"percent_used went down: {old} -> {new}")
        elif new - old > 1:
            flags.append(f"percent_used jumped: {old} -> {new}")

    return flags


def append_record(record, path=DEFAULT_LOG):
    """Add one record to the log as a single JSON line."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(record) + "\n")


def last_reading(path):
    """The newest health reading in the log, or None.

    Error entries and half-written lines are skipped.
    """
    path = Path(path)
    if not path.exists():
        return None
    for line in reversed(path.read_text(encoding="utf-8").splitlines()):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "error" not in record:
            return record
    return None


def monitor(
    path=DEFAULT_LOG,
    interval_s=DEFAULT_INTERVAL_S,
    duration_s=DEFAULT_DURATION_S,
    device=smart.DEFAULT_DEVICE,
):
    """Read the drive every `interval_s` for `duration_s`, logging each reading.

    Starts from the last reading already in the log, so changes between runs
    are caught too. A failed read is logged and monitoring carries on.
    """
    previous = last_reading(path)
    # Both ends of the window are sampled: 1 hour at 60 s gives 61 readings.
    samples = int(duration_s // interval_s) + 1
    start = time.monotonic()

    for i in range(samples):
        time.sleep(max(0, start + i * interval_s - time.monotonic()))
        try:
            record = make_record(smart.run_smartctl(device))
        except smart.SmartctlError as exc:
            record = {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "error": str(exc),
            }
            append_record(record, path)
            print(f"[{i + 1}/{samples}] {record['timestamp']} ERROR {exc}", flush=True)
            continue

        record["flags"] = compare(previous, record)
        append_record(record, path)
        previous = record
        print(
            f"[{i + 1}/{samples}] {record['timestamp']} "
            f"temp={record['temp_c']}C written={record['tb_written']}TB "
            f"flags={record['flags'] or 'none'}",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", default=DEFAULT_LOG)
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_S)
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_S)
    parser.add_argument("--device", default=smart.DEFAULT_DEVICE)
    args = parser.parse_args()
    if args.interval <= 0 or args.duration < 0:
        parser.error("--interval must be positive and --duration not negative")
    monitor(args.log, args.interval, args.duration, args.device)


if __name__ == "__main__":
    main()

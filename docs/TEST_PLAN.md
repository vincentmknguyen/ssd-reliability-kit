# SSD Reliability Test Plan

Scope: an NVMe SSD under test. "Mac" cases run on my MacBook's internal SSD
with this kit. "Lab" cases need a test host, power control, or a thermal chamber,
and are written as I would run them in a validation lab.

Sources: NVMe Base Spec 2.4 (SMART / Health log 02h), JEDEC JESD218,
OCP Datacenter NVMe SSD Spec 2.7.

---

## TC-001: Health log is readable and well-formed

- Requirement: NVMe Base Spec 2.4, SMART / Health Information log page (Log ID 02h).
  The host must be able to read the log and get every standard field back.
- Category: Health
- Preconditions: smartctl installed; the drive shows up as disk0 (`smartctl --scan`).
- Steps:
  1. Run `smartctl -j -a disk0` with a 30 s timeout.
  2. Parse the JSON and pull the 12 fields defined in kit/smart.py::parse_health
     (model, serial, firmware, temp_c, percent_used, available_spare, tb_written,
     power_cycles, power_on_hours, unsafe_shutdowns, media_errors, critical_warning).
- Pass/fail: the command returns valid JSON within 30 s, and all 12 fields are present
  and are integers/floats (strings for model, serial, firmware) or null if not reported.
- Where it runs: Mac
- Automated by: kit/smart.py::run_smartctl + parse_health (Module 2)

## TC-002: Critical warning stays zero

- Requirement: NVMe Base Spec 2.4, SMART / Health Information log (Log ID 02h),
  byte 0 "Critical Warning". Each set bit flags a drive-reported problem:
  - bit 0: available spare below threshold
  - bit 1: temperature above/below threshold
  - bit 2: NVM subsystem reliability degraded
  - bit 3: media placed in read-only mode
  - bit 4: volatile memory backup device failed
  - bit 5: persistent memory region (PMR) read-only
  - bits 7:6: reserved
- Category: Health
- Preconditions: TC-001 passes.
- Steps:
  1. Run `smartctl -j -a disk0`; record
     nvme_smart_health_information_log.critical_warning.
  2. Run the fio smoke workload (TC-007 settings).
  3. Read the log again and record critical_warning.
- Pass/fail: critical_warning == 0 at both reads. Any nonzero value fails, and the
  report names which bit(s) are set.
- Where it runs: Mac
- Automated by: kit/smart.py + kit/monitor.py::compare (Module 2)

## TC-003: Spare and wear within limits

- Requirement: NVMe Base Spec 2.4, SMART / Health Information log (Log ID 02h):
  Available Spare (byte 3, % of spare blocks left), Available Spare Threshold
  (byte 4), and Percentage Used (byte 5, estimate of rated life consumed; can go
  above 100). Spare at or below threshold also sets Critical Warning bit 0.
- Category: Health
- Preconditions: TC-001 passes.
- Steps:
  1. Run `smartctl -j -a disk0`; record available_spare, available_spare_threshold
     and percentage_used.
  2. Run the fio smoke workload (TC-007 settings).
  3. Read the log again and record the same three fields.
- Pass/fail: at both reads, available_spare > available_spare_threshold and
  percentage_used < 100. Between reads, available_spare does not decrease and
  percentage_used increases by at most 1.
- Where it runs: Mac
- Automated by: kit/smart.py + kit/monitor.py::compare (Module 2)

## TC-004: SMART counters only go up

- Requirement: NVMe Base Spec 2.4, SMART / Health log (02h): Data Units Read/Written
  (1 unit = 1000 x 512 bytes), Power Cycles, Power On Hours, Unsafe Shutdowns,
  Media and Data Integrity Errors. These are lifetime counters and must never go down.
- Category: Health
- Preconditions: TC-001 passes.
- Steps:
  1. Read the health log; record all six counters.
  2. Write a known amount of data: fio, 4 GiB sequential write to a test file.
  3. Read the log again.
  4. Reboot the Mac, then read the log a third time.
- Pass/fail: no counter is lower than its previous reading at any read.
  Data Units Written increases by at least 4 GiB / 512,000 bytes = 8,389 units
  (more is fine, since macOS writes in the background). Power Cycles increases by
  at least 1 after the reboot.
- Where it runs: Mac
- Automated by: kit/monitor.py::compare (Module 2)

## TC-005: Temperature stays under the warning threshold

- Requirement: NVMe Base Spec 2.4: Composite Temperature (SMART log 02h, bytes 1-2,
  in Kelvin) must stay below WCTEMP (Warning Composite Temperature Threshold,
  Identify Controller). Warning Composite Temperature Time (SMART log, minutes
  spent above WCTEMP) records any time over it.
- Category: Health
- Preconditions: TC-001 passes; Mac on AC power, lid open, room temperature.
- Steps:
  1. Record WCTEMP, composite temperature and warning temperature time.
  2. Run a 10-minute fio mixed workload (70/30 random read/write, 4K, QD32).
  3. Sample temperature every 10 s during the run.
  4. Read the log again at the end.
- Pass/fail: max sampled temperature < WCTEMP, and warning temperature time
  increases by 0 minutes. If the drive does not report WCTEMP, use 70 C and say so
  in the report.
- Where it runs: Mac (Lab version: same steps in a thermal chamber at 0 C and 55 C
  ambient)
- Automated by: kit/monitor.py (Module 2)

## TC-006: No media errors during a workload

- Requirement: NVMe Base Spec 2.4, SMART / Health log (02h): Media and Data Integrity
  Errors (unrecovered data integrity errors) and Number of Error Information Log
  Entries.
- Category: Errors
- Preconditions: TC-001 passes; at least 5 GB free.
- Steps:
  1. Record media_errors and num_err_log_entries.
  2. Run fio with data verification: 4 GiB random write, 4K blocks,
     `--verify=crc32c`, then read back and verify.
  3. Record both counters again.
- Pass/fail: fio reports 0 verify errors, media_errors delta == 0, and
  num_err_log_entries delta == 0.
- Where it runs: Mac
- Automated by: kit/workload.py + kit/monitor.py::compare (Module 2)

## TC-007: Random 4K read tail latency

- Requirement: OCP Datacenter NVMe SSD Spec 2.7, Latency Monitor section. Datacenter
  customers judge drives by tail latency (p99, p99.99), not averages. The OCP Latency
  Monitor log lets the drive count and timestamp slow commands itself.
- Category: Performance
- Preconditions: TC-001 passes; Mac idle, on AC power; 1 GiB test file preallocated.
- Steps:
  1. `fio --name=rr --filename=testfile --size=1G --rw=randread --bs=4k
     --iodepth=1 --direct=1 --runtime=60 --time_based --output-format=json`
  2. Parse p50, p99 and p99.99 completion latency from the JSON.
  3. Repeat 3 times.
- Pass/fail (assumed targets; a real product spec sets these): p99 <= 200 us and
  p99.99 <= 2 ms on every run, and the p99 of the 3 runs varies by less than 20%.
  Lab version: the same at QD1 and QD128 on the drive under test, plus the drive's
  Latency Monitor log shows 0 commands over the configured threshold.
- Where it runs: Mac (small) + Lab
- Automated by: kit/fio_parse.py (Module 2)

## TC-008: Data retention after wear (power-off)

- Requirement: JEDEC JESD218, enterprise class: after the drive reaches its rated
  endurance (TBW), data must be readable after 3 months powered off at 40 C, with
  UBER <= 1e-16. Client class is 1 year at 30 C, UBER <= 1e-15.
- Category: Retention
- Preconditions: sample drives pre-worn to 100% rated TBW (TC-009).
- Steps:
  1. Write a known pattern with checksums to the full drive.
  2. Power off. Bake at high temperature to speed up charge loss
     (JESD218 Arrhenius model, Ea = 1.1 eV) for a time equal to 3 months at 40 C.
  3. Power on at room temperature and read back every LBA, comparing checksums.
- Pass/fail: 0 miscompares, 0 uncorrectable read errors, and the measured UBER is
  within 1e-16 across the sample.
- Where it runs: Lab (needs worn drives and an oven)
- Automated by: lab harness (not in this kit)

## TC-009: Endurance (TBW) class

- Requirement: JEDEC JESD218 (endurance rating) using the JESD219 enterprise workload:
  the drive must reach its rated TBW with functional failure rate <= 3% and
  UBER <= 1e-16, then still pass retention (TC-008).
- Category: Endurance
- Preconditions: new sample drives; firmware under test loaded.
- Steps:
  1. Run the JESD219 enterprise workload (mostly random, small transfers) until
     host writes reach the rated TBW.
  2. Log the SMART log every hour: percentage_used, available_spare, media_errors,
     host and NAND writes (for write amplification).
  3. Hand the worn drives to TC-008.
- Pass/fail: at rated TBW, percentage_used <= 100, available_spare > threshold,
  critical_warning == 0, failure rate <= 3% of drives, and UBER <= 1e-16.
- Where it runs: Lab (weeks of runtime on many drives)
- Automated by: lab harness; kit/monitor.py does the SMART logging part

## TC-010: Unsafe shutdown is counted and recovered

- Requirement: NVMe Base Spec 2.4, SMART / Health log (02h): Unsafe Shutdowns counts
  power losses without a proper shutdown notification. The drive must count each
  one and come back with no data damage.
- Category: Power
- Preconditions: TC-001 passes; drive on a test host with a programmable power supply.
- Steps:
  1. Record unsafe_shutdowns and media_errors.
  2. Start a write workload with verification, then cut power mid-write.
  3. Restore power; time until the drive is ready and the host sees it.
  4. Repeat 100 times, then read the log.
- Pass/fail: unsafe_shutdowns delta == 100, the drive is ready within 10 s every
  time (assumed target), media_errors delta == 0, and verified data has 0 miscompares.
- Where it runs: Lab
- Automated by: lab harness; ssdlab/power_cycle.py shows the logic on the simulator

## TC-011: Power-loss protection keeps acknowledged writes

- Requirement: OCP Datacenter NVMe SSD Spec 2.7, PLP section: every write the drive
  has reported as complete must survive a sudden power loss, even without a Flush.
  Backup capacitors hold the drive up long enough to save its cache.
- Category: Power
- Preconditions: TC-010 passes; PLP capacitor health reports good.
- Steps:
  1. Run random 4K writes, logging every LBA and data signature the moment the drive
     acknowledges it.
  2. Cut power at a random point.
  3. Power on and read back every logged LBA.
  4. Repeat 1,000 times at random cut points.
- Pass/fail: 0 acknowledged writes lost or corrupted across all 1,000 cuts.
  Critical Warning bit 4 (volatile backup failed) stays 0.
- Where it runs: Lab
- Automated by: lab harness

## TC-012: Error recovery reports errors cleanly

- Requirement: OCP Datacenter NVMe SSD Spec 2.7, Error Recovery section: when the drive
  can't recover data, it must return a clear error status in time, log it, and keep
  serving other I/O. It must not hang or return wrong data silently.
- Category: Errors
- Preconditions: TC-001 passes; test host with nvme-cli.
- Steps:
  1. Mark 10 known LBAs bad with the NVMe Write Uncorrectable command.
  2. Read each one.
  3. Read nearby good LBAs at the same time.
  4. Check the Error Information log, then rewrite the 10 LBAs and read them again.
- Pass/fail: each bad read returns Unrecovered Read Error status within 1 s
  (no timeout or reset), num_err_log_entries increases by 10, good LBAs read
  correctly, and after the rewrite all 10 LBAs read back with no errors.
- Where it runs: Lab
- Automated by: lab harness; ssdlab/triage.py shows the triage logic

## TC-013: Telemetry log can be pulled

- Requirement: NVMe Base Spec 2.4 Telemetry Host-Initiated log (07h) and
  Controller-Initiated log (08h); OCP 2.7 Telemetry section requires datacenter drives
  to support them so vendors can debug field failures.
- Category: Errors
- Preconditions: test host with nvme-cli.
- Steps:
  1. `nvme telemetry-log /dev/nvme0 --output-file=tele.bin` (host-initiated).
  2. Check the header: log ID 07h and the data area sizes.
  3. Run I/O at the same time and repeat 10 times.
- Pass/fail: all 10 pulls succeed within 60 s each, the header is valid, Data Area 1
  is non-empty, and I/O keeps running with no errors during the pull.
- Where it runs: Lab (macOS has no nvme-cli access to the internal SSD)
- Automated by: lab harness

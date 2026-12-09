My Mac has written -> data_units_written": 202659135

1 data unit = 1,000 x 512 bytes

So:
202,659,135 x 512,000 bytes 

My Mac has written 104 TB and used 4% of its rated life according to smartctl -j -a disk0


## Why is p99.99 latency so much higher than the average?

In my 4K random read run at queue depth 1, the average was 86 us, p99 was
134 us and p99.99 was 1.5 ms, about 17 times the average.

Most reads take the same short path: look up the address, read the NAND page,
correct errors, return the data. The average describes that path. p99.99 is the
slowest 1 in 10,000, where something got in the way, for example:

- the NAND die was busy with a program or erase, which takes far longer than a read
- garbage collection or wear leveling was running in the background
- the page needed read retries or heavier error correction
- the drive was waking from a low-power state, or slowing down because of heat
- the host was the cause (macOS scheduling), since fio times the whole I/O path

These are rare, so they barely move the average, but they are very slow.
(These are general causes. My run does not show which one happened.)

## Why do datacenter customers care more about p99.99 than the average?

- One user request often fans out to many drives and waits for the slowest one.
  If a request needs 100 reads, and they are independent, the chance that at
  least one is slower than p99.99 is 1 - 0.9999^100, about 1%. With 1,000 reads
  it is about 10%.
- Rare is not rare at volume. At about 11,000 IOPS, 1 in 10,000 happens about
  once every second.
- Service promises are written around the slow requests. A good average can hide
  stalls that cause timeouts and retries.

---
step: 6
title: "Measure wake-up interval jitter with ClockCycles"
minutes: 12
requires_toolchain: true
---

# 6. Measure wake-up interval jitter with `ClockCycles()`

A program scheduled at 1,000 Hz aims to wake every 1,000 microseconds. How far apart are the wake-ups in practice? The timing probe reads the QNX cycle counter at each wake-up and compares the observed interval with the requested one.

## Read the measurement code

The full probe is `qnx_pilot/examples/clockcycles_probe.c`. It reads `SYSPAGE_ENTRY(qtime)->cycles_per_sec` for the frequency of the counter that `ClockCycles()` uses. In the loop, it advances an absolute deadline by the requested period and calls `clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, ...)`. If a signal interrupts the sleep, it retries the same deadline. Absolute deadlines keep recurring wake-ups tied to the original schedule. When the schedule falls behind, a wake-up can arrive very late and a following one can follow almost immediately.

```c
const uint64_t now = ClockCycles();
const double interval_us = (double)(now - previous) * 1000000.0 / cycles_per_sec;
previous = now;
const double error = interval_us - (double)period_us;
const double jitter = error < 0.0 ? -error : error;
```

This absolute error treats short intervals and long intervals the same. It measures gaps between observations. Measuring lateness against each scheduled deadline, counting missed deadlines, and measuring latency from an external event to a response are different experiments. Sensor Actor reports missed ticks from its own timer loop. Keep those counts separate from the probe's interval errors.

## Build and boot the probe directly

Run from the repository root in the build environment with SDP 8.0 sourced and write permission for `build/`. The buildfile needs the SDP's QNX `toybox` package, including the `base64`, `sha1sum`, `uname` and `timeout` applets used for serial deployment.

```bash
mkdir -p build
qcc -Vgcc_ntox86_64 -Wall -Wextra \
  -o build/clockcycles-probe qnx_pilot/examples/clockcycles_probe.c
mkifs qnx_pilot/examples/minimal-x86_64.build build/minimal.ifs
qemu-system-x86_64 -accel tcg -cpu max -smp 2 -m 2048 \
  -display none -monitor none -nic none -no-reboot \
  -kernel build/minimal.ifs -serial stdio
```

The same probe and buildfile were used by Pilot in E02. Your direct run should print `QNX_PILOT_LATENCY`, then `QNX_PILOT_CONSOLE_READY` after setting up the interactive console. The ready marker also means the guest has mounted its private RAM filesystem at `/tmp`. The buildfile deliberately turns off shell echo and clears the prompt for Pilot. A quiet console after the marker is expected. Press **Ctrl-C** to stop the foreground emulator before starting the managed run in step 7.

## Compare three measurements from E02

The two arguments `100 1000` request 100 samples at a 1,000 µs period. The report sorts the absolute errors and uses nearest-rank percentiles. With 100 observations, p99 is the 99th sorted value, and the maximum is the 100th. Histogram upper bounds are exclusive. The final `null` bucket counts errors of 500 µs or greater.

| E02 invocation | p50 (µs) | p99 (µs) | Errors ≥ 500 µs |
| --- | --- | --- | --- |
| Embedded probe at boot | 996.364 | 10,907.908 | 98 of 100 |
| Deployed executable via `run` | 441.127 | 3,319.044 | 48 of 100 |
| Independent `latency` call | 996.673 | 7,885.466 | 99 of 100 |

The last run's maximum was 8,720.443 µs. The guest and emulator compete for host CPU time, and your results will vary. A p99 of 7,885.466 µs describes this sample of interval errors under TCG. To establish a timing budget for a physical device, measure on the intended hardware with representative load.

::: checkpoint Checkpoint
The boot diagnostic gives a `QNX_PILOT_LATENCY` line with `samples: 100` and `period_us: 1000`. Add the histogram counts to check that every observation is accounted for. The recorded data lives in `experiments/e02-pilot-serial/`.
:::

# Sensor Actor (QNX 8.0)

A real-time reference application for **QNX OS 8.0**: a resource manager that
exposes a virtual sensor as `/dev/sensor0`, a sampling loop driven by kernel timer pulses
requested at **1 kHz**, wake-up latency against a monotonic schedule,
`ClockCycles()` jitter statistics, **slog2** logging and a client that waits for **pulses**
(`ionotify()`) and prints a **latency histogram**.

* QNX version: **QNX SDP 8.0** (QNX Everywhere)
* Target: **x86_64 under QEMU** (boot image built by `mkifs`) or any QNX 8.0 x86_64 target
* Toolchain: **`qcc -V gcc_ntox86_64`** (`make qnx`)

Design, the list of QNX-specific APIs with their reference pages, the wire
format and the test results are in [`docs/sensor-actor.md`](../../docs/sensor-actor.md).
The boot image buildfile is [`images/sensor-actor.build`](../../images/sensor-actor.build).

## Build (QNX 8.0)

```sh
# with the QNX SDP 8.0 environment sourced (qnxsdp-env.sh)
make qnx                      # -> ./sensor_actor ./sensor_client
make qnx CPU=aarch64le        # another target
```

## Build the boot image and run it under QEMU

Run these commands from the repository root after building both executables. See the [original run](../../experiments/e03-sensor-actor/README.md) and the
[E05 read and notification checks](../../experiments/e05-sensor-actor/README.md).

```sh
mkifs -vv images/sensor-actor.build images/sensor-actor.ifs
qemu-system-x86_64 -accel tcg -cpu max -m 512M -kernel images/sensor-actor.ifs -nographic -monitor none
```

The image starts `slogger2`, a serial console and `sensor_actor` automatically,
runs the client for two seconds and drops to a shell. In the guest:

```sh
sensor_client -n /dev/sensor0 -d 5          # latency + jitter report with histograms
sensor_client -n /dev/sensor0 -d 5 -j       # Sensor Actor JSON summary
sensor_client -n /dev/sensor0 -d 5 -P -j   # use poll() and print a JSON report
sensor_client -n /dev/sensor0 -d 5 -p 40   # lower the sampling thread priority, then measure
slog2info -w sensor_actor                   # follow the actor's slog2 buffer
```

## Interpreting the report

The server histogram covers all samples represented by the current statistics
snapshot. `read_calls` counts positive reads and `samples_read` counts the sample
records returned to this client. `window_pulses_received` counts explicit
notification pulses received in the default `ionotify()` mode. In `poll()`
mode the library handles readiness. `client_sequence_gaps` counts omitted
sequence numbers between observed samples. Client jitter uses consecutive
sample timestamps. Its first bin includes all values below 1 μs, including
negative jitter, and its last bin is open-ended from 10 ms.

## Host tests (no SDP required)

```sh
make test                    # unit + integration tests of the sampling and statistics logic
make host                    # also compiles the QNX sources against stub headers
```

## Layout

```
include/sensor_actor.h       wire protocol: samples, _IO_MSG requests, replies, pulse codes
src/sensor_core.[ch]         ring buffer, simulated sensor, statistics, histogram (portable)
src/sensor_rtic.[ch]         the 1 kHz loop (portable; uses the platform layer)
src/sensor_platform.h        channel/pulse/timer/clock/priority/logging interface
src/qnx/sensor_platform_qnx.c   QNX 8.0 implementation (TimerCreate, MsgReceivePulse, slog2, ...)
src/sensor_actor.c           resource manager (resmgr_attach + dispatch loop)
src/sensor_client.c          client (open, MsgSend, ionotify + pulses, read, histogram)
host_stub/                   POSIX stand-in and stub headers for host builds and tests
tests/                       host tests and the QNX short-read regression
```

License: MIT (see the repository root).

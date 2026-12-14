---
step: 5
title: "Expose a device with a resource manager"
minutes: 15
requires_toolchain: true
---

# 5. Expose a device with a resource manager

A resource manager is a process that registers a pathname and handles the messages that arrive when another process opens or reads it. On QNX, a client can use familiar file operations to talk to a service in a separate process. Our example is **Sensor Actor**, a resource manager that publishes timer-driven samples at `/dev/sensor0`.

## Follow one read through the example

Open `apps/sensor_actor/src/sensor_actor.c` in the source checkout. This short excerpt shows where the program installs its own read callback after initializing the standard handler tables.

```c
iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs, _RESMGR_IO_NFUNCS, &io_funcs);
io_funcs.read = sensor_read;
```

The full program creates a dispatch handle with `dispatch_create()`, initializes the device attributes, and publishes the path with `resmgr_attach()`. Its dispatch loop waits in `dispatch_block()` and hands incoming work to `dispatch_handler()`. Here's what happens when the client reads:

1. The client opens `/dev/sensor0`, and the resource manager creates per-open state with a cursor. A new reader starts after the newest sample already in the ring.
2. On a read, `sensor_read()` checks the request, uses that cursor to copy whole sample records into the reply buffer, and reports the byte count with `_IO_SET_READ_NBYTES()`. `SETIOV()` describes the reply buffer.
3. If the ring has no new samples for this client, the read returns `EAGAIN`. The streaming client can wait for readiness using `poll()`. Returning end-of-file would tell the client that the stream ended.

Use `sensor_client` to read the binary sample records and get a JSON summary. The sensor waveform is synthetic. The sampler uses a QNX timer, and the client communicates with a real QNX resource-manager process.

## Build the server and client and boot their image

Run from the QNX Pilot repository root inside the licensed build environment. The SDK user needs write access to `apps/sensor_actor/` for the two executables and to the repository root for `build-sensor.ifs`. A writable checkout owned by that user works well.

```bash
make -C apps/sensor_actor qnx
mkifs images/sensor-actor.build build-sensor.ifs
qemu-system-x86_64 -accel tcg -cpu max -m 512M -kernel build-sensor.ifs \
  -display none -nic none -monitor none -serial stdio
```

The IFS starts a serial driver, waits for `/dev/ser1` and makes it the console. It starts the resource manager, waits for `/dev/sensor0`, and runs `sensor_client -n /dev/sensor0 -d 2 -j`. The client requests two seconds of guest time. The script then starts a shell. The standalone Sensor Actor image runs its client at boot. Pilot's interactive serial deployment in step 7 uses a separate image.

These are excerpts from E03's serial capture:

```observed
sensor-actor: attached /dev/sensor0 (clock period 1000000 ns, 2096020840 cycles/s)
sensor-actor: ready; read /dev/sensor0 with sensor_client
Starting the Sensor Actor client
```

The JSON line included these values:

| E03 field | Recorded value | What it counts |
| --- | --- | --- |
| `rate_hz` | 1,000 | Requested rate |
| `samples` | 608 | Samples produced by the server |
| `windows` | 6 | Completed windows |
| `missed_ticks` | 1,279 | Timer ticks counted as missed by the server |
| `stale_pulses` | 50 | Timer pulses the server identified as stale |
| `read_calls` | 18 | Client read calls recorded in the report |

The latency histogram bins add up to 608. A read can carry multiple samples, and the server is already sampling when the client opens the device. Compare each count against its own definition. The guest did not sustain the requested rate in this run. Check `experiments/e03-sensor-actor/serial.txt` for the full capture. Press **Ctrl-C** in the foreground QEMU terminal after you see the report and guest prompt.

::: checkpoint Checkpoint
Look for attachment to `/dev/sensor0`, a JSON report with positive `read_calls`, and a latency histogram whose bin counts add up to `samples`.
:::

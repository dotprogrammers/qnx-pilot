# E03. Sensor Actor on QNX 8.0

## Hypothesis

A standalone QNX x86_64 guest can publish a resource manager at `/dev/sensor0`, deliver timer-driven samples to a separate client and report missed ticks. A successful run requires device attachment, positive client read counts and a latency histogram accounting for every server sample.

## Method

On 14 December 2026 we used QNX SDP 8.0 GCC 12.2.0 on Linux x86_64 and QEMU 8.2.2 with TCG. Run these commands from the repository root with the SDP environment sourced.

```sh
make -C apps/sensor_actor qnx
mkifs images/sensor-actor.build build-sensor.ifs
qemu-system-x86_64 -accel tcg -cpu max -m 512M -kernel build-sensor.ifs \
  -display none -nic none -monitor none -serial stdio
```

The boot script starts the resource manager and runs `sensor_client -n /dev/sensor0 -d 2 -j`. The client requests two seconds of guest time. Stop the emulator after the report and shell prompt appear. The sensor waveform is synthetic. The QNX timer, resource manager, IPC, client and statistics execute in the guest.

## Decision

Accepted for functional operation. The [serial output](serial.txt) shows attachment to the device, 18 client reads and 608 server samples across six completed windows. The latency bins sum to 608. The requested 1,000 Hz rate was **not sustained**. The server counted 1,279 missed ticks and 50 stale pulses. Emulation and host workload influence these results. The run provides no hardware timing guarantee.

## Evidence

[Metrics](metrics.json) are extracted from the JSON line in the serial log. The sample count is cumulative for the server. The client begins observing after it opens the device. The text capture uses LF line endings. The executable and IFS remain on the licensed host.

# E05. Sensor Actor read and notification review

On 14 December 2026, QNX SDP 8.0 GCC 12.2.0 built both executables and the
short-read regression for x86_64. The standalone Multiboot IFS ran on QEMU
8.2.2 with TCG, one virtual CPU, 512 MiB, serial and no guest network.
Only this experiment's working directory and VM were used. The original
[E03 capture](../e03-sensor-actor/README.md) is unchanged.

The E05 boot image was built from a private copy of
[the normal buildfile](../../images/sensor-actor.build). It ran the
default two-second JSON client, then the same client with `-P`, and finally
[test_qnx_reads](../../apps/sensor_actor/tests/test_qnx_reads.c). The last
check opens its own handle, waits for samples to accumulate, verifies a
zero-byte read, then reads consecutive samples using a one-sample buffer.

| Client wait | Successful reads | Samples read | Client pulses received | Client jitter intervals | Server samples at report |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ionotify()` and `MsgReceivePulse()` | 11 | 466 | 5 | 465 | 501 |
| `poll()` | 21 | 852 | 0 | 851 | 1,502 |

Both client passes showed zero sequence gaps between the samples they
observed. The short reads returned sequences 1602 and 1603. Each server
histogram had one entry per processed sample. The server counts are
cumulative across both clients. The client pulse count measures pulses
received explicitly by the application. The `poll()` pass uses the resource
manager's notification path internally.

The requested timer rate was 1,000 Hz. The first report estimated 1,437 missed
ticks from gaps between service timestamps and counted 64 discarded timer
pulses. These measurements describe the emulated run. The missed-tick estimate
and the discarded-pulse count can overlap. The server's latency values measure
distance from its reconstructed monotonic schedule, and accumulated
lag can contribute to that distance. Client jitter uses the difference between
two consecutive sample `ClockCycles()` stamps minus the nominal period. It
measures sampled intervals rather than read syscall turnaround. The histogram
bin edges are exclusive. The first bin includes negative values and all
values below 1 μs. The last bin covers 10 ms and above.

The [guest serial capture](serial.txt) uses LF line endings and ends at the
guest prompt. The [metrics](metrics.json) are derived from its two JSON
records. Executables and the IFS remain in the isolated build directory.

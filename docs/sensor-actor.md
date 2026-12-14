# Sensor Actor — a QNX 8.0 real-time reference app

[Sensor Actor](../apps/sensor_actor/README.md) is a separate QNX resource manager for a synthetic sensor at `/dev/sensor0`. It uses kernel timer pulses, a requested 1 kHz sample rate and a client that can wait for a pulse or poll the device. The client uses `ClockCycles()` timestamps to measure interval jitter.

The app runs in its own x86_64 Multiboot IFS under QEMU TCG. The [original run](../experiments/e03-sensor-actor/README.md) used QNX SDP 8.0, `qcc -V gcc_ntox86_64`, `mkifs` and direct QEMU startup. The [follow-up run](../experiments/e05-sensor-actor/README.md) checked both client modes and consecutive one-sample reads after the reader implementation changed. Pilot's CLI and MCP demos use the separate ClockCycles probe.

## Architecture

```
            kernel timer (TimerCreate/TimerSettime, CLOCK_MONOTONIC, 1 ms)
                         │ pulse SENSOR_PULSE_TICK
                         ▼
   ┌────────────── sampling thread, SCHED_FIFO prio max-10 ───────────────┐
   │ ClockCycles() stamp · clock_gettime(CLOCK_MONOTONIC) stamp           │
   │ drain stale pulses · ADC conversion (simulated, optional nanospin)   │
   │ latency / jitter / histogram / missed ticks · threshold → actuator   │
   │ sensor_ring_push()  ──────────────────────────────┐                  │
   │ every 100 samples: MsgSendPulse(SENSOR_PULSE_WINDOW) ──┐              │
   └──────────────────────────────────────────────────────│──────────────┘
                                                           ▼
   ┌────────────── dispatch thread (dispatch_block/handler) ─────────────────────┐
   │ message_attach(): window pulse → iofunc_notify_trigger() → clients wake     │
   │ resmgr_attach("/dev/sensor0"): open/read/io_msg/ionotify/close handlers     │
   └──────────────────────────────────────────────────────────────────────────────┘
            ▲ read() / MsgSend(_IO_MSG) / ionotify()      │ pulse SENSOR_PULSE_CLIENT
            │                                            ▼
   ┌────────────── sensor_client ───────────────────────────────────────────────┐
   │ MsgRegisterEvent + ionotify(POLLARM) · MsgReceivePulse · read() · histogram │
   └──────────────────────────────────────────────────────────────────────────────┘
```

The sampling thread publishes records to a ring and statistics through a triple buffer. The dispatch thread reads snapshots and maintains a cursor for each open handle. Each reader can detect samples it missed when the producer wraps around the ring.

## QNX-specific technologies used

### Resource manager (`src/sensor_actor.c`)

| Call | Purpose | QNX 8.0 reference page |
|---|---|---|
| `dispatch_create()`, `dispatch_context_alloc()`, `dispatch_block()`, `dispatch_handler()` | dispatch framework and the receive loop of the server thread | `com.qnx.doc.neutrino.lib_ref/topic/d/dispatch_create.html`, `dispatch_block.html`, `dispatch_handler.html` |
| `resmgr_attach(dpp, &attr, "/dev/sensor0", _FTYPE_ANY, 0, &connect_funcs, &io_funcs, &app)` | publishes the path in the pathname space (visible in `/proc/mount`) | `topic/r/resmgr_attach.html` |
| `resmgr_detach(dpp, id, _RESMGR_DETACH_PATHNAME)` | removes the name on shutdown | `topic/r/resmgr_detach.html` |
| `resmgr_attr_t{ .nparts_max, .msg_max_size }` | receive buffer sizing | `resmgr_attach.html` ("resmgr_attr_t structure") |
| `iofunc_func_init(_RESMGR_CONNECT_NFUNCS, …, _RESMGR_IO_NFUNCS, …)` then `io_funcs.read/notify/msg/close_ocb` | POSIX-layer defaults with four overrides | `topic/i/iofunc_func_init.html`, `topic/r/resmgr_io_funcs_t.html` |
| `iofunc_attr_init(&attr, S_IFNAM \| 0666, NULL, NULL)` | **8.0 signature** `(attr, mode, dattr, client_info)` — older releases took `(attr, mode, uid, gid)` | `topic/i/iofunc_attr_init.html` |
| `iofunc_mount_t` / `iofunc_funcs_t{ _IOFUNC_NFUNCS, ocb_calloc, ocb_free }` + `attr.mount` | per-client extended OCB (read cursor, staging buffer) allocated by the library on `open()` | `topic/i/iofunc_mount_t.html`, `topic/i/iofunc_ocb_calloc.html` |
| `_IO_MSG` user-defined messages: `io_msg_t{type, combine_len, mgrid, subtype}` + `MsgSend()` from the client | `SENSOR_MSG_GET_INFO`, `SET_CONFIG`, `RESET_STATS`, `ACTUATE` | Getting Started → Writing a Resource Manager → "User-defined message I/O function handler" (`s1_resmgr_io_msg.html`) |
| `iofunc_read_verify(ctp, msg, &ocb, &nonblock)` | **8.0 signature** (4 arguments) | `topic/i/iofunc_read_verify.html` |
| `_IO_SET_READ_NBYTES(ctp, n)`, `SETIOV(ctp->iov, …)`, `_RESMGR_NPARTS(1)` | returning samples in the `read()` reply | `topic/r/resmgr_context_t.html` ("status", "iov"), `topic/s/SETIOV.html` |
| `iofunc_notify()`, `iofunc_notify_trigger()`, `iofunc_notify_remove()`, `IOFUNC_NOTIFY_INPUT` | `poll()` / `select()` / `ionotify()` support: clients arm an event, the server triggers them when a window of samples is ready | `topic/i/iofunc_notify.html`, `iofunc_notify_trigger.html`, `iofunc_notify_remove.html` |
| `iofunc_close_ocb_default(ctp, reserved, ocb)` | default close, releases the OCB through `ocb_free` | `topic/i/iofunc_close_ocb_default.html` |
| `message_attach(dpp, &attr, SENSOR_PULSE_WINDOW, SENSOR_PULSE_WINDOW, handler, &app)` and `message_connect(dpp, _NTO_SIDE_CHANNEL)` | the sampling thread wakes the dispatch thread with a pulse; `message_connect` gives it the connection | `topic/m/message_attach.html`, `message_connect.html` |

### Timer-driven sampling loop (`src/sensor_rtic.c`, `src/qnx/sensor_platform_qnx.c`)

| Call | Purpose | QNX 8.0 reference page |
|---|---|---|
| `ChannelCreate(0)` + `ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC)` | private channel for the timer pulses and a side-channel connection for the `sigevent` | `topic/c/channelcreate.html`, `connectattach.html` |
| `SIGEV_PULSE_INIT(&ev, coid, prio, SENSOR_PULSE_TICK, 0)` | the event delivered by the timer | `topic/s/sigevent.html` ("SIGEV_PULSE_INIT") |
| `TimerCreate(CLOCK_MONOTONIC, &ev)` | kernel timer bound to the pulse | `topic/t/timercreate.html` |
| `TimerSettime(id, TIMER_ABSTIME, &{ nsec = start, interval_nsec = 1 ms }, NULL)` | first expiry at an absolute time, then re-armed by the kernel from the expiry time — the loop does not drift | `topic/t/timersettime.html` |
| `MsgReceivePulse(chid, &pulse, sizeof pulse, NULL)` | the thread sleeps here (RECEIVE-blocked) until the next period | `topic/m/msgreceivepulse.html` |
| `TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, NULL, NULL)` + `MsgReceivePulse()` | non-blocking drain of pulses that queued while the thread was late (identical pulses are compressed by the kernel, see `msgsendpulse.html` "compress identical pulses") | `topic/t/timertimeout.html` |
| `ClockCycles()` and `SYSPAGE_ENTRY(qtime)->cycles_per_sec` | cycle-counter stamps for the work done inside a tick and the client-side inter-arrival jitter | `topic/c/clockcycles.html` |
| `ClockPeriod(CLOCK_MONOTONIC, NULL, &cp, 0)` | reads the clock period for the report. **8.0 change:** the period is read-only — `new` must be `NULL` or the call fails with `ENOTSUP` because the microkernel is tickless | `topic/c/clockperiod.html` |
| `clock_gettime(CLOCK_MONOTONIC)` | kernel-clock stamp used for the wake-up latency against the ideal grid | `ClockTime.html` / POSIX |
| `nanospin_ns()` | optional busy-wait that models the ADC conversion time (`-c` option) | `topic/n/nanospin_ns.html` |
| `pthread_setschedparam(…, SCHED_FIFO, …)`, `sched_get_priority_max(SCHED_FIFO)`, `mlockall(MCL_CURRENT \| MCL_FUTURE)` | request fixed-priority scheduling and memory locking | POSIX, QNX scheduling |
| `ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(1 << cpu))` | pins the sampling thread to one CPU (`-a cpu`); the busy load threads started with `-l` are pinned to the remaining CPUs, so the loop keeps its processor under load | `topic/t/threadctl.html` ("_NTO_TCTL_RUNMASK") |
| `sysconf(_SC_NPROCESSORS_CONF)` | processor count of the target (from the system page) | POSIX, QNX system page |

The server compares the monotonic service timestamp with its reconstructed schedule. Accumulated lag can affect this latency. It estimates missed ticks from gaps between service timestamps and separately counts discarded timer pulses. The two counts can overlap. Client jitter is the difference between consecutive sample timestamps minus the nominal period. A successful read can contain several samples.

### Logging (`src/qnx/sensor_platform_qnx.c`)

| Call | Purpose | QNX 8.0 reference page |
|---|---|---|
| `slog2_register(&cfg, &hbuf, 0)` with `slog2_buffer_set_config_t{ .buffer_set_name = "sensor_actor", .buffer_config[0].buffer_name = "sensor", .num_pages = 4 }` | buffer set readable with `slog2info -w sensor_actor` | `topic/s/slog2_register.html` |
| `slog2c(hbuf, code, severity, text)` | **8.0 signature** takes the string as a fourth argument (older releases logged a 32-bit value) | `topic/s/slog2c.html` |

Linked with `-lslog2` and `-lm`.

### Client (`src/sensor_client.c`)

| Call | Purpose | QNX 8.0 reference page |
|---|---|---|
| `open("/dev/sensor0", O_RDONLY)` | connect message → the resource manager allocates the OCB | Writing a Resource Manager |
| `MsgSend(fd, &msg, sizeof msg, &info, sizeof info)` with an `_IO_MSG` header | synchronous request/reply carrying a `sensor_info_t` | `topic/m/msgsend.html` |
| `SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, SENSOR_PULSE_CLIENT, 0)` and `MsgRegisterEvent(&ev, fd)` | **8.0 requirement:** an event that another process delivers must be registered against a connection to that process | `topic/m/msgregisterevent.html`, `msgdeliverevent.html` |
| `ionotify(fd, _NOTIFY_ACTION_POLLARM, _NOTIFY_COND_INPUT, &ev)` | arm the pulse; returns the condition immediately if input is already available | `topic/i/ionotify.html` |
| `ChannelCreate(0)`, `ConnectAttach(…, _NTO_SIDE_CHANNEL, …)`, `MsgReceivePulse()` | the client's own channel receives the wake-up pulse | `channelcreate.html`, `msgreceivepulse.html` |
| `poll()` (`-P`) | the same `io_notify` handler also serves `poll()`/`select()` | `topic/p/poll.html` |
| `read(fd, …)` | copies `sensor_sample_t` records; never blocks (`EAGAIN` when nothing new) | — |

## Wire format

```c
typedef struct sensor_sample {       /* 24 bytes, returned by read() */
    uint64_t seq;                    /* 1-based, assigned by the sampling thread */
    uint64_t cycles;                 /* ClockCycles() stamp of the tick */
    int32_t  value;                  /* simulated ADC counts */
    uint32_t flags;                  /* SENSOR_SAMPLE_THRESHOLD | SENSOR_SAMPLE_WINDOW_END */
} sensor_sample_t;

typedef struct sensor_msg {          /* MsgSend() request after io_msg_t */
    io_msg_t hdr;                    /* type=_IO_MSG, mgrid=0x5345, subtype=SENSOR_MSG_* */
    union { sensor_config_t cfg; sensor_actuate_t act; } u;
} sensor_msg_t;
```

The reply is a `sensor_info_t` (`include/sensor_actor.h`): configuration,
`cycles_per_sec`, clock period, sample/window/missed counters, min/mean/max/stddev
of wake-up latency and period jitter, the 14-bin latency histogram (edges
1 µs … 10 ms, log scale), actor statistics and the sampling priority.
`sensor_client -j` prints a Sensor Actor JSON report. Pilot's `latency` tool consumes the separate ClockCycles probe format.

## Building and running

### QNX target (QNX SDP 8.0)

```sh
# on a host with the SDP installed and its environment sourced (qnxsdp-env.sh)
make -C apps/sensor_actor qnx                    # qcc -V gcc_ntox86_64 -> sensor_actor, sensor_client
mkifs -vv images/sensor-actor.build images/sensor-actor.ifs
qemu-system-x86_64 -accel tcg -cpu max -m 512M -kernel images/sensor-actor.ifs -nographic -monitor none
# in the guest:
sensor_client -n /dev/sensor0 -d 5          # text report with two histograms
sensor_client -n /dev/sensor0 -d 5 -j       # Sensor Actor JSON for scripts
sensor_client -n /dev/sensor0 -d 5 -p 40    # request a priority change before measuring
sensor_client -n /dev/sensor0 -d 5 -r 1000 -w 100 -t 900   # rate, window, threshold
sensor_client -n /dev/sensor0 -d 5 -a 500   # write 500 to the actuator after streaming
sensor_client -n /dev/sensor0 -d 5 -P       # wait with poll() instead of ionotify() + pulses
slog2info -w sensor_actor                   # the actor's log buffer
```

`sensor_client` accepts exactly: `-n path` (`/dev/sensor0`), `-d seconds` (5),
`-r rate_hz`, `-w window`, `-t threshold`, `-p priority`, `-a actuator_value`,
`-P` (poll) and `-j` (JSON). `sensor_actor` options: `-n path` (`/dev/sensor0`), `-r rate_hz` (100–10000,
default 1000), `-w window` (default 100 samples), `-t threshold` (default 900),
`-p priority` (default `sched_get_priority_max(SCHED_FIFO) - 10`), `-a cpu`
(pin the sampling thread to one CPU; load threads use the other CPUs), `-c us`
(simulated conversion time), `-l N` (busy-loop threads at low priority to create
load), `-T seconds` (exit after N seconds), `-s seed`.

The image runs `sensor_client -n /dev/sensor0 -d 2 -j` before opening its shell. To study the effect of competing work, change the server startup command in a separate buildfile to `sensor_actor -l 3 -a 0 &` and rebuild the image. Compare the observed data with an unloaded run on the same target. The 1,000 Hz setting specifies the requested rate. Timing guarantees require independent measurements on the intended hardware.

### Host tests (macOS or Linux, no SDP needed)

```sh
make -C apps/sensor_actor test
```

* `tests/test_core` — histogram bins, deterministic simulated sensor, sample
  ring (wrap-around, lagging reader, restart), per-tick statistics (latency,
  jitter, missed ticks, window, actor), triple-buffer snapshot, `sensor_info_t`.
* `tests/test_loop` — runs the real `sensor_rt_main()` loop at 1 kHz and 2 kHz
  on the POSIX stand-in (`host_stub/sensor_platform_host.c`: pipes for
  channels/pulses, a `nanosleep` thread for the timer, `clock_gettime` for
  `ClockCycles`) and checks sample counts, window pulses, ordering and the
  stop path.
* `make host` additionally compiles `sensor_actor.c` and `sensor_client.c`
  against the stub headers in `host_stub/include/` and links them with
  `host_stub/qnx_shim.c` (`ENOSYS` placeholders) so that the QNX sources stay
  warning-free (`-Wall -Wextra -Werror`) between SDP builds.

Result on 2026-12-14 (Apple clang 21, macOS 26): `test_core: all checks passed`,
`test_loop: all checks passed` in six consecutive runs (500 samples at 1 kHz
with 4–5 window pulses, 0 missed ticks on an idle host; also clean under
AddressSanitizer/UndefinedBehaviorSanitizer). The host stand-in is not a
real-time kernel, so the integration test asserts logic (counts, ordering,
window pulses, missed-tick accounting, stop path), not latency.

## Evidence of QNX use (for the Devpost description)

| File | QNX 8.0 content |
|---|---|
| `apps/sensor_actor/src/sensor_actor.c` | resource manager: `resmgr_attach()`, `dispatch_block()`/`dispatch_handler()` loop, `iofunc_*` POSIX layer, `_IO_MSG` handler, `message_attach()`, `iofunc_notify_trigger()` |
| `apps/sensor_actor/src/qnx/sensor_platform_qnx.c` | `ChannelCreate`, `ConnectAttach`, `TimerCreate`, `TimerSettime`, `TimerTimeout`, `MsgReceivePulse`, `MsgSendPulse`, `ClockCycles`, `SYSPAGE_ENTRY(qtime)`, `ClockPeriod`, `nanospin_ns`, `ThreadCtl(_NTO_TCTL_RUNMASK)`, `slog2_register`, `slog2c` |
| `apps/sensor_actor/src/sensor_client.c` | `MsgSend` with `_IO_MSG`, `MsgRegisterEvent`, `ionotify`, `SIGEV_PULSE_INIT`, `MsgReceivePulse`, `poll()` |
| `apps/sensor_actor/include/sensor_actor.h` | wire protocol of the `_IO_MSG` requests and the `sensor_sample_t` records |
| `apps/sensor_actor/Makefile` | `qcc -V gcc_ntox86_64` build |
| `images/sensor-actor.build` | `mkifs` boot file: `startup-x86`, `procnto-smp-instr`, `slogger2`, the app in the image; boot-script internal commands (`display_msg`, `reopen`, `waitfor`) per QNX SDP 8.0 *Building Embedded Systems*, [buildfiles/nto_script.html](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html) |
| Output in the demo | `sensor_client -j` JSON with `cycles_per_sec`, `clock_period_ns`, the latency histogram and `rt_priority` |

## QNX build verification

On 14 December 2026 both executables compiled with QNX SDP 8.0 GCC 12.2.0, `-Wall -Wextra -Werror` and the x86_64 target. The standalone Multiboot image started the resource manager and attached `/dev/sensor0` under QEMU TCG. Use a separate run on hardware to evaluate scheduling guarantees.

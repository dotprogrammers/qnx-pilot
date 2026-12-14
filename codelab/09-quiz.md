---
step: 9
title: "Check yourself and choose a next experiment"
minutes: 5
requires_toolchain: false
---

# 9. Check yourself and choose a next experiment

### Which compiler configuration produced the E01 executable?

::: details Show answer
`gcc_ntox86_64`, selected with `qcc -Vgcc_ntox86_64`. The build log shows the target interpreter, and the guest itself supplies the runtime OS and release. See [step 3](#step-3).
:::

### What did QEMU load in the standalone boot?

::: details Show answer
It loaded the Multiboot `hello.ifs` through `-kernel`. The IFS contains startup code, the kernel, the boot script, the executable and its runtime libraries. See [step 4](#step-4).
:::

### Where does a read on /dev/sensor0 go?

::: details Show answer
QNX routes the request to the user-space resource manager that registered the pathname. Its read handler uses a per-client cursor to select complete records from the server's ring. See [step 5](#step-5).
:::

### What was the independent E02 latency call measuring?

::: details Show answer
It measured absolute error in wake-up intervals relative to 1,000 µs. The p99 of 7,885.466 µs is the 99th value in that run's sorted list of 100 errors. Treat it as one QEMU TCG observation. See [step 6](#step-6).
:::

### When can Pilot deploy to the standalone guest?

::: details Show answer
Once boot reports both `serial_marker_seen` and `serial_ready`. Pilot uses SSH to reach Linux and the QEMU serial socket to reach this guest. See [step 7](#step-7).
:::

### Which tools read the system log and collect a kernel trace?

::: details Show answer
`qnx_slog2` reads recent `slog2info` lines and `qnx_trace` collects a bounded kernel-event trace. Those operations use a configured guest SSH path. See [step 7](#step-7).
:::

## Where to go next

- Add a second line to the hello program, rebuild and check its appearance in a fresh serial log. Then use the QNX documentation to explore available compiler variants or image attributes. [qcc reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html) · [mkifs reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html)
- Trace the Sensor Actor client's next call after opening the device. Compare its per-client cursor with the server's cumulative sample count. [resmgr_attach reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/r/resmgr_attach.html)
- Repeat the interval experiment at a different requested period. Compare the histogram counts and p99 over several trials with the same emulator configuration and workload. When you move to hardware, use that target's board support and compare runs with controlled load. [ClockCycles reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/c/clockcycles.html)
- Try system logging or tracing on a guest configured for SSH. The QNX Pilot source README explains that setup and its prerequisites. [QNX 8.0 documentation](https://www.qnx.com/developers/docs/8.0/) · [Quick Start image guide](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html)

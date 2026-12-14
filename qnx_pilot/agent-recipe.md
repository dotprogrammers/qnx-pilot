# Agent recipe · From checkout to a booted QNX 8.0 app

Run from the repository checkout. Connect a dedicated QNX Pilot MCP instance using the `ssh` backend and the provisioned build host. Use the [client setup and build host configuration](README.md) to give the agent access to the same checkout. The recipe builds the bundled ClockCycles app into a Multiboot IFS, boots it in x86-64 QEMU, and verifies its result through the serial console.

[E04](../experiments/e04-live-mcp/transcript.md) records these eight calls in order. Give the MCP client enough time for serial transfer. The 13,976-byte deployment took about 110 seconds in that run. Allow at least three minutes for an individual tool response on a comparable host. Set a longer limit for slower emulators.

## Copy into your AI coding agent

> Take this checkout from source to a verified QNX 8.0 app running in x86-64 QEMU. Use the QNX Pilot MCP tools below for each step. Start with `qnx_doctor {}`. Confirm `backend: "ssh"`, `simulated: false`, `dry_run: false` and `data.ready: true`. If a check fails, show the evidence path and the missing prerequisite, then stop.
>
> Call `qnx_build` with `{"sources":["qnx_pilot/examples/clockcycles_probe.c"],"output":"build/clockcycles-probe"}`. Link the compiler receipt and report the observed compiler command and version.
>
> Call `qnx_mkifs` with `{"buildfile":"qnx_pilot/examples/minimal-x86_64.build","output":"build/minimal.ifs"}`. Link the IFS receipt and report its artifact path.
>
> Call `qnx_boot` with `{"ifs":"build/minimal.ifs","guest_ssh":"off","wait":60,"serial_marker":"QNX_PILOT_CONSOLE_READY"}`. Confirm `serial_ready: true` and locate the `QNX_PILOT_LATENCY` JSON line in the serial snapshot. If the console is pending, repeat `qnx_boot` with the same arguments. If it remains pending, report the serial tail and evidence paths.
>
> Call `qnx_deploy {"artifact":"build/clockcycles-probe"}` and then `qnx_run {"name":"clockcycles-probe","args":["100","1000"],"timeout":60}`. Confirm the receipts show `guest_channel: "serial"` and the run output contains its own `QNX_PILOT_LATENCY` record. Use that result to show that the agent transferred and executed the program.
>
> Verify the deployed program returned `exit_code: 0`. For a separate timing run, call `qnx_latency {"name":"clockcycles-probe","samples":100,"period_us":1000,"timeout":60}`. Check the histogram totals 100. Report the compiler target, IFS path, receipt paths and the latency call's p50, p90 and p99 absolute interval errors in microseconds. Keep the boot probe, the deployed run and this measurement separate. Describe these as observations under emulation.
>
> After boot, always call `qnx_stop {}` for the VM you started, including on failure. Verify `stopped: true`. On error, report the last successful step and failed receipt. Keep credentials, machine names and private paths out of public excerpts.

## Rehearse before the SDP is available

> Connect a separate MCP instance using `sim`. Follow the same build, IFS and boot steps and confirm the receipts show `simulated: true`. Label the entire transcript as a rehearsal. Then use CLI `--backend ssh --dry-run` to inspect the host commands for any approval or debugging review.

## Optional guest SSH experiments

The verified serial workflow above runs with guest networking disabled. To try additional tools, see the [build host guide](../docs/toolchain.md) and prepare a separate SSH-enabled image. Stop the previous VM before switching. For a Quick Start disk, supply `image`, `image_format` and its matching `ifs` as required. For an SSH-enabled standalone IFS, supply `ifs` and `guest_ssh: "on"`.

Check for authenticated guest SSH before calling `qnx_slog2 {"lines":20}` or `qnx_trace {"seconds":2,"output":"build/qnx.kev"}`. A serial-ready marker alone cannot confirm guest SSH. Report each outcome from its own receipt and stop the managed VM when finished.

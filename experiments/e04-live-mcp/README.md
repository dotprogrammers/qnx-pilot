# E04. Live MCP stdio on QNX 8.0

## Hypothesis

A single MCP stdio session using Pilot's SSH backend can build an x86-64 QNX 8.0 program, boot its Multiboot IFS in QEMU TCG with guest networking disabled, transfer and run the executable over serial, collect a separate timing measurement and stop the VM.

## Method

Run the [agent recipe](../../qnx_pilot/agent-recipe.md) against the configured Linux build host. Use `python3.11 -m qnx_pilot --backend ssh mcp` from the checkout. The [transcript](transcript.md) gives the exact MCP calls, including `guest_ssh: "off"`, a 60-second boot wait, and a 60-second guest timeout for execution and latency. The target uses two virtual CPUs under TCG.

Success requires a fresh standalone boot with the serial-ready marker, a checksum-gated transfer, exit zero from the deployed binary, a separate histogram containing 100 observations, and an observed stop. The probe embedded in the IFS runs during boot. Its output is separate from the output of the transferred program and the later `qnx_latency` call.

## Evidence

- [Sanitized tool-call transcript](transcript.md) from the recorded MCP session.
- [Validated evidence](evidence.json) with observed tool versions, serial startup markers, output from all three probe invocations and SHA-256 digests linking each extract to its private receipt.
- [Numeric metrics](metrics.json) with elapsed times and the separate latency measurement.

To audit the extracts locally, pass the original private wire capture and the recorded `pilot_source_tree` value to `collect.py`. It checks the real MCP initialization and replies against the private receipts, validates the QNX serial results and builds the public files from an allowlist. Usernames, host addresses, credentials, SDK binaries and raw SSH commands stay outside the archive.

## Recording replay

From the repository root, run:

```sh
python3.11 experiments/e04-live-mcp/replay.py
```

The replay reads the sanitized evidence locally. The recording label appears on every call, and each card shows the original response time. The default playback takes about 24 seconds. Use `--speed 0.8` for more reading time or `--no-wait` for a quick review.

## Decision

Accepted on 14 December 2026. The recorded MCP session reached a fresh serial console in 17.545 seconds, transferred 13,976 bytes through the checksum gate, ran the deployed probe with exit status zero, validated all 100 samples in the separate latency call, and stopped the managed VM. The separate measurement reported p50 995.814 µs, p90 2,731.764 µs, and p99 8,425.201 µs of absolute wake-up interval error against the requested 1,000 µs period. These numbers characterize this emulated run.

## Reliability and recording limits

Serial deploy took 109.810 seconds. The eight tool calls took 210.743 seconds in aggregate. Keep the replay label and actual times visible when compressing waits. The run and latency response times include transport and serial protocol overhead.

The SSH preflight returned status 76 during doctor, deploy, run and latency, as expected with guest networking disabled. The serial operations completed successfully and the VM stopped in 5.182 seconds. [Transport statuses and call timings](evidence.json)

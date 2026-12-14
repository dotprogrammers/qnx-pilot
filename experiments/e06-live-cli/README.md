# E06. Live CLI result from a deployed QNX 8.0 probe

## Hypothesis

A fresh QNX 8.0 x86-64 guest booted with networking disabled can run a checksum-verified serial deployment. The actual CLI invocation and response can be recorded without revealing the build host or other private details.

## Method

Pilot checked that no managed VM was active. It then built the probe and the standalone IFS in a dedicated build-host workspace, booted a fresh network-off guest, and deployed the executable over serial. The live filter ran this exact command:

```sh
python3.11 -m qnx_pilot --backend ssh run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60
```

The filter showed the command before invoking it and printed the verified values as soon as the CLI returned. An isolated PTY recorded when those bytes arrived using a monotonic clock. SSH details, original receipts and licensed files stayed private. Teardown ran in a finally block scoped to the dedicated VM.

## Evidence

- [Timed terminal capture](live.cast) in asciicast v2 format for local editing. Event offsets are seconds from PTY start and retain the original waiting interval.
- [Readable terminal transcript](transcript.txt) and [verified values, timestamps and hashes](evidence.json).
- [Numeric results](metrics.json) for the captured run and setup.
- [Receipt and timing verifier](verify.py). Run locally with the private receipts present. It hashes the recordings, reconstructs the visible text from PTY events and compares the result with the live receipt.

For a fresh reproduction, set `QNX_PILOT_HOST` and `QNX_PILOT_CONTAINER` to the authorized configuration, then run `python3.11 experiments/e06-live-cli/capture.py --output NEW_DIRECTORY` from the checkout. The capture script creates a new isolated VM workspace and rejects an already-active Pilot VM.

## Decision

Accepted on 14 December 2026. The checksum gate accepted 13,976 bytes. The captured CLI invocation returned in 19.209 seconds, reported QNX 8.0.0 over serial, and returned guest exit status zero. The isolated PTY recorded the command and result with their original timing. Six private receipts matched, and the stop receipt confirmed teardown of the dedicated VM.

The 100 measurements describe absolute wake-up interval error against a requested 1,000 µs period under QEMU TCG. Median error was 996.782 µs and p99 was 8,265.128 µs. The maximum was 158,785.470 µs, so the broad spread matters when interpreting the run. The 109.244-second serial deployment happened before the recorded take. The 19.209-second CLI interval includes host and serial transport time.

# E02. Can an agent deploy a program without guest networking?

## Hypothesis

Pilot can build an x86_64 executable, boot a standalone Multiboot image and deliver the executable to a running QNX 8.0 guest through its serial port. Success requires a matching file checksum, exit status zero from the deployed copy, and a valid 100-sample histogram.

## Method

Run the [build and run commands](../../README.md#build-and-run-on-qnx-80) in order on a Linux x86_64 build host using the SSH backend. The target is QEMU TCG with two virtual CPUs. The compiler is QNX SDP 8.0 gcc_ntox86_64 12.2.0. The guest has no virtual network interface. The serial helper checks the guest release, writes a temporary file, compares its checksum with the host copy, then moves it to the deployment directory.

The IFS contains a startup copy of the probe. Its first line of timing output is a boot diagnostic. The separate `run` and `latency` commands execute the transferred copy in `/tmp/qnx-pilot`. Each invocation samples the absolute difference between consecutive wake-up intervals and the requested 1,000 µs period. Results vary with host load and emulator scheduling.

To regenerate the public extracts, run `python3.11 experiments/e02-pilot-serial/collect.py` with the six JSON receipt paths for build, mkifs, boot, deploy, run and latency in that order. The collector rejects simulation, dry runs, failures, a reused VM, an unexpected guest and malformed probe statistics. Review the output for any private details before sharing.

## Evidence

[Steps and receipt digests](steps.json) · [Serial startup](serial.txt) · [Deployed program output](run.txt) · [Independent latency call](latency.json) · [Metrics](metrics.json)

Full SSH commands, host details and licensed images stay outside the source archive.

## Decision

Accepted on 14 December 2026. The console reached the ready marker, the transfer passed checksum verification and the deployed program exited with status zero. The independent latency call recorded 100 samples with median absolute interval error 996.673 µs and p99 7,885.466 µs. The histogram accounts for all 100 observations. This is evidence of the measurement workflow under emulation. The large errors make this run unsuitable for claiming a 1 kHz real-time guarantee.

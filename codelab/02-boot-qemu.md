---
step: 2
title: "Boot a known-good QNX image in QEMU"
minutes: 10
requires_toolchain: true
---

# 2. Boot a known-good QNX image in QEMU

Start with a one-command smoke test. It compiles a supplied hello program, packages the kernel and program in an **image filesystem (IFS)**, then hands the standalone Multiboot image to QEMU. You'll build the same image by hand in steps 3 and 4.

## Check QEMU and the host utilities

On Ubuntu 24.04, these packages supply the emulator and the tools used by the exercises. Run the install command on the host or in the toolchain image if the tools are missing.

```bash
sudo apt-get update
sudo apt-get install -y qemu-system-x86 make file python3 util-linux
qemu-system-x86_64 --version
```

The E01 QEMU version was 8.2.2. `qemu-system-x86_64` is the full-system emulator. `-accel tcg` selects software CPU emulation, and `-kernel` loads a Multiboot-capable IFS directly. The examples disable graphical output and guest networking. They send the first emulated serial port to a file or terminal, so you can see the same output in a desktop shell or over SSH.

## Run E01 from a fresh output directory

In the build environment, run the following from the QNX Pilot repository root. Set `QNX_SDP_DIR` as in step 1. The smoke helper sources the SDP itself. Use a new directory so the helper writes fresh evidence without replacing the committed experiment logs.

```bash
e01_dir=$(mktemp -d)
QNX_KEEP_SMOKE_IFS=1 bash infra/smoke-hello.sh "$e01_dir"
cat "$e01_dir/metrics.json"
```

E01 recorded this serial marker from the program inside the guest.

```expected
QNX_PILOT_HELLO sysname=QNX release=8.0.0 arch=x86_64 machine=x86pc build=2026/10/30-09:10:05EDT
```

Its `metrics.json` recorded `hello_marker_observed: 1`, `boot_to_hello_ms: 2322` and `ifs_bytes: 2265156`. Your elapsed time, image size and kernel build can differ. The helper stops QEMU after the marker and saves the build listing, emulator log and guest serial stream under `"$e01_dir/logs"`. The standalone `hello.ifs` stays in that scratch directory.

An IFS can contain only what a task needs. This one runs the hello program and produces no interactive prompt. The optional [QNX Quick Start Target Image](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html) supplies a different, disk-backed guest. Keep its launch and login instructions separate from these standalone images.

::: checkpoint Checkpoint
You saw `QNX_PILOT_HELLO` with QNX release 8.0.x and `arch=x86_64`. The published reference log is `experiments/e01-hello-qemu/logs/serial.txt` in the source checkout.
:::

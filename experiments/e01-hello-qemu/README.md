# E01. QNX 8.0 x86-64 hello on QEMU

## Hypothesis

QNX SDP 8.0 on the x86-64 build host can cross-compile a C program, package it in a Multiboot IFS, and boot it in headless QEMU with software CPU emulation.

## Method

Run [the hello smoke test](../../infra/smoke-hello.sh) as the QNX toolchain user after the owner installs the SDP. It compiles with `qcc -Vgcc_ntox86_64`, runs `mkifs`, boots the result with QEMU TCG, and requires a serial line from the compiled program identifying QNX 8.0 and x86_64. See [toolchain setup](../../docs/toolchain.md).

The run produces `logs/build.txt`, `logs/qemu.txt`, `logs/serial.txt`, and `logs/versions.txt`. The versions file records the QNX compiler, the QEMU version, and the kernel release and build timestamp reported by the guest. A passing run writes `metrics.json` with boot-to-hello milliseconds, IFS bytes, and a numeric marker check. The host watcher keeps `hello.ifs` on the build host for subsequent runs. The image contains licensed QNX binaries and is excluded from Git.

## Decision

Passed on 14 December 2026. The [serial log](logs/serial.txt) identifies QNX 8.0.0 on x86_64 with kernel build `2026/10/30-09:10:05EDT`. The [compiler and emulator record](logs/versions.txt) shows gcc_ntox86_64 12.2.0 and QEMU 8.2.2, Ubuntu package `1:8.2.2+ds-0ubuntu1.20`. The [build log](logs/build.txt) lists the embedded program and runtime libraries.

The [single measured run](metrics.json) took 2,322 ms from launching QEMU to observing the hello line. The Multiboot image was 2,265,156 bytes. The test ends QEMU after the marker, which accounts for the termination line in [the emulator log](logs/qemu.txt). This test establishes guest execution under TCG. It does not measure hardware boot time, guest SSH or timing guarantees.

The checked-in text logs use LF line endings and omit trailing whitespace. Original logs remain on the build host.

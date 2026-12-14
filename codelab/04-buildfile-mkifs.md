---
step: 4
title: "Build and boot your own Multiboot IFS"
minutes: 15
requires_toolchain: true
---

# 4. Build and boot your own Multiboot IFS

A buildfile describes how to start the kernel, what files to include, and what commands the guest should run at boot. Recreate the verified E01 buildfile in the same directory as `hello`. The smoke helper supplies an absolute program path. Here the buildfile uses `./hello`, so run `mkifs` from this directory.

```bash
cd "$HOME/qnx-codelab/hello"
cat > hello.build <<'BUILD'
[virtual=x86_64,multiboot] boot = {
    startup-x86 -D8250
    procnto-smp-instr
}
[+script] init = {
    procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2
    /proc/boot/hello
}
ldqnx-64.so.2
[autoso=add]
hello=./hello
BUILD
mkifs -v hello.build hello.ifs
```

Read the buildfile from top to bottom. The `virtual` attribute selects x86_64 Multiboot, `startup-x86 -D8250` enables early serial output, and `procnto-smp-instr` is the instrumented QNX kernel and process manager. `[+script] init` marks the startup script. It exposes the loader at the path embedded in the executable and then runs the program. The final lines place the loader and executable in the image. `[autoso=add]` has `mkifs` bring in shared libraries needed by subsequent entries.

In the E01 listing, `mkifs` included these entries, among others. `[A]` marks the automatically included libraries.

```expected
             proc/boot/init
             proc/boot/procnto-smp-instr
             proc/boot/ldqnx-64.so.2
             proc/boot/hello
[A]          proc/boot/libc.so.6
[A]          proc/boot/libgcc_s.so.1
```

Boot the result directly. This uses E01's QEMU flags with terminal output in place of the helper's serial log file.

```bash
qemu-system-x86_64 -accel tcg -cpu max -smp 1 -m 256M \
  -display none -monitor none -nic none -no-reboot \
  -kernel hello.ifs -serial stdio
```

```expected
QNX_PILOT_HELLO sysname=QNX release=8.0.0 arch=x86_64 machine=x86pc build=2026/10/30-09:10:05EDT
```

After the marker, press **Ctrl-C** to stop this foreground QEMU process. Its console is `-serial stdio` with the monitor disabled. The image runs the script once and leaves no guest shell. E01's 2,322 ms was measured by the smoke helper from QEMU launch until it observed the line. It includes the helper's polling interval and belongs to that single emulated run.

::: checkpoint Checkpoint
You've built a bootable IFS from your own `hello.c`, and its output identifies QNX 8.0 and x86_64. Keep the built IFS on your licensed build machine.
:::

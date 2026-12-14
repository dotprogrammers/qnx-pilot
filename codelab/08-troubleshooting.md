---
step: 8
title: "Troubleshoot your build, serial console and evidence"
minutes: 8
requires_toolchain: false
---

# 8. Troubleshoot your build, serial console and evidence

## The build tools are missing

- **`qcc: command not found`.** Source `"$QNX_SDP_DIR/qnxsdp-env.sh"` in this build shell. In the project container, check the install path and use `source /work/infra/qnx-env.sh`.
- **Compiler configuration not found.** Check `qcc -Vgcc_ntox86_64 --version`. Confirm that the SDP installation includes the x86_64 target and that `QNX_HOST` and `QNX_TARGET` were set by the same installation.
- **Software Center cannot show its UI.** Use a graphical Linux desktop or a remote desktop on the build environment. Check free disk space and license status before retrying an interrupted install.
- **`mkifs` cannot find an executable.** For hello, build and run `mkifs` in `"$HOME/qnx-codelab/hello"`. For Sensor Actor and Pilot, work from the repository root so `./apps/sensor_actor/...` and `./build/clockcycles-probe` resolve correctly. Check that your build account can write the output location.

## The guest runs but you see no output

- **Hello marker missing.** Check `logs/qemu.txt` and `logs/serial.txt` in your E01 scratch directory. Verify `startup-x86 -D8250`, `-kernel hello.ifs`, and `-serial stdio` when booting manually. Early diagnostic lines are normal. The guest hello marker is your success check.
- **An interpreter or shared library is missing.** Inspect the program with `ntox86_64-readelf -l hello` and its dynamic dependencies with `ntox86_64-readelf -d hello`. Compare them with the loader path and the automatically included libraries in `mkifs -v`. The verified E01 image included `libc.so.6`. Avoid hard-coding an unrelated soname.
- **Sensor Actor attaches but no client report arrives.** Check `images/sensor-actor.build` for the startup order. It starts the serial driver, starts `sensor_actor` and waits for `/dev/sensor0` before invoking `sensor_client`. Read the first error printed by the startup script or server.
- **Pilot's standalone image prints probe output but never becomes ready.** Check the serial log after the boot diagnostic. The startup script must start the serial console, mount the RAM filesystem and initialize the shell before printing `QNX_PILOT_CONSOLE_READY`. Use the supplied buildfile and confirm the QNX ramdisk and toybox dependencies are present.
- **The emulator stays open after the result.** Press **Ctrl-C** for the direct `-serial stdio` commands in this tutorial. Use `pilot stop` for the managed instance.

## Pilot can build but cannot deploy

The backend's host SSH login must work even for a serial-only guest. For the E02 sequence, check `serial_marker_seen` and `serial_ready`, then check the transfer result. The serial path uses a temporary guest file and promotes it only after the checksum matches. The serial uploader accepts at most 512 KiB, and a slow emulated UART can still time out. E02 took about two minutes for its transfer. If Pilot reports a guest utility missing, check the version and applet selection of the SDP's `toybox` package and rebuild the IFS. Stop the old VM before launching the changed image.

If an MCP client shows no tools, test the exact executable, arguments, workspace and environment configured in the client. A stdio server waits for JSON-RPC messages. If the response says `simulated: true`, you are rehearsing with fixtures. A real guest run requires the SSH backend and a licensed build environment.

## Prepare hackathon evidence

The recorded deadline was **15 December 2026 at 2:00 p.m. Eastern / 19:00 UTC** (**16 December at 1:00 a.m. in Dhaka**). The codelab bonus calls for a tutorial authored during the submission period that teaches a task on or for QNX 8.0, with its public URL entered in the designated field. [Official rules](https://qnx.devpost.com/rules)

- **Show where QNX runs.** Name QNX 8.0, the target and the toolchain in your instructions. A serial hello line, your Multiboot buildfile, or a device attachment and client read show how the source connects to the guest.
- **Make the project reviewable.** Include the source, assets, build and run instructions, and an open-source license in a public repository. Pick the relevant category and give reviewers the exact files, output or demo times that establish the QNX connection.
- **Show the target in the demo.** Keep the public YouTube video under three minutes. Label elapsed time if you cut a wait. Use observed CLI output for the recorded E02 run and show agent calls only if an actual MCP session made them.
- **Check the tutorial URL.** Open the final link without signing in and check that readers can open the tutorial and find the source. Keep licensed SDK artifacts and private receipts out of public materials.

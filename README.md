# QNX Pilot

**Build a QNX 8.0 program, boot it in QEMU and inspect what happened.** Pilot gives a developer and an AI coding agent the same ten operations through a Python CLI and a Model Context Protocol (MCP) server. Each successful tool call saves a JSON receipt. A reviewer can follow the command, the response and the serial output back to the same run.

[Tool reference](qnx_pilot/README.md) · [Agent walkthrough](qnx_pilot/agent-recipe.md) · [Codelab](codelab/README.md) · [Toolchain setup](docs/toolchain.md)

**Can you trust a 1 ms deadline?** Open `codelab/docs/index.html` in a browser after downloading the project. In one minute, compare a successful QNX guest run with a separate timing histogram and decide what still needs testing on a physical board. Each choice explains the next step. The challenge works offline without an SDP installation. The nine lessons show how to reproduce the experiments.

## Follow the demo

The [two-minute demo guide](video/board-decision-live.md) links each scene to its recorded data. At 0:26, Pilot runs a program it deployed over serial. The [QNX 8.0.0 response](experiments/e06-live-cli/transcript.txt) appears at 0:45 with exit status zero. At 1:14, a [separate 100-interval test](experiments/e02-pilot-serial/latency.json) shows why the next step is a board test. Under QEMU, 99 intervals differed from the requested 1 ms period by at least 500 µs. Verify timing under the intended hardware load before signing off.

### Replay the MCP client workflow

Run this from the checkout with Python 3.11 or newer. The 24-second replay works offline. It shows the eight recorded MCP requests, the original elapsed times and the guest results. The E04 serial transfer took 109.810 seconds.

```sh
python3.11 experiments/e04-live-mcp/replay.py
```

[Read the transcript](experiments/e04-live-mcp/transcript.md) · [Inspect the measurements](experiments/e04-live-mcp/metrics.json) · [Reproduce the live run](qnx_pilot/agent-recipe.md)

## Quickstart

From the checkout on macOS or Linux, use Python 3.11 or newer. The offline tests use the standard library.

```sh
python3.11 -m unittest discover -v
python3.11 -m qnx_pilot --backend sim doctor
python3.11 -m qnx_pilot --backend sim boot
python3.11 -m qnx_pilot --backend sim stop
```

The simulator uses fixtures. Its receipts carry `simulated: true`. Use it to test a workflow without a license. For a command preview, use `--backend ssh --dry-run`. A preview never connects to the remote host.

## Build and run on QNX 8.0

The reference target is **x86_64 QEMU** with software CPU emulation (TCG). Prepare a Linux x86_64 host with the [QNX SDP 8.0 toolchain and QEMU](docs/toolchain.md). Use your own QNX license and an SSH account you control. The examples below use the documented Docker container, with a writable `build/` and `.qnx-pilot/` in its mounted workspace. Replace `qnx-build` with your SSH alias.

```sh
export QNX_PILOT_HOST=qnx-build
export QNX_PILOT_CONTAINER=qnx-pilot-toolchain
pilot() { python3.11 -m qnx_pilot --backend ssh "$@"; }
pilot doctor
pilot build --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
pilot mkifs --buildfile qnx_pilot/examples/minimal-x86_64.build --output build/minimal.ifs
pilot boot --ifs build/minimal.ifs --serial-marker QNX_PILOT_CONSOLE_READY --wait 30
```

Check `serial_ready` before deploying. If the guest is still starting, repeat the boot command with identical arguments to inspect the existing VM. If startup fails, inspect the serial snapshot and run `pilot stop` before changing the image.

```sh
pilot deploy --artifact build/clockcycles-probe
pilot run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60
pilot latency --samples 100 --period-us 1000 --timeout 60
pilot stop
```

For an agent, start `python3.11 -m qnx_pilot --backend ssh mcp` over stdio with the same environment. Each CLI operation maps to a tool prefixed with `qnx_`. Run only trusted source and buildfiles on a dedicated build host. The [tool reference](qnx_pilot/README.md) covers guest SSH, logging and kernel traces.

## Evidence of QNX use

**Verified on 14 December 2026.** The [first boot](experiments/e01-hello-qemu/README.md) identified QNX 8.0.0 on x86_64. In a [separate run](experiments/e02-pilot-serial/README.md), Pilot built the probe, booted a fresh image, deployed a checksum-verified executable without guest networking in 125.109 seconds and collected a 100-sample histogram from the running guest.

| What to inspect | Where to look |
| --- | --- |
| Live CLI recording | [E06](experiments/e06-live-cli/README.md) records the command and filtered guest response from a fresh run. The [terminal transcript](experiments/e06-live-cli/transcript.txt) shows QNX 8.0.0, serial transport and exit status zero. The 19.209 seconds include host and transport time. [Timed capture](experiments/e06-live-cli/live.cast) |
| Live MCP session | [E04](experiments/e04-live-mcp/README.md) records a separate eight-call session from the host check through shutdown. The transferred probe exited successfully. The independent measurement counted 100 samples. |
| Cross-compilation and image assembly | [SSH backend](qnx_pilot/ssh.py) stages sources, calls `qcc -Vgcc_ntox86_64` and runs `mkifs`. |
| Guest boot | [Multiboot buildfile](qnx_pilot/examples/minimal-x86_64.build) starts `startup-x86`, `procnto-smp-instr`, the serial driver and the timing probe. [E01](experiments/e01-hello-qemu/README.md) isolates the toolchain from the agent workflow. |
| Timing | [ClockCycles probe](qnx_pilot/examples/clockcycles_probe.c) converts cycle counts using the QNX system page and compares each observed interval with the requested period. [Parser](qnx_pilot/latency.py) rejects inconsistent sample counts and histograms. |
| Resource manager example | [Sensor Actor](apps/sensor_actor/README.md) exposes a device through QNX resource-manager APIs and samples on timer pulses. The [E03 QEMU run](experiments/e03-sensor-actor/README.md) captured device attachment, 608 server samples, 18 client reads and 1,279 missed ticks. In the separate [E05 guest run](experiments/e05-sensor-actor/README.md), the notification client received five pulses, and neither the notification nor polling client observed a sequence gap. The [short-read regression](apps/sensor_actor/tests/test_qnx_reads.c) returned consecutive samples with a one-sample buffer. Run `make -C apps/sensor_actor test` for the portable logic tests. |

For successful calls, read the receipt path in the result's `evidence` field. Pilot reports an error if evidence storage is unavailable or a receipt write fails. For live results require `mode: ssh`, a successful result and matching guest output. The serial snapshot sits beside the receipt in `.qnx-pilot/evidence/`. These files can contain private host details. Review them before sharing. Timing under emulation includes host scheduling effects and cannot establish a physical device's real-time limits.

## License

The original project code and documentation use the [MIT License](LICENSE). QNX software, licenses, built images and SDK binaries are supplied separately by QNX.

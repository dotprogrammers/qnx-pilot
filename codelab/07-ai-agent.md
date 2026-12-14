---
step: 7
title: "Repeat the build and serial workflow with an agent"
minutes: 20
requires_toolchain: true
---

# 7. Repeat the build and serial workflow with an agent

QNX Pilot gives the CLI and an MCP client the same typed operations. The CLI makes each stage easy to inspect. An agent can execute the same sequence, wait for a ready guest, and report what it actually observed. The timing examples in this lesson come from the E02 CLI run.

## Rehearse the tool order without the SDP

On your control computer, use Python 3.11 or newer. Start in the repository root. This rehearsal puts fixtures in `build/` and simulator state under `.qnx-pilot/`. Use a separate checkout for the rehearsal if you already have real artifacts with these names.

```sh
pilot() { python3.11 -m qnx_pilot --backend sim "$@"; }
pilot doctor
pilot build --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
pilot mkifs --buildfile qnx_pilot/examples/minimal-x86_64.build --output build/minimal.ifs
pilot boot --ifs build/minimal.ifs --serial-marker QNX_PILOT_CONSOLE_READY --wait 30
pilot deploy --artifact build/clockcycles-probe
pilot run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60
pilot latency --samples 100 --period-us 1000 --timeout 60
pilot stop
```

Each successful result in this rehearsal has `backend: "sim"`, `simulated: true` and `ok: true`. The simulator returns fixtures and starts no QEMU process. Use it to check tool order and learn the response schema. For a command review with the SSH configuration, `--dry-run` goes before the subcommand. A dry run shows the planned operation and carries `dry_run: true`.

## Run the verified serial path

On your control computer, set `qnx-build` to your own working SSH alias for the Linux build host. The example assumes a running `qnx-pilot-toolchain` container, a repository checkout on the host mounted as `/work`, and an SDP environment helper at `/work/infra/qnx-env.sh`. The backend defaults to a remote checkout at `/root/qnx-pilot`. Set `QNX_PILOT_REMOTE_ROOT` if your host checkout is elsewhere. Ensure the container's SDK user can write `build/` and `.qnx-pilot/` inside the mount. For a native Linux SDP installation, omit the container setting and set `QNX_PILOT_SDP_ENV` to the host's `qnxsdp-env.sh`.

Run the following from the root of the source checkout on the control computer. The backend stages the supplied source and buildfile on the host and keeps the QNX artifacts there. Other local files a buildfile references must already exist in the build workspace.

```sh
export QNX_PILOT_HOST=qnx-build
export QNX_PILOT_CONTAINER=qnx-pilot-toolchain
export QNX_PILOT_SDP_ENV=/work/infra/qnx-env.sh

pilot() { python3.11 -m qnx_pilot --backend ssh "$@"; }
pilot doctor
```

Check that the doctor reports the SDP, x86_64 compiler, `mkifs` and QEMU. Host SSH is the connection from the control computer to Linux. Inside the Linux build environment, Pilot reaches the QNX guest through QEMU's serial socket. A report that guest SSH is unavailable is expected for this standalone image.

```sh
pilot build --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
pilot mkifs --buildfile qnx_pilot/examples/minimal-x86_64.build --output build/minimal.ifs
pilot boot --ifs build/minimal.ifs --serial-marker QNX_PILOT_CONSOLE_READY --wait 30
```

Check that both `data.serial_marker_seen` and `data.serial_ready` are true before deploying. If the VM is still starting, repeat the identical boot command to inspect the existing VM. Stop the managed VM before changing images. E02's serial output included these markers in order, with the embedded timing record between them:

```observed
QNX Pilot 8.0 x86_64 serial IFS
QNX_PILOT_CONSOLE_READY
```

```sh
pilot deploy --artifact build/clockcycles-probe
pilot run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60
pilot latency --samples 100 --period-us 1000 --timeout 60
pilot stop
```

1. **Deploy.** Check `data.guest_channel: "serial"` and the guest path `/tmp/qnx-pilot/clockcycles-probe`. The tool sends bounded base64 chunks, verifies the received file checksum and then puts the executable at its final path. E02's deploy took about 125 seconds. Give the connection time to complete.
2. **Run.** Check `data.exit_code: 0`, the serial channel, and a fresh `QNX_PILOT_LATENCY` line from the transferred copy.
3. **Latency.** This starts the probe again and returns the parsed sample count, statistics and histogram. E02 recorded 100 samples with p50 996.673 µs and p99 7,885.466 µs in this separate call.
4. **Stop.** Expect `data.stopped: true` for a running managed VM. The stop operation applies to Pilot's VM. Stop the direct QEMU sessions in the terminals where you launched them.

For each real result check `ok: true`, `backend: "ssh"`, `simulated: false` and `dry_run: false`. The `evidence` field points to a local receipt under `.qnx-pilot/evidence/`. Full receipts can include host details. The reference run's public extracts in `experiments/e02-pilot-serial/` contain the guest markers, output, parsed histogram and separate receipt digests.

## Give the workflow to your agent

For an example of a live stdio session, see `experiments/e04-live-mcp/transcript.md` in the source checkout. It records the same standalone workflow through MCP with a 60-second boot wait and guest SSH explicitly disabled. The E02 CLI timings in step 6 belong to a separate run.

In an MCP client's local server configuration, set the command to the absolute path of your Python 3.11 executable. Supply these arguments as separate entries and use the same host settings from the live CLI example in the MCP server process's environment. Replace the example workspace path with your checkout's absolute path. Use `sim` for an agent rehearsal.

```json
["-m", "qnx_pilot", "--workspace", "/absolute/path/to/repo", "--backend", "ssh", "mcp"]
```

If the client's server process starts outside the checkout, install the package first and point the client at that virtual environment's Python. Run these commands from the repository root on the control computer.

```sh
python3.11 -m venv "$HOME/.venvs/qnx-pilot"
"$HOME/.venvs/qnx-pilot/bin/python" -m pip install ./qnx_pilot
"$HOME/.venvs/qnx-pilot/bin/qnx-pilot" --version
```

The client should list these ten tools. All paths are workspace-relative. Only `sources` and `output` for build, `buildfile` and `output` for image assembly, `artifact` for deploy, and `name` for run are required.

| MCP tool | Arguments | What it returns |
| --- | --- | --- |
| `qnx_doctor` | None | SDP, compiler and target, mkifs, QEMU and guest SSH checks |
| `qnx_build` | `sources`, `output`, optional `include_dirs`, `libraries` | Executable, command and compiler output |
| `qnx_mkifs` | `buildfile`, `output` | IFS path and image build output |
| `qnx_boot` | Optional `image`, `image_format`, `ifs`, `nic`, `guest_ssh`, `wait`, `serial_marker` | Serial output, readiness and VM reuse status |
| `qnx_deploy` | `artifact`, optional `name` | Deployed guest path and channel |
| `qnx_run` | `name`, optional `args`, `timeout` | Guest exit status, output and channel |
| `qnx_slog2` | Optional `lines` (1–200) | Recent `slog2info` lines |
| `qnx_latency` | Optional `name`, `samples` (1–10,000), `period_us` (100–10,000), `timeout` | Min, mean, p50, p90, p99, max and histogram |
| `qnx_trace` | Optional `seconds` (1–10), `output` | Trace path, duration setting and artifact size |
| `qnx_stop` | None | Whether Pilot stopped its VM |

`qnx_boot` accepts `qcow2`, `raw` or `vmdk` for `image_format`, `virtio` or `e1000` for `nic`, and `auto`, `on` or `off` for `guest_ssh`. `wait` is in seconds (0–60). Run and latency timeouts are 1–120 seconds. The current `qnx_slog2` and `qnx_trace` implementations require a separately configured guest SSH path and guest utilities. E02 exercised serial deploy, run and latency.

Try a prompt with explicit inputs and success checks. Paste it into the connected agent, after checking which backend the server is configured to use.

```text
Use QNX Pilot. Call qnx_doctor first and report backend, simulated and dry_run.
Build qnx_pilot/examples/clockcycles_probe.c as build/clockcycles-probe.
Build qnx_pilot/examples/minimal-x86_64.build as build/minimal.ifs.
Boot that IFS with serial_marker QNX_PILOT_CONSOLE_READY and wait 30 seconds.
Require serial_marker_seen and serial_ready before deployment.
Deploy build/clockcycles-probe and run clockcycles-probe with args ["100","1000"]
and timeout 60. Then call qnx_latency with samples 100, period_us 1000 and timeout 60.
Report the run and latency separately. Include p50, p99 and total histogram count.
Stop the VM you started with qnx_stop, including if a later operation fails.
```

::: checkpoint Checkpoint
Your agent identifies the backend in its report and can show tool responses from its own MCP session. In the real path, those responses include the serial ready checks, a successful run of the deployed probe and a fresh 100-sample latency result.
:::

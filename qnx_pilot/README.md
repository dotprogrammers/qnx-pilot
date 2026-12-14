# QNX Pilot v0.1

QNX Pilot is the agent layer for **QNX 8.0 development**. A CLI and MCP server expose the same typed operations for building with QNX SDP 8.0, assembling an image filesystem, booting a headless x86-64 QEMU target, and observing software on the guest.

The `sim` backend provides reproducible tooling output, state, and artifacts for Mac and Linux development without the SDP. The `ssh` backend drives a configured x86-64 Linux build host and a QNX 8.0 QEMU guest. Every result carries `backend` and `simulated` so fixture output stays identifiable in transcripts and evidence.

## Install

Use **Python 3.11 or later** on macOS or Linux. Python's standard library covers subprocess execution, SSH input staging, JSON-RPC, HTTP, and the test suite. Developing from a checkout requires zero Python packages or SDK binaries. The installed command uses the same entry point.

From the repository root, run directly with `python3.11 -m qnx_pilot` or install the command in a virtual environment.

```sh
python3.11 -m venv ~/.venvs/qnx-pilot
~/.venvs/qnx-pilot/bin/python -m pip install ./qnx_pilot
~/.venvs/qnx-pilot/bin/qnx-pilot --version
```

## Try the simulator

Run from the repository root. This exercise creates example artifacts in `build/` and simulator state in `.qnx-pilot/sim/`. Pass `--workspace /absolute/path` before a subcommand to select an existing workspace for its inputs and outputs.

```sh
pilot() { python3.11 -m qnx_pilot --backend sim "$@"; }
pilot doctor
pilot build --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
pilot mkifs --buildfile qnx_pilot/examples/minimal-x86_64.build --output build/minimal.ifs
pilot boot
pilot deploy --artifact build/clockcycles-probe
pilot run --name clockcycles-probe --arg 100 --arg 1000
pilot slog2 --lines 3
pilot latency --samples 100 --period-us 1000
pilot trace --seconds 2 --output build/sim-trace.kev
pilot stop
```

`boot` uses the simulator's QNX VM fixture when given no image. `boot --ifs build/minimal.ifs` exercises a serial-only IFS instead. The simulated executable, IFS, trace bytes, console, and jitter histogram are fixtures.

## Run with QNX SDP 8.0

The build host needs QNX SDP 8.0 with the `gcc_ntox86_64` compiler configuration, QEMU, and SSH key authentication. See the project [toolchain setup](../docs/toolchain.md) for the Linux container, SDK, and official QNX Quick Start Target Image. Pilot uses OpenSSH and the build host's existing host-key trust and credentials.

```sh
export QNX_PILOT_HOST=root@BUILD_HOST
export QNX_PILOT_SDP_ENV=/work/infra/qnx-env.sh
export QNX_PILOT_CONTAINER=qnx-pilot-toolchain

pilot() { python3.11 -m qnx_pilot --backend ssh "$@"; }
pilot doctor
```

For a native Linux SDK, omit `QNX_PILOT_CONTAINER` and set `QNX_PILOT_SDP_ENV` to its `qnxsdp-env.sh`. The default remote project directory is `/root/qnx-pilot`. In container mode it must map to `/work`, or to the directory set by `QNX_PILOT_CONTAINER_ROOT`. The container user that owns the SDP license must be able to write the output directories and `.qnx-pilot` inside that mount. For the provided container, prepare them on the build host with `install -d -o 10001 -g 10001 /root/qnx-pilot/{build,.qnx-pilot}`.

Use the same local checkout for inputs. Pilot uploads listed C sources, sibling headers, headers in specified include directories, and the specified buildfile as needed. Transfer is limited to 256 files and 16 MiB per call. Other files referenced by a buildfile must already exist in the build-host workspace or SDP. Build and trace artifacts returned with `location: "build_host"` stay in that workspace. Use sources and buildfiles you trust because the compiler and image tools process their contents with the build account's permissions.

### Serial smoke test

Build the bundled probe and pack it into a Multiboot IFS. The IFS starts an instrumented kernel and prints the probe's result to the serial console.

```sh
pilot build --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
pilot mkifs --buildfile qnx_pilot/examples/minimal-x86_64.build --output build/minimal.ifs
pilot boot --ifs build/minimal.ifs --serial-marker QNX_PILOT_CONSOLE_READY --wait 30
pilot deploy --artifact build/clockcycles-probe
pilot run --name clockcycles-probe --arg 100 --arg 1000 --timeout 60
pilot latency --samples 100 --period-us 1000 --timeout 60
pilot stop
```

The packaged probe prints `QNX_PILOT_LATENCY` before the image announces `QNX_PILOT_CONSOLE_READY` and starts its interactive shell. Check `serial_marker_seen` and `serial_ready` before deploying. If boot is still in progress, repeat the same command to read the latest serial tail. The build host keeps the full log at `.qnx-pilot/vm/serial.log`. Run `pilot stop` before switching images.

The example IFS mounts a fresh QNX Power-Safe filesystem on a RAM disk at `/tmp` and uses the SDP's `toybox` package for `base64`, `uname`, `timeout` and file utilities. Pilot connects to the managed QEMU UNIX socket and verifies the shell reports QNX 8.0 before sending an executable or program arguments. Serial deploy accepts artifacts up to 512 KiB. It sends 3 KiB blocks, then compares the guest file checksum with the source before replacing a deployed program. A slow emulated UART can time out before reaching the size limit. Use SSH for large transfers. The standalone image assigns the volatile 64 MiB RAM disk its own device name, `/dev/pilotram0`. Its `sync=none` mount is for disposable RAM storage only. Serial runs return combined console output and the program exit code. The unauthenticated guest shell is for development images on the private QEMU socket. [QNX RAM disk](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/devb-ram.html), [QEMU serial chardev](https://www.qemu.org/docs/master/system/invocation.html)

### Optional disk-backed guest

Place an x86-64 QNX 8.0 disk in the remote workspace. For the official Quick Start image pair, use its disk and its matching `ifs.bin`. QEMU's SSH forward binds to the build environment's loopback. In Docker mode, the build host connects inside the container's network namespace while keeping SSH keys on the host.

The guest image needs a compatible network driver and DHCP, serial output enabled for console evidence, and `sshd` with the build host's public key authorized. Configure the guest host key entry for `[127.0.0.1]:2222` in the build host's `known_hosts` after verifying the key. To generate a QNX guest with a root SSH public key, see the `--ssh-ident` option in the official [mkqnximage reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnximage.html). Guest tools use `mktemp`, `timeout`, and a writable `/tmp`. `slog2` requires `slogger2` and `slog2info`. `trace` requires `tracelogger`, an instrumented kernel, and permission to trace. [QNX toybox utilities](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/t/toybox.html)

```sh
pilot boot --image images/disk-qemu.vmdk --image-format vmdk --ifs images/ifs.bin --wait 30
pilot deploy --artifact build/clockcycles-probe
pilot latency --samples 1000 --period-us 1000
pilot slog2 --lines 20
pilot trace --seconds 2 --output build/qnx.kev
pilot stop
```

A self-booting disk can be supplied with `--image` and `--image-format` alone. Use `--ifs` alongside a disk to supply its matching Multiboot kernel image. For a custom standalone IFS that starts `sshd` and authorizes the configured guest key, boot with `--ifs PATH --guest-ssh on` to enable QEMU’s loopback SSH forward. Confirm the image paths and guest account in your own environment before use. The [build host guide](../docs/toolchain.md) describes the probes. The recorded demo uses the standalone serial image.

`guest_ready` indicates authenticated guest SSH or a serial-ready announcement. Inspect `guest_ssh` and `serial_ready` to see which is available. Deploy and run prefer guest SSH, then use the managed serial socket if SSH preflight fails and the image has announced its development shell. They report the selected `guest_channel`. A disk image can use the serial route when it supplies the same ready marker and shell prerequisites. `slog2` and `trace` require SSH. QEMU uses a temporary disk snapshot for each VM instance.

| Environment variable | Default or purpose |
| --- | --- |
| `QNX_PILOT_HOST` | `qnx-build` (set this SSH alias or supply your own user@host) |
| `QNX_PILOT_REMOTE_ROOT` | `/root/qnx-pilot` |
| `QNX_PILOT_SDP_ENV` | `/opt/qnx/qnx800/qnxsdp-env.sh` in the selected execution environment |
| `QNX_PILOT_CONTAINER` | Optional running Docker container such as `qnx-pilot-toolchain` |
| `QNX_PILOT_CONTAINER_ROOT` | `/work` in container mode |
| `QNX_PILOT_GUEST_USER` | `root` on the guest |
| `QNX_PILOT_GUEST_PORT` | `2222` on build-environment loopback |
| `QNX_PILOT_BACKEND` | `sim` unless overridden by `--backend` |

## Connect an MCP client

Use the absolute path to the installed `qnx-pilot` executable and the local checkout. These examples select the simulator. To use real QNX from a client, select `--backend ssh` and provide the SSH backend's environment on that client's server process.

### Claude Code

Add to the checkout's `.mcp.json`. [Claude Code MCP setup](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server)

```json
{
  "mcpServers": {
    "qnx-pilot": {
      "type": "stdio",
      "command": "/absolute/path/to/.venvs/qnx-pilot/bin/qnx-pilot",
      "args": ["--workspace", "/absolute/path/to/repo", "--backend", "sim", "mcp"]
    }
  }
}
```

### Codex

Add to `~/.codex/config.toml`. [Codex MCP setup](https://learn.chatgpt.com/docs/extend/mcp?surface=cli#configure-mcp-in-codex)

```toml
[mcp_servers.qnx-pilot]
command = "/absolute/path/to/.venvs/qnx-pilot/bin/qnx-pilot"
args = ["--workspace", "/absolute/path/to/repo", "--backend", "sim", "mcp"]
```

### Cindy

Start the loopback server on the computer running Cindy.

```sh
python3.11 -m qnx_pilot --backend sim --workspace /absolute/path/to/repo mcp --transport http --port 8765
```

Enter these values in the custom MCP server form under Cindy's Built-in Tools settings. Select **Streamable HTTP**. [Cindy MCP setup](https://github.com/makecindy/cindy/blob/main/docs/mcp-apps.md#配置自定义-mcp-服务器)

```json
{"name":"QNX Pilot","transport":"http","url":"http://127.0.0.1:8765/mcp"}
```

The MCP server advertises input schemas from the same tool definitions the CLI uses. Clients using MCP revisions `2025-06-18` or `2025-11-25` receive structured results plus JSON text. Stdio accepts one JSON-RPC message per line. Streamable HTTP serves JSON responses on `POST /mcp` and binds only to `127.0.0.1`. [MCP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

## Tool reference

The CLI uses the subcommands below. Choose `sim` or `ssh` with the global `--backend` flag. Build targets QNX 8.0 x86-64. Use repeatable `--source`, `--include-dir`, `--library`, or `--arg` for arrays. For a program argument beginning with a hyphen, use `--arg=VALUE`.

```text
qnx-pilot [--workspace DIR] [--backend sim|ssh] [--dry-run] COMMAND

doctor
build --source FILE [--source FILE ...] --output PATH [--include-dir DIR ...] [--library NAME ...]
mkifs --buildfile FILE --output PATH
boot [--image DISK] [--image-format qcow2|raw|vmdk] [--ifs MULTIBOOT_IFS]
     [--nic virtio|e1000] [--guest-ssh auto|on|off] [--wait SECONDS] [--serial-marker TEXT]
deploy --artifact PATH [--name NAME]
run --name NAME [--arg VALUE ...] [--timeout SECONDS]
slog2 [--lines COUNT]
latency [--name NAME] [--samples COUNT] [--period-us MICROSECONDS] [--timeout SECONDS]
trace [--seconds SECONDS] [--output PATH]
stop
mcp [--transport stdio|http] [--port PORT]
```

MCP clients use the `qnx_`-prefixed names in the table. Paths are workspace-relative. Successful results carry `data`. A failed operation carries `error.code` and `error.message` and exits with status 1 in the CLI.

| Tool | Arguments | Result |
| --- | --- | --- |
| `qnx_doctor` | None | SDP setup, compiler and target, `mkifs`, QEMU, and guest SSH checks |
| `qnx_build` | `sources`, `output`, optional `include_dirs` and `libraries` | Executable path, compiler arguments and output |
| `qnx_mkifs` | `buildfile`, `output` | IFS path and `mkifs` output |
| `qnx_boot` | Optional `image`, `image_format` (`qcow2`, `raw`, `vmdk`), `ifs`, `nic` (`virtio` or `e1000`), `guest_ssh` (`auto`, `on`, `off`), `wait` (0–60 seconds), and `serial_marker` | Serial log and readiness, SSH readiness, VM reuse status |
| `qnx_deploy` | `artifact`, optional `name` | Guest executable path under `/tmp/qnx-pilot` and selected channel |
| `qnx_run` | `name`, optional `args` and `timeout` (1–120 seconds) | Guest exit status, output and selected channel |
| `qnx_slog2` | Optional `lines` (1–200) | Most recent `slog2info` lines |
| `qnx_latency` | Optional `name`, `samples` (1–10,000), `period_us` (100–10,000), `timeout` | Min, mean, p50, p90, p99, max and histogram counts in microseconds |
| `qnx_trace` | Optional `seconds` (1–10) and `output` | Trace artifact path, capture duration setting, and byte count |
| `qnx_stop` | None | Whether Pilot stopped its QEMU instance |

The bundled `clockcycles-probe` accepts the sample count and period as positional arguments and prints a `QNX_PILOT_LATENCY` JSON record. Each sample measures the absolute error between the observed wake-up interval and the requested period. It reports `p50_us`, `p90_us`, and `p99_us` using the nearest rank, `ceil(p × samples / 100)`, in the ascending list of jitter samples. Histogram upper bounds are exclusive. The final `null` bound counts samples of 500 µs or more. Measurements on QEMU include host scheduling and emulation effects.

## Architecture

```mermaid
flowchart LR
    CLI["CLI"]
    Agents["Claude Code · Codex · Cindy"]
    MCP["MCP · stdio or local HTTP"]
    Pilot["Shared typed QNX Pilot tools"]
    Evidence["Local evidence · receipts and serial snapshots"]
    Sim["Simulator · fixtures and local state"]
    Host["Linux build host · QNX SDP 8.0 · qcc and mkifs"]
    VM["Headless x86-64 QEMU · serial log"]
    Guest["QNX 8.0 guest · SSH or managed serial"]

    CLI --> Pilot
    Agents --> MCP --> Pilot
    Pilot --> Evidence
    Pilot --> Sim
    Pilot -- "SSH" --> Host
    Host --> VM
    VM --> Guest
    Host -- "loopback SSH" --> Guest
```

## Evidence of QNX use

Every CLI and MCP operation writes a JSON receipt to `.qnx-pilot/evidence/` in the local workspace and returns its path in `evidence`. The receipt includes timestamps, tool arguments, the QNX 8.0 x86-64 target, success or failure, and the operation result. SSH receipts include exact argv and shell renderings, observed command lines, reported versions, output and exit status. The build and image records show the real `qcc` and `mkifs` invocations, including temporary output paths. The boot receipt shows the QEMU launch command when a new VM starts and saves up to 64 KiB of serial output in a sibling `.serial.log` snapshot. The build host retains the serial log at the path reported by `boot`.

Receipts distinguish `ssh`, `simulated`, and `dry_run`. A successful SSH command can still report a pending serial marker or guest connection. For a booted-app demo, select the SSH boot receipt where `serial_marker_seen` is true and quote the app output from its snapshot. Review command arguments and logs before publishing a receipt because they may contain local paths or application data.

| File or operation | QNX 8.0 evidence |
| --- | --- |
| [QNX compiler command](core.py) and [SSH build backend](ssh.py) | Sources the SDP's `qnxsdp-env.sh` and invokes `qcc -Vgcc_ntox86_64`, explicitly selecting the QNX x86-64 compiler configuration. [qcc reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html) |
| [minimal-x86_64.build](examples/minimal-x86_64.build) | `mkifs -v` consumes the checked-in `[virtual=x86_64,multiboot]` buildfile. It packages `startup-x86`, `procnto-smp-instr`, `devc-ser8250`, the QNX ELF interpreter `ldqnx-64.so.2`, and the probe. [mkifs reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html) |
| [clockcycles_probe.c](examples/clockcycles_probe.c) | Includes `<sys/neutrino.h>` for `ClockCycles()` and `<sys/syspage.h>` for `SYSPAGE_ENTRY(qtime)->cycles_per_sec`. Uses `<time.h>` for absolute monotonic wake-up deadlines. [ClockCycles reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/c/clockcycles.html) |
| [SSH boot and guest tools](ssh.py) | Boots an x86-64 Multiboot IFS or QNX 8.0 QEMU disk, records the serial console, and verifies the QNX 8.0 release over guest SSH. Runs `slog2info` in the guest and invokes `tracelogger -n0 -s SECONDS -S 8M -f FILE.kev` to collect instrumented-kernel events. [slog2info](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/s/slog2info.html), [tracelogger](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/t/tracelogger.html) |

Simulator output documents the expected workflow. Real QNX execution evidence comes from an SSH-backed compiler result, serial console, or guest observation with `simulated: false`, `dry_run: false`, and a successful result. Live collection depends on activating the SDP and preparing the guest image.

On 14 December 2026 the licensed host built and booted a QNX 8.0.0 x86_64 image in two independent workflows. [E02](../experiments/e02-pilot-serial/README.md) used the CLI. [E04](../experiments/e04-live-mcp/README.md) used MCP stdio. Both verified the serial transfer, ran the deployed executable and measured 100 intervals in a separate call. Guest networking was disabled. Guest SSH, log collection and tracing require separate verification.

## Agent recipe and SSH dry-run

Use the [agent recipe](agent-recipe.md) for the narrated build → IFS → QEMU demo. Its prompts guide an agent through the typed tools and show where to verify the guest's own timing output.

SSH dry-run builds the same OpenSSH arguments as a real call and reports the planned commands as JSON under `data.planned_ssh`. Each entry includes the literal argv, a shell-quoted command, and the size of any input data that would be sent. Local build inputs are validated and the dry-run receipt is written locally. The SSH process is never spawned.

```sh
python3.11 -m qnx_pilot --backend ssh --dry-run build \
  --source qnx_pilot/examples/clockcycles_probe.c --output build/clockcycles-probe
python3.11 -m qnx_pilot --backend ssh --dry-run boot \
  --ifs build/minimal.ifs --serial-marker QNX_PILOT_LATENCY
```

Place `--dry-run` before the subcommand. For agent command review, add it to the SSH-mode MCP launcher before `mcp`. Set `QNX_PILOT_CONTAINER=qnx-pilot-toolchain` to use the sourceable `/work/infra/qnx-env.sh` provided by infra. Override `QNX_PILOT_SDP_ENV` when the SDP is set up elsewhere.

## Tests

```sh
python3.11 -m unittest discover -v
```

The suite exercises the complete simulator workflow, path validation, latency records, per-call evidence, dry-run command construction for every SSH tool, SSH diagnostics and both MCP transports. The HTTP integration test needs permission to bind a temporary loopback port. Run the suite before installing the QNX SDP if desired.

The serial tests cover binary transfer, corrupt payloads, console framing and fallback routing. To inspect a recorded run offline, use `python3.11 experiments/e04-live-mcp/replay.py` from the checkout root.

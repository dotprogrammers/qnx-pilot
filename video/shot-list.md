# QNX Pilot demo — shots and source record

All terminal screens are locally typeset from recorded evidence. Commands are shown with the `pilot` alias for `python3.11 -m qnx_pilot --backend ssh`. MCP exchanges come from a separate recorded stdio client session and show selected fields from the verified transcript. The CLI used an explicitly chosen build host and the `qnx-pilot-toolchain` container. The render excludes the address, account, raw receipts, branding graphics and music.

| In | Shot | Source and edit |
| --- | --- | --- |
| 0:00 | Build / boot / verify | Original title and text cards. |
| 0:10 | E01 guest release and independent boot time | `experiments/e01-hello-qemu/logs/serial.txt` and `metrics.json`. Show the hello marker through the architecture field. The smoke test generates its own IFS in `infra/smoke-hello.sh`. |
| 0:23 | E02 compiler and mkifs | `experiments/e02-pilot-serial/steps.json` records build and mkifs arguments. Show their 4 s and 16 s elapsed times and label the waits as edited. |
| 0:40 | E02 standalone IFS boot | `steps.json` and E02 `serial.txt`. Show `pilot boot --ifs build/minimal.ifs --serial-marker QNX_PILOT_CONSOLE_READY --wait 30` and selected guest serial lines. The startup probe printout is omitted explicitly. |
| 0:58 | E02 serial transfer | `steps.json` links the accepted deploy receipt. Show the command, QNX 8.0.0 guest, serial channel, checksum verification and 125 s elapsed. The transfer wait is edited. |
| 1:16 | E02 deployed probe | E02 `run.txt` and successful `run` receipt. Show the CLI flags, selected raw JSON fields on separate lines and exit status zero. The 23 s wait is edited. |
| 1:31 | E02 independent latency call and stop | E02 `latency.json`. Aggregate the low bins below 250 µs to make the chart readable. The later verified stop receipt records `stopped: true` and has SHA-256 `5d185e700ea05f7498b1425eabbc6fca6abe81677718113430b2c825b1b91d7f`. Both waits are edited. |
| 1:54 | E03 native resource manager | `experiments/e03-sensor-actor/serial.txt` and `metrics.json`. Show the attach and client startup lines, then the recorded 608 server samples, 18 client read calls and 1,279 missed ticks. E03 was a separate QEMU run with `images/sensor-actor.build`. |
| 2:15 | E04 recorded MCP client | `experiments/e04-live-mcp/transcript.md` and `evidence.json`. Show the recorded `qnx_run` request arguments, serial channel and exit status zero. Summarize the separate `qnx_latency` and `qnx_stop` responses. Label the edited 31 s run wait. |
| 2:35 | Codelab | Original summary of the nine lessons under `codelab/`. |

The E02 stop receipt followed the latency receipt and returned success on the SSH backend. Its display uses a minimal result excerpt. The seven original receipts stay in the private workspace for verification.

Export settings are 1920 × 1080, 30 fps, H.264, with original English captions burned in. The local review file is `video/recordings/qnx-pilot-judge-demo.mp4`.

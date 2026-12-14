# QNX Pilot board-test demo with recorded CLI execution

The [instrumental edition](board-decision-score.md) and the silent original `video/recordings/qnx-pilot-board-decision-live.mp4` have identical pictures, English open captions and chapter times. Both run 2:08 at 1920 × 1080 and 30 fps. The earlier 2:45 walkthrough and 1:50 board-test candidate are separate files.

| Time | Source and what to review |
| --- | --- |
| 0:00–0:12 | Industrial-controls scenario. Reserve the board slot to validate scheduling under the expected load. |
| 0:12–0:26 | E06 preparation from [verified receipts](../experiments/e06-live-cli/evidence.json). Pilot compiled with `qcc`, assembled the IFS with `mkifs`, booted a fresh QNX guest under QEMU TCG and checksum-verified the serial deployment before the recorded command. |
| 0:26–1:02 | [E06 recorded live CLI execution](../experiments/e06-live-cli/live.cast). The command appears at 0:26.067. At 0:45.300 the filtered response identifies QNX 8.0.0, the serial channel and exit zero. The same response reports 100 intervals at a requested 1 ms period. The response stays visible for about 16.7 seconds. The explanatory captions change during the original wait. |
| 1:02–1:14 | Separate [E04 offline MCP replay](../experiments/e04-live-mcp/replay.py). The original banner and `qnx_run` excerpt show the corresponding MCP entry point. |
| 1:14–1:35 | Separate [E02 CLI latency histogram](../experiments/e02-pilot-serial/latency.json). Under QEMU, 99 of 100 intervals at a requested 1 ms period were off by at least 500 µs. The chart combines bins below 250 µs. |
| 1:35–2:08 | Proposed hardware test. Use the intended priority and CPU affinity, reproduce expected I/O and CPU load, and compare interval error and missed ticks with the service's timing budget. |

The cast records output events only. The renderer retains the command and result bytes, wraps the command at an existing space for display and places each event on the first available 30 fps frame. Cast offsets for the command and guest response are 0.062804 s and 19.273783 s. The recorded CLI call reports 19.209 s elapsed. That elapsed time includes host and serial transport.

The visuals are original captions and layouts with system Arial and Menlo typography. Technical names appear in plain text. Both edits omit logos, stock imagery, credentials and private build-host details. The silent original is the input for the optional soundtrack.

## Reproduce the MP4

On macOS with Python 3, Pillow and FFmpeg, run:

```sh
python3 video/render-board-decision-live.py
```

These are the exact render inputs and source files for export:

- `video/render-board-decision-live.py`
- `video/render-board-decision.py`
- `experiments/e06-live-cli/live.cast`
- `experiments/e06-live-cli/transcript.txt`
- `experiments/e06-live-cli/evidence.json`
- `experiments/e04-live-mcp/replay.py`
- `experiments/e04-live-mcp/evidence.json`
- `experiments/e02-pilot-serial/latency.json`

Render output stays in `video/recordings/`. No VM or network access is required. The cast and its transcript were checked against the six private receipts with `experiments/e06-live-cli/verify.py`. The MP4 passed a full decode and a check of the frames before and after each cut. A source-only render matched it byte for byte.

Silent MP4 SHA-256: `945f533651265af89605ac362e026385e7339a56127aabd8dac21a1eca923d08`.

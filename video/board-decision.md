# QNX Pilot board-test candidate

Local review file: `video/recordings/qnx-pilot-board-decision.mp4` (1:50, 1080p30, English open captions, silent). This is a separate candidate. The existing `qnx-pilot-judge-demo.mp4` remains available for review.

| Time | What to review |
| --- | --- |
| 0:00–0:12 | A controls team has one board slot. The proposed use is to measure timing on the physical target after verifying the guest workflow. |
| 0:12–0:42 | An isolated host terminal plays the sanitized [E04 MCP capture](../experiments/e04-live-mcp/transcript.md). The terminal displays the original replay banner and timestamps the compressed output locally. The ready marker appears at about 0:20, checksum success at 0:24, probe execution on QNX 8.0.0 with exit zero at 0:28, and VM stop at 0:35. These are recorded results from the QEMU target. |
| 0:42–0:56 | The separate [E02 CLI run](../experiments/e02-pilot-serial/README.md) supplies the successful checksum and guest exit results. |
| 0:56–1:17 | The [E02 latency histogram](../experiments/e02-pilot-serial/latency.json) shows 99 of 100 intervals off by at least 500 µs at a requested 1 ms period under QEMU TCG. The display combines all bins below 250 µs. |
| 1:17–1:50 | Proposed board test. Use the intended priority, CPU affinity and representative load. Compare interval error and missed ticks to the control loop's timing budget before any hardware timing claim. |

The existing 2:45 cut shows the independent E01 boot at 0:10–0:23, E02 target readiness and serial execution at 0:40–1:31, E02 latency and stop at 1:31–1:54, separate E03 Sensor Actor output at 1:54–2:15, and separate E04 MCP excerpts at 2:15–2:35.

Both cuts use original layouts and English captions, locally rendered terminal output and experiment data. Typography uses the system Arial and Menlo fonts, rasterized into the video. QNX and QEMU appear in plain technical text and output. There are no imported stock visuals, logos or audio tracks. The owner reviews the selected public cut for the target footage and content attestations.

Render the candidate on the Mac with Python 3, Pillow and FFmpeg.

```sh
python3 video/render-board-decision.py
```

The renderer launches the offline E04 replay in a dedicated pseudo-terminal, captures the sanitized process output with elapsed timestamps, verifies the stream against the replay's untimed output and renders the scroll without changing that timing. The capture and generated frames stay under `video/recordings/`.

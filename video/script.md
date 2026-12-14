# QNX Pilot demo — 2:45 caption script

A silent, caption-led edit of verified QNX 8.0 evidence from 14 December 2026. Each terminal view is rendered locally from command arguments and recorded output. Ellipses, excerpts, formatted fields and shortened waits are identified on screen.

| Time | Scene | English captions |
| --- | --- | --- |
| 0:00–0:10 | Problem | An agent can write the program. It still needs to build, boot and check it. Pilot gives each step a typed tool and a receipt you can inspect. |
| 0:10–0:23 | E01 independent smoke boot | The guest identifies itself as QNX 8.0.0 on x86_64. The 2,322 ms boot-to-hello measurement belongs to this smoke test. |
| 0:23–0:40 | E02 build and image assembly | qcc selects the QNX x86_64 toolchain. mkifs packs the probe and boot files. Pilot records each call. The host address and account are omitted. |
| 0:40–0:58 | E02 boot | The image runs its embedded probe during startup. The console-ready marker is the signal Pilot uses before deployment. |
| 0:58–1:16 | E02 deploy | Pilot checks the guest release, sends the binary and verifies its checksum. The actual transfer took 125 seconds. The wait is edited here. |
| 1:16–1:31 | E02 deployed run | Exit status zero confirms the transferred executable ran. The next screen shows the results of a separate latency call. |
| 1:31–1:54 | E02 latency and stop | 99 of 100 samples were at least 500 µs off the requested interval. TCG and host scheduling affect timing. The CLI then stopped the VM. |
| 1:54–2:15 | E03 Sensor Actor | QNX publishes /dev/sensor0. The boot script launches its own client. The requested 1,000 Hz was not sustained under emulation. |
| 2:15–2:35 | E04 recorded MCP client | The client called qnx_run and got a serial-channel exit status of zero. It then measured 100 intervals and stopped its managed VM. |
| 2:35–2:45 | Codelab and impact | Catch build and startup failures before booking time on a target board. Follow the nine-step codelab to build, boot and measure. |

## Render locally

Run on the Mac with Python 3, Pillow and FFmpeg installed.

```sh
python3 video/render-demo.py
ffprobe -v error -show_entries stream=codec_name,codec_type,width,height,r_frame_rate:format=duration \
  video/recordings/qnx-pilot-judge-demo.mp4
ffmpeg -v error -xerror -i video/recordings/qnx-pilot-judge-demo.mp4 -f null -
```

The renderer reads the checked-in experiment extracts. It writes the MP4 and scene frames under `video/recordings/` for local review. The edit has captions throughout and has no audio stream.

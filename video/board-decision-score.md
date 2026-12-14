# Optional instrumental score for the board-test demo

The scored edition is `video/recordings/qnx-pilot-board-decision-live-music.mp4`. The silent fallback is `video/recordings/qnx-pilot-board-decision-live.mp4`. Both use the same 2:08 picture and English captions. The [video timestamps](board-decision-live.md) apply to both.

## How the music was made

The generator contains the note choices and timing written for this edit. It synthesizes a warm pad and sparse keys from sine oscillators, harmonic partials, envelopes and quiet stereo delay taps. It uses no existing recordings, samples, loops or external services. The pad crossfades through chapter changes. The mix dips under the recorded command and response and fades to silence at the end.

## Recreate locally

First [render the silent video](board-decision-live.md) from the source checkout. Then use Python 3 and FFmpeg for the soundtrack. The generator checks the input MP4 against the reviewed silent SHA-256. It renders a stereo PCM WAV, applies a measured loudness adjustment, and adds the AAC track to a stream copy of the silent video.

```sh
python3 video/render-board-score.py
```

Use `--silent-video PATH --output-dir DIRECTORY` to reproduce in a separate workspace. An isolated run with the generator and verified silent MP4 reproduced both output files byte for byte using the same local Python and FFmpeg 9.0.2. Other FFmpeg or platform versions may differ in encoding or container bytes.

## Verification

- The two MP4s have identical SHA-256 payload hashes for all 3,840 video packets. Packet PTS, DTS, durations, video time base and codec extradata match. Decoded frame hashes and timestamps also match. The container was remuxed to add audio.
- The output decoded fully. It contains 1920 × 1080 H.264 at 30 fps and stereo AAC at 48 kHz. Both tracks run exactly 128.000 seconds.
- FFmpeg EBU R128 measurement of the AAC track reported **−24.0 LUFS integrated**, **6.2 LU loudness range** and **−13.1 dBTP**. The 24-bit PCM master measured −24.0 LUFS and −13.2 dBTP.

| Local file | SHA-256 |
| --- | --- |
| `qnx-pilot-board-decision-live-music.mp4` | `61d1794639cde3408acaac302a1eee0e4f9b26c5d174fd0b7cfc736b097773cf` |
| `qnx-pilot-board-score.wav` | `1aff14391ebafeec980462cd09539c07a9d5a8ffa096f34b5d2d6babb8db8b89` |
| `qnx-pilot-board-decision-live.mp4` | `945f533651265af89605ac362e026385e7339a56127aabd8dac21a1eca923d08` |

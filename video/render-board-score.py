"""Synthesize the board-test score and mux it into the reviewed video without recoding picture."""
from argparse import ArgumentParser
from array import array
from hashlib import sha256
from math import cos, exp, pi, sin, sqrt, tau
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

HERE = Path(__file__).resolve().parent
RECORDINGS = HERE / "recordings"
STEM = "qnx-pilot-board-decision-live"
SILENT_SHA256 = "945f533651265af89605ac362e026385e7339a56127aabd8dac21a1eca923d08"
RATE = 24000
SECONDS = 128
TARGET_LUFS = -24.0

# Start, hold, MIDI pitches, gain. Adjacent pads overlap and resolve gently.
# The response at 45.300 s sits over the same quiet harmony on both sides.
CHORDS = [
    (0, 6, (50, 57, 60, 64, 65), .76),
    (6, 6, (46, 53, 57, 60, 64), .83),
    (12, 7, (45, 53, 55, 60, 64), .84),
    (19, 7, (43, 50, 57, 60, 64), .80),
    (26, 8, (50, 57, 60, 64, 65), .55),
    (34, 10, (46, 53, 57, 60, 64), .55),
    (44, 10, (45, 53, 55, 60, 64), .54),
    (54, 8, (43, 50, 57, 60, 64), .58),
    (62, 6, (50, 57, 60, 64, 65), .76),
    (68, 6, (46, 53, 57, 60, 64), .81),
    (74, 7, (45, 53, 55, 60, 64), .75),
    (81, 7, (43, 50, 57, 59, 64), .74),
    (88, 7, (46, 53, 57, 60, 64), .75),
    (95, 8, (50, 57, 60, 64, 65), .83),
    (103, 8, (43, 50, 57, 59, 64), .79),
    (111, 6, (46, 53, 57, 60, 64), .76),
    (117, 11, (50, 57, 60, 64, 65), .75),
]
# Sparse, newly written upper line. No rhythmic clicks or hits under the CLI cut.
KEYS = [
    (1.6, 69, .67), (3.2, 74, .60), (5.0, 72, .36),
    (8.1, 67, .48), (10.2, 64, .37),
    (14.0, 69, .62), (15.5, 72, .47), (17.4, 76, .35),
    (21.6, 74, .52), (24.0, 69, .29),
    (32.2, 64, .23), (38.9, 65, .18), (50.8, 67, .21), (57.2, 64, .18),
    (63.2, 69, .52), (64.8, 74, .50), (66.8, 72, .34),
    (70.7, 67, .39), (73.0, 64, .24),
    (76.6, 69, .36), (79.1, 72, .29), (84.0, 71, .34), (87.3, 67, .24),
    (91.7, 64, .33), (93.4, 67, .25),
    (96.7, 69, .58), (98.1, 74, .49), (100.5, 76, .39),
    (105.0, 71, .42), (107.5, 67, .31),
    (112.6, 65, .40), (115.1, 67, .30), (118.8, 69, .40), (121.4, 74, .32),
]


def ease(x):
    """Raised cosine joining two gains without a discontinuity."""
    return .5 - .5 * cos(pi * max(0.0, min(1.0, x)))


def hz(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def add_pad(left, right, start, hold, pitch, volume, pan, voice):
    # A slightly detuned secondary partial gives the sustained notes stereo motion.
    offset = round(start * RATE)
    length = min(round((hold + 2.15) * RATE), len(left) - offset)
    step = tau * hz(pitch) / RATE
    partial = step * (1.0019 if voice % 2 else .9984)
    phase = .63 * (voice + 1)
    attack = 1.45 + voice * .11
    l_gain = sqrt((1 - pan) / 2)
    r_gain = sqrt((1 + pan) / 2)
    for i in range(length):
        t = i / RATE
        if t < attack:
            env = ease(t / attack)
        elif t > hold:
            env = ease((hold + 2.15 - t) / 2.15)
        else:
            env = 1.0
        angle = i * step + phase
        body = sin(angle) + .12 * sin(2 * angle) + .038 * sin(3 * angle + phase)
        halo = .14 * sin(i * partial - phase)
        weight = volume * env * (.94 + .06 * sin(.9 * t + phase))
        index = offset + i
        left[index] += weight * l_gain * (body + halo)
        right[index] += weight * r_gain * (body - halo)


def add_key(left, right, start, pitch, strength, pan):
    offset = round(start * RATE)
    length = min(round(3.65 * RATE), len(left) - offset)
    step = tau * hz(pitch) / RATE
    l_gain = sqrt((1 - pan) / 2)
    r_gain = sqrt((1 + pan) / 2)
    for i in range(length):
        t = i / RATE
        onset = ease(t / .075)
        tail = ease((3.65 - t) / .65)
        phase = i * step
        body = exp(-1.58 * t) * sin(phase)
        overtone = exp(-3.70 * t) * (.21 * sin(phase * 2.002) + .08 * sin(phase * 3.006 + .3))
        sample = strength * onset * tail * (body + overtone)
        index = offset + i
        left[index] += sample * l_gain
        right[index] += sample * r_gain
        # Two very quiet taps soften the decay. Both are derived from this note.
        for delay, echo in ((4752, .105), (10584, .035)):
            if index + delay < len(left):
                left[index + delay] += sample * r_gain * echo
                right[index + delay] += sample * l_gain * echo


def synthesize(path):
    left = array("f", [0]) * (RATE * SECONDS)
    right = array("f", [0]) * len(left)
    for start, hold, pitches, level in CHORDS:
        for voice, pitch in enumerate(pitches):
            pan = (0, -.35, .33, -.18, .22)[voice]
            volume = level * (.070, .040, .037, .030, .033)[voice]
            add_pad(left, right, start, hold, pitch, volume, pan, voice)
    for i, (start, pitch, level) in enumerate(KEYS):
        add_key(left, right, start, pitch, level * .080, -.28 if i % 2 else .25)

    with wave.open(str(path), "wb") as target:
        target.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for start in range(0, len(left), RATE):
            block = array("h")
            for i in range(start, start + RATE):
                t = i / RATE
                gain = ease(t / 2.7) * ease((SECONDS - t - .1) / 7.7)
                # Keep motion especially quiet while the command and guest reply are displayed.
                if 24 < t < 64:
                    gain *= 1.0 - .23 * min(ease((t - 24) / 2), ease((64 - t) / 2))
                if 43 < t < 49:
                    gain *= 1.0 - .17 * min(ease((t - 43) / 2), ease((49 - t) / 2))
                for channel in (left, right):
                    block.append(round(channel[i] * gain * 32767))
            if sys.byteorder != "little":
                block.byteswap()
            target.writeframesraw(block.tobytes())


def ffmpeg(*args, capture=False):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-y", *map(str, args)],
        check=True, text=True, capture_output=capture,
    )


def prepare_master(raw, master):
    measurement = ffmpeg(
        "-i", raw, "-af", "loudnorm=print_format=json", "-f", "null", "-", capture=True,
    ).stderr
    measured = re.search(r'"input_i"\s*:\s*"(-?\d+(?:\.\d+)?)"', measurement)
    if measured is None:
        raise ValueError("Could not measure source loudness")
    gain = TARGET_LUFS - float(measured[1])
    ffmpeg("-loglevel", "error", "-i", raw, "-af", f"volume={gain:.2f}dB",
           "-ar", 48000, "-c:a", "pcm_s24le", "-fflags", "+bitexact", master)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--silent-video", type=Path, default=RECORDINGS / f"{STEM}.mp4")
    parser.add_argument("--output-dir", type=Path, default=RECORDINGS)
    args = parser.parse_args()
    silent = args.silent_video.resolve(strict=True)
    if sha256(silent.read_bytes()).hexdigest() != SILENT_SHA256:
        raise ValueError("Use the byte-matched reviewed 2:08 silent MP4 as input")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / f"{STEM}-music.mp4"
    master = args.output_dir / "qnx-pilot-board-score.wav"
    if output.resolve() == silent:
        raise ValueError("The scored output must differ from the silent input")
    with TemporaryDirectory(dir=args.output_dir) as temporary:
        work = Path(temporary)
        raw = work / "raw.wav"
        wav = work / master.name
        mux = work / output.name
        synthesize(raw)
        prepare_master(raw, wav)
        ffmpeg("-loglevel", "error", "-i", silent, "-i", wav,
               "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "192k", "-metadata:s:a:0", "handler_name=Original instrumental score",
               "-map_metadata", "-1", "-movflags", "+faststart", mux)
        mux.replace(output)
        wav.replace(master)
    for path in (output, master):
        print(sha256(path.read_bytes()).hexdigest(), path)


if __name__ == "__main__":
    main()

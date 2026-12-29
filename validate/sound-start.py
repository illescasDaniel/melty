#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Does the sound of a file start when it should, and does melt say when something is wrong?

  validate/sound-start.py PREFIX [WORKDIR]

Sound: files whose sound starts later than their picture (5 ms to 5 s), whole and cut, against FFmpeg's decoded samples placed at
their timestamps; clips with another sample rate, against FFmpeg's resampler; mono from files without a channel layout.
melt: exit codes and messages for wrong names, values and files, and the end of the encoding.
Needs python3 with numpy; no graphics card and no display. The MP3 files need an `ffmpeg` in PATH with libmp3lame and are left out
otherwise. Generated media; takes under a minute. Prints WRONG for what is wrong and exits with 1 then.
"""
import os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

if len(sys.argv) < 2:
    sys.exit("usage: sound-start.py PREFIX [WORKDIR]")
prefix = os.path.realpath(sys.argv[1])
work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.realpath(__file__)), "../build/sound-start")
os.makedirs(work, exist_ok=True)
os.chdir(work)
MLT = f"{prefix}/share/mlt-7"
ENV = {**{k: v for k, v in os.environ.items() if k not in ("MLT_REPOSITORY", "DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")},
       "MLT_DATA": MLT, "MLT_PROFILES_PATH": f"{MLT}/profiles"}
RATE, bad = 48000, 0
pool = ThreadPoolExecutor(2)


def run(*args, timeout=30):
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ENV, timeout=timeout)
        return r.returncode, r.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return "hangs", ""


def ffmpeg(*args, tool=f"{prefix}/bin/ffmpeg"):
    return subprocess.run([tool, "-v", "error", "-y", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True).stdout


def melt(*args, **keys):
    return run(f"{prefix}/bin/melt", *args, **keys)


def report(name, text, wrong):
    global bad
    bad += bool(wrong)
    print(f"{name:34} {text}" + ("  WRONG" if wrong else ""), flush=True)


def samples(data, channels=2):
    return np.frombuffer(data, "<f4").reshape(-1, channels).astype(float)


def rendered(file, start, frames, fps, out, *extra):
    if os.path.exists(out):
        os.truncate(out, 0)
    melt("-profile", {30: "atsc_720p_30", 60: "atsc_720p_60", 24: "atsc_720p_24", 29.97: "atsc_720p_2997"}[fps], file, f"in={start}", f"out={start + frames - 1}",
         "-consumer", f"avformat:{out}", "video_off=1", "vn=1", "acodec=pcm_f32le", f"ar={RATE}", "real_time=-1", *(extra or ["channels=2"]))
    return samples(ffmpeg("-i", out, "-f", "f32le", "-")) if os.path.getsize(out) else np.zeros((0, 2))


def first(file, stream):
    """The time of the first sample or picture, as FFmpeg decodes it."""
    text = subprocess.run([f"{prefix}/bin/ffprobe", "-v", "error", "-select_streams", stream, "-read_intervals", "%+8", "-show_entries", "frame=pts_time",
                           "-of", "csv=p=0", file], stdout=subprocess.PIPE, text=True).stdout
    return float(text.split()[0].strip(","))


def decibel(x):
    return 10 * np.log10(np.mean(x**2) + 1e-20)


def compare(got, want, tolerance, priming=0):
    """The delay of got in samples (smallest error), the error there in dB relative to want, and the level where want is silent."""
    n = min(len(got), len(want))
    if n < 1000:
        return None, 0, 0
    best = None
    for lag in range(-tolerance, tolerance + 1):
        a, b = max(lag, 0), max(-lag, 0)
        g, w = got[a : n - b], want[b : n - a]
        e = decibel(g - w) - decibel(w)
        if best is None or e < best[1] - 1e-9:
            best = lag, e
    quiet = np.all(want[:n] == 0, axis=1)
    quiet[-1] = False
    edge = int(np.argmin(quiet)) - tolerance - priming  # the silence before the sound
    return *best, decibel(got[:edge]) if edge > 0 else -200


# 1. Sound that starts later than the picture
ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=8:seed=6:r=48000:a=0.3", "-af", "lowpass=6000", "-ac", "2", "-c:a", "pcm_s16le", "noise.wav")
ffmpeg("-f", "lavfi", "-i", "testsrc2=s=160x96:r=30:d=8,format=yuv420p", "-c:v", "mpeg4", "-bf", "2", "-g", "60", "picture.mkv")
CODECS = {"pcm": ["pcm_s16le"], "aac": ["aac", "-b:a", "320k"], "opus": ["libopus", "-b:a", "320k"], "mp3": ["libmp3lame", "-b:a", "320k"]}
lame = subprocess.run("ffmpeg -hide_banner -encoders 2>&1 | grep -q libmp3lame", shell=True).returncode == 0
if not lame:
    del CODECS["mp3"]
    print("no ffmpeg with libmp3lame in PATH: MP3 is not checked")
OFFSETS = [0.005, 0.021, 0.1, 0.5, 1, 5]


def late(job):
    codec, ext, offset = job
    file = f"{codec}-{offset}.{ext}"
    ffmpeg("-i", "picture.mkv", "-itsoffset", str(offset), "-i", "noise.wav", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", *CODECS[codec], "-t", "8", file,
           tool="ffmpeg" if codec == "mp3" else f"{prefix}/bin/ffmpeg")
    begin = round((first(file, "a:0") - first(file, "v:0")) * RATE)
    sound = samples(ffmpeg("-i", file, "-map", "0:a", "-f", "f32le", "-ac", "2", "-"))
    truth = np.concatenate([np.zeros((begin, 2)), sound])
    tolerance = 49 if ext == "mkv" else 1
    out, wrong = [], begin < offset * RATE - 1200
    for fps in (30, 60, 24):
        gap = int(offset * fps)
        for cut in sorted({0, gap // 2, gap, gap + 1, gap + 2 * fps}) if fps == 30 else [gap // 2]:
            at = round(cut * RATE / fps)
            got = rendered(file, cut, fps + (gap - cut if cut < gap else 0), fps, f"{file}-{fps}-{cut}.wav")
            lag, error, silence = compare(got, truth[at:], tolerance + 1, 0 if codec == "pcm" else 1200)
            # A decoder that starts in the middle needs some packets until its sound is exact.
            fail = lag is None or abs(lag) > tolerance or error > (-90 if codec == "pcm" else -25) or silence > -120
            wrong |= fail
            out.append(f"{'' if fps == 30 else f'{fps} fps '}{cut}:{'?' if lag is None or error > -10 else f'{lag:+d}'}" + ("!" if fail else ""))
    return f"{codec} {ext} {offset * 1000:g} ms late", " ".join(out), wrong


print("Late sound. first frame of the cut : samples of 1/48000 s that the sound is late (0 is exact, ! is wrong)")
jobs = [(c, e, o) for c in CODECS for e in ("mp4", "mov", "mkv") for o in OFFSETS if not (c == "opus" and e == "mov") and (o in (0.021, 1) or e != "mov")]
for r in pool.map(late, jobs):
    report(*r)

# 2. Another sample rate: like FFmpeg's resampler, no samples twice
print("Other sample rates. first frame : first sample, difference from FFmpeg in dB")
for rate, ext in ((44100, "wav"), (44100, "m4a"), (22050, "wav"), (96000, "flac")):
    file = f"rate{rate}.{ext}"
    ffmpeg("-f", "lavfi", "-i", f"anoisesrc=d=6:seed=3:r={rate}:a=0.3", "-af", "lowpass=5000", "-ac", "2", *(["-c:a", "pcm_s16le"] if ext == "wav" else []), file)
    out, wrong = [], False
    for fps, cut in ((30, 0), (30, 40), (29.97, 0), (24, 25), (60, 31)):
        exact = round(cut * rate / fps)
        got = rendered(file, cut, int(2 * fps), fps, f"{file}-{fps}-{cut}.wav")
        # The first sample of a cut can be one off. From there on it is FFmpeg's sound to the sample. MLT starts AAC files
        # without their priming, so the first 1024 samples differ.
        skip = 2000 if ext == "m4a" else 0
        best = min((compare(got[skip:RATE], samples(ffmpeg("-i", file, "-af", f"atrim=start_sample={exact + d}", "-ar", str(RATE), "-f", "f32le", "-"))[skip:], 0)[1], d)
                   for d in ((0, -1, 1) if cut else (0,)))
        fail = best[0] > (-140 if ext != "m4a" else -60)
        wrong |= fail
        out.append(f"{fps} fps {cut}:{best[1]:+d},{best[0]:.0f}" + ("!" if fail else ""))
    report(file, " ".join(out), wrong)
# Two parts of a file after each other, from the same producer: the second must not begin with sound of the first.
with open("cuts.mlt", "w") as f:
    f.write('<mlt><profile frame_rate_num="30" frame_rate_den="1" width="160" height="96" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="16" '
            'display_aspect_den="9" progressive="1"/><producer id="a"><property name="resource">rate44100.wav</property></producer>'
            '<playlist><entry producer="a" in="90" out="119"/><entry producer="a" in="0" out="29"/></playlist></mlt>')
melt("cuts.mlt", "-consumer", "avformat:cuts.wav", "video_off=1", "vn=1", "acodec=pcm_f32le", f"ar={RATE}", "channels=2", "real_time=-1")
truth = samples(ffmpeg("-i", "rate44100.wav", "-ar", str(RATE), "-f", "f32le", "-"))
got = samples(ffmpeg("-i", "cuts.wav", "-f", "f32le", "-"))
a, b = compare(got[:RATE], truth[3 * RATE:], 20), compare(got[RATE:2 * RATE], truth, 20)
report("cuts from 44.1 kHz", f"late by {a[0]} and {b[0]}, error {a[1]:.0f} and {b[1]:.0f} dB", a[0] or b[0] or a[1] > -20 or b[1] > -60)

# 3. Files without a channel layout
ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*300*t)|0.4*sin(2*PI*700*t)':s=48000:d=2", "-c:a", "pcm_s16le", "two.wav")
melt("-profile", "atsc_720p_30", "two.wav", "out=29", "-consumer", "avformat:mono.wav", "video_off=1", "vn=1", "acodec=pcm_f32le", f"ar={RATE}", "channels=1", "real_time=-1")
mono = samples(ffmpeg("-i", "mono.wav", "-f", "f32le", "-"), 1)[:RATE // 2, 0]
levels = [20 * np.log10(abs(np.mean(mono * np.exp(-2j * np.pi * f * np.arange(len(mono)) / RATE))) + 1e-9) for f in (300, 700)]
report("mono from two unnamed channels", "300 Hz %.1f dB, 700 Hz %.1f dB" % tuple(levels), min(levels) < -40)

# 4 and 5. Exit codes and messages
ffmpeg("-f", "lavfi", "-i", "testsrc2=s=160x96:r=30:d=2,format=yuv420p", "-i", "noise.wav", "-shortest", "-c:v", "ffv1", "-c:a", "pcm_s16le", "clip.mkv")
HEAD = '<mlt><profile frame_rate_num="30" frame_rate_den="1" width="160" height="96" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="16" display_aspect_den="9" progressive="1"/>'
for name, body in {
    "clip": '<producer id="a"><property name="resource">clip.mkv</property></producer><playlist><entry producer="a" in="0" out="29"/></playlist>',
    "none": '<producer id="a"><property name="resource">clip.mkv</property></producer><playlist><entry producer="a" in="0" out="29"/><entry producer="nope" in="0" out="9"/></playlist>',
    "lost": '<producer id="a"><property name="resource">lost-file.mp4</property><property name="mlt_service">avformat-novalidate</property></producer><playlist><entry producer="a" in="0" out="29"/></playlist>',
    "self": '<producer id="a"><property name="resource">self.mlt</property><property name="mlt_service">xml</property></producer><playlist><entry producer="a" in="0" out="9"/></playlist>',
}.items():
    with open(f"{name}.mlt", "w") as f:
        f.write(HEAD + body + "</mlt>")
FFV1 = ["vcodec=ffv1", "real_time=-1"]
print("melt. what it did")
for name, args, code, words in (
    ("audio encoder that can't start", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "acodec=libopus", "ar=44100"], 1, "libopus|audio"),
    ("... with an=1", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "acodec=libopus", "ar=44100", "an=1"], 0, ""),
    ("frames that are left out", ["color:red", "out=59", "-consumer", "avformat:size.mkv", "vcodec=ffv1", "real_time=2", "an=1"], 0, ""),
    ("f=nosuch", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "f=nosuch"], 1, "nosuch"),
    ("acodec=nosuch", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "acodec=nosuch"], 1, "nosuch"),
    ("vcodec=nosuch", ["clip.mkv", "-consumer", "avformat:x.mkv", "real_time=-1", "vcodec=nosuch"], 1, "nosuch"),
    ("pix_fmt=nosuch", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "pix_fmt=nosuch"], 1, "nosuch"),
    ("channels=0", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "channels=0"], 1, "channels"),
    ("channels=99", ["clip.mkv", "-consumer", "avformat:x.mkv", *FFV1, "channels=99"], 1, "channels"),
    ("width and height", ["clip.mlt", "-consumer", "avformat:size.mkv", *FFV1, "width=320", "height=192"], 0, ""),
    ("qglsl without a display", ["clip.mlt", "-consumer", "qglsl", "0=avformat:x.mkv", "terminate_on_pause=1", "real_time=-1", "0.vcodec=ffv1"], 1, "display|X11"),
    ("-consumer nosuch", ["clip.mkv", "-consumer", "nosuch:x.mkv"], 1, "nosuch"),
    ("-filter nosuch", ["clip.mkv", "-filter", "nosuch", "-consumer", "avformat:x.mkv", *FFV1], 1, "nosuch"),
    ("-attach nosuch", ["clip.mkv", "-attach", "nosuch", "-consumer", "avformat:x.mkv", *FFV1], 1, "nosuch"),
    ("-transition nosuch", ["clip.mkv", "-track", "clip.mkv", "-transition", "nosuch", "-consumer", "avformat:x.mkv", *FFV1], 1, "nosuch"),
    ("-profile nosuch", ["-profile", "nosuch", "clip.mkv", "-consumer", "avformat:x.mkv", *FFV1], 1, "nosuch"),
    ("-nosuchoption", ["clip.mkv", "-nosuchoption", "-consumer", "avformat:x.mkv", *FFV1], 1, "nosuchoption"),
    ("--nosuchoption", ["--nosuchoption"], 1, "nosuchoption"),
    ("a file that is not there", ["lost.mlt", "-consumer", "avformat:x.mkv", *FFV1], 0, "lost-file.mp4"),
    ("an entry without a producer", ["none.mlt", "-consumer", "avformat:x.mkv", *FFV1], 0, "nope"),
    ("a project inside itself", ["self.mlt", "-consumer", "avformat:x.mkv", *FFV1], None, "self.mlt"),
):
    status, log = melt(*args, timeout=20)
    wrong = status != code if code is not None else status not in (0, 1)
    text = f"exit code {status}"
    if words and not re.search(words, log):
        wrong, text = True, text + f", no message with {words}"
    if "avformat:size.mkv" in args and not wrong:
        video = subprocess.run([f"{prefix}/bin/ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=width,height,r_frame_rate,nb_read_frames", "-select_streams",
                                "v", "-of", "csv=p=0", "size.mkv"], stdout=subprocess.PIPE, text=True).stdout.strip()
        text, wrong = f"{text}, {video}", video != ("320,192,30/1,30" if name == "width and height" else "720,576,25/1,60")
    report(name, text, wrong)
print(f"{bad} WRONG" if bad else "all right")
sys.exit(bad > 0)

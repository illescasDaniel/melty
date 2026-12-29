#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Are HLG videos made with movit blended in linear light, and are their colours right?

  validate/hlg.py PREFIX [WORKDIR]

Renders patches of colours and grey ramps in projects like Meltor's and Shotcut's, and compares them with what the BT.2100 and
BT.2020 formulas give: clips alone, half transparent, over each other, over SDR and plain colours, with a processor filter in
between, with a filter on the whole video, projects as clips, and HLG clips in an SDR video. Needs python3 with numpy and an X server (xvfb-run -a works; no graphics card needed).
Prints the difference in steps of 10 bits; 8-bit steps on the way (RGBA) allow more.
"""
import fcntl, os, subprocess, sys
import numpy as np

if len(sys.argv) < 2:
    sys.exit("usage: hlg.py PREFIX [WORKDIR]")
prefix = os.path.realpath(sys.argv[1])
work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.realpath(__file__)), "../build/hlg")
os.makedirs(work, exist_ok=True)
here = os.path.dirname(os.path.realpath(__file__))
gpu = subprocess.run(["bash", "-c", f'[ ! -f "{here}/local.env" ] || . "{here}/local.env"; printf %s "${{MELTY_WORK:-}}"'], stdout=subprocess.PIPE, text=True).stdout
if gpu:  # one job on the graphics card at a time
    lock = open(f"{gpu}/.gpu.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
os.chdir(work)
W, H, PATCH, N = 640, 360, 20, 40
MLT = f"{prefix}/share/mlt-7"
ENV = {**{k: v for k, v in os.environ.items() if k != "MLT_REPOSITORY"}, "MLT_DATA": MLT, "MLT_PROFILES_PATH": f"{MLT}/profiles"}
KIND = {"hlg": (2020, "bt2020nc", "bt2020", "arib-std-b67", (0.2627, 0.0593)), "sdr": (709, "bt709", "bt709", "bt709", (0.2126, 0.0722))}
A, B, C = 0.17883277, 0.28466892, 0.55991073


def light(x):
    x = np.maximum(x, 0)
    return np.where(x <= 0.5, x * x / 3, (np.exp((x - C) / A) + B) / 12)


def signal(y):
    y = np.clip(y, 0, 1)
    return np.where(y <= 1 / 12, np.sqrt(3 * y), A * np.log(np.maximum(12 * y - B, 1e-9)) + C)


TO_2020 = np.array([[0.6274039, 0.3292830, 0.0433131], [0.0690973, 0.9195404, 0.0113623], [0.0163914, 0.0880133, 0.8955953]])
light_709 = lambda x: np.where(x < 0.081, x / 4.5, (np.maximum(x + 0.099, 0) / 1.099) ** (1 / 0.45))
signal_709 = lambda y: np.where(y < 0.018, 4.5 * y, 1.099 * np.maximum(y, 0) ** 0.45 - 0.099)
# A picture in a video of the other kind: greys keep their values, colours get the primaries of the video.
wide = lambda rgb: signal(light(rgb) @ TO_2020.T)
narrow = lambda rgb: signal_709(np.clip(light_709(rgb) @ np.linalg.inv(TO_2020).T, 0, 1))  # what Rec.709 can't show is cut off


def ycc(rgb, kind):
    kr, kb = KIND[kind][4]
    y = rgb @ [kr, 1 - kr - kb, kb]
    return np.stack([64 + 876 * y, 512 + 896 * (rgb[..., 2] - y) / (2 - 2 * kb), 512 + 896 * (rgb[..., 0] - y) / (2 - 2 * kr)])


def ffmpeg(*args, data=None):
    return subprocess.run([f"{prefix}/bin/ffmpeg", "-v", "error", "-y", *args], input=data, stdin=None if data else subprocess.DEVNULL, check=True, stdout=subprocess.PIPE).stdout


def picture(name, kind, seed, ramp):
    """Colours that every step can hold, and greys. Returns their R'G'B'."""
    rng = np.random.default_rng(seed)
    p = rng.random((H // PATCH, W // PATCH, 3))
    p = 0.1 + 0.8 * (0.5 * p + 0.5 * p.mean(axis=2, keepdims=True))
    p[:4] = ramp(np.linspace(0, 1, 4 * (W // PATCH))).reshape(4, -1, 1)
    full = np.kron(np.round(ycc(p, kind)).astype("<u2"), np.ones((1, PATCH, PATCH), "<u2"))
    _, matrix, primaries, transfer, _ = KIND[kind]
    ffmpeg("-f", "rawvideo", "-pix_fmt", "yuv444p10le", "-s", f"{W}x{H}", "-r", "25", "-i", "-", "-vf",
           f"scale=flags=neighbor,format=yuv420p10le,loop={N - 1}:1,setparams=range=tv:color_primaries={primaries}:color_trc={transfer}:colorspace={matrix}",
           "-c:v", "ffv1", "-color_range", "tv", "-colorspace", matrix, "-color_primaries", primaries, "-color_trc", transfer, f"{name}.mkv", data=full.tobytes())
    return p


def read(file):
    raw = ffmpeg("-i", file, "-vf", f"select=eq(n\\,{N // 2}),scale=flags=neighbor,format=yuv444p10le", "-frames:v", "1", "-f", "rawvideo", "-")
    return np.frombuffer(raw, "<u2").reshape(3, H, W).astype(float)[:, PATCH // 2::PATCH, PATCH // 2::PATCH]


def melt(kind, tracks, whole=(), project="project.mlt"):
    """Tracks from the bottom: (what to play, filters). `whole`: filters on all of them together. The lowest one is over a black colour, as in every Shotcut project."""
    space, _, primaries, transfer, _ = KIND[kind]
    prop = lambda ps: "".join(f'<property name="{k}">{v}</property>' for k, v in ps.items())
    blend = lambda i: f'<transition>{prop({"a_track": min(i, 1), "b_track": i + 1, "mlt_service": "movit.overlay", "disable": int(i == 0)})}</transition>'
    source = lambda s: {"resource": s, "mlt_service": "color", "mlt_image_format": "rgba", "length": N} if s.startswith("#") or s == "0" else \
        {"resource": f"{os.getcwd()}/{s}", "mlt_service": {".png": "qimage", ".mlt": "xml"}.get(s[-4:], "avformat-novalidate"), "audio_index": -1, "length": N}
    with open(project, "w") as f:
        f.write(f'''<mlt LC_NUMERIC="C" producer="main"><profile width="{W}" height="{H}" progressive="1" sample_aspect_num="1" sample_aspect_den="1"
 display_aspect_num="16" display_aspect_den="9" frame_rate_num="25" frame_rate_den="1" colorspace="{space}"/>
<producer id="black" in="0" out="{N - 1}">{prop(source("0"))}</producer>
''' + "".join(f'<producer id="p{i}" in="0" out="{N - 1}">{prop(source(s))}' + "".join(f'<filter in="0" out="{N - 1}">{prop(p)}</filter>' for p in filters) + "</producer>\n" for i, (s, filters) in enumerate(tracks)) + f'''
<tractor id="main" in="0" out="{N - 1}">{prop({"shotcut": 1, "shotcut:processingMode": "Linear10GpuCpu", **({"shotcut:colorTransfer": transfer} if kind == "hlg" else {})})}
<track producer="black"/>{"".join(f'<track producer="p{i}"/>' for i in range(len(tracks)))}{"".join(blend(i) for i in range(len(tracks)))}{"".join(f'<filter in="0" out="{N - 1}">{prop(p)}</filter>' for p in whole)}</tractor></mlt>''')
    if os.path.exists("out.mkv"):
        os.replace("out.mkv", "before.mkv")
    r = subprocess.run([f"{prefix}/bin/melt", project, "-consumer", "qglsl", "0=avformat:out.mkv", "terminate_on_pause=1", "real_time=-1", "0.mlt_image_format=yuv420p10",
                        "0.an=1", "0.vcodec=ffv1", "0.pix_fmt=yuv420p10le", *([f"0.color_primaries={primaries}", f"0.color_trc={transfer}"] if kind == "hlg" else [])],
                       env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    if not os.path.exists("out.mkv"):
        sys.exit(r.stdout)
    return read("out.mkv")


bad = 0


def report(name, got, rgb, limit, kind="hlg"):
    global bad
    d = np.abs(got - ycc(rgb, kind))
    bad += (wrong := bool(d.max() > limit))
    print(f"{name:52} mean {d.mean():5.2f}  max {d.max():4.0f}  greys {d[:, :4].max():4.0f}  (at most {limit}) {'WRONG' if wrong else ''}", flush=True)


opacity = lambda x: {"mlt_service": "movit.opacity", "opacity": x}
on_cpu = {"mlt_service": "qtcrop", "rect": f"0 0 {W} {H} 1", "radius": 0, "color": "#00000000"}  # RGBA with 8 bits, in and out
one = picture("one.mkv"[:-4], "hlg", 1, lambda x: x)
two = picture("two", "hlg", 2, lambda x: x[::-1])
sdr = picture("sdr", "sdr", 3, lambda x: x)
dark = picture("dark", "hlg", 4, lambda x: x * 0.08)  # a step of 10 bits is as small as half-float numbers get
over = lambda a, b, k: signal((1 - k) * light(a) + k * light(b))

report("a clip", melt("hlg", [("one.mkv", [opacity(1)])]), one, 2)
report("a dark clip", melt("hlg", [("dark.mkv", [opacity(1)])]), dark, 2)
report("a clip, and a filter on the whole video", melt("hlg", [("one.mkv", [])], [opacity(1)]), one, 2)
report("an SDR clip, and a filter on the whole video", melt("hlg", [("sdr.mkv", [])], [opacity(1)]), wide(sdr), 3)
melt("hlg", [("one.mkv", [opacity(1)])], project="inner.mlt")
report("a project as a clip, with a filter", melt("hlg", [("inner.mlt", [opacity(1)])]), one, 3)
report("a clip over a plain colour", melt("hlg", [("#ff808080", []), ("one.mkv", [opacity(1)])]), one, 2)
report("a clip over an SDR clip", melt("hlg", [("sdr.mkv", []), ("one.mkv", [opacity(1)])]), one, 2)
report("half faded to black", melt("hlg", [("one.mkv", [{"mlt_service": "movit.opacity", "opacity": 0.5, "alpha": 1}])]), signal(light(one) / 2), 3)
for k in (0.5, 0.2):
    report(f"a clip over another one, opacity {k}", melt("hlg", [("one.mkv", []), ("two.mkv", [opacity(k)])]), over(one, two, k), 3)
report("white over black, opacity 0.5", melt("hlg", [("#ff000000", []), ("#ffffffff", [opacity(0.5)])]), over(one * 0, one * 0 + 1, 0.5), 3)
report("a processor filter, then movit", melt("hlg", [("one.mkv", [on_cpu, opacity(1)])]), one, 8)
report("movit, a processor filter, movit", melt("hlg", [("one.mkv", [opacity(1), on_cpu, opacity(1)])]), one, 8)
report("an SDR clip", melt("hlg", [("sdr.mkv", [opacity(1)])]), wide(sdr), 3)
rgb8 = np.kron(np.round(sdr * 255).astype("u1"), np.ones((PATCH, PATCH, 1), "u1"))
ffmpeg("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-i", "-", "sdr.png", data=rgb8.tobytes())
report("an SDR image", melt("hlg", [("one.mkv", []), ("sdr.png", [opacity(1)])]), wide(sdr), 8)
report("SDR video: a clip", melt("sdr", [("sdr.mkv", [opacity(1)])]), sdr, 2, "sdr")
report("SDR video: an HLG clip", melt("sdr", [("one.mkv", [opacity(1)])]), narrow(one), 4, "sdr")
report("SDR video: an HLG clip over an SDR clip", melt("sdr", [("sdr.mkv", []), ("one.mkv", [opacity(1)])]), narrow(one), 4, "sdr")
report("SDR video: an HLG clip over a plain colour", melt("sdr", [("#ff808080", []), ("one.mkv", [opacity(1)])]), narrow(one), 4, "sdr")
report("SDR video: an SDR clip over an HLG clip", melt("sdr", [("one.mkv", []), ("sdr.mkv", [opacity(1)])]), sdr, 3, "sdr")
report("SDR video: an HLG clip, a filter on the whole video", melt("sdr", [("one.mkv", [])], [opacity(1)]), narrow(one), 4, "sdr")
sys.exit(1 if bad else 0)

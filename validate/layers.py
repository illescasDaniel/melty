#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Does movit put layers where and as strong as the project says, and does every clip keep its own colours?

  validate/layers.py PREFIX [WORKDIR]

Renders plain colours and small clips with movit.rect (opacity, percentages, keyframes, size 0), the colour of the shadow of
movit.rounded_shadow, clips of BT.601 and Rec. 709 after each other with one filter on all of them, and movit filters where there
is no OpenGL, which must not crash. Needs python3 with numpy and an X server (xvfb-run -a works; no graphics card needed).
Prints R'G'B' from 0 to 255: what comes out, what is right, and the largest difference.
"""
import fcntl, os, subprocess, sys, time
import numpy as np

if len(sys.argv) < 2:
    sys.exit("usage: layers.py PREFIX [WORKDIR]")
prefix = os.path.realpath(sys.argv[1])
work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.realpath(__file__)), "../build/layers")
os.makedirs(work, exist_ok=True)
here = os.path.dirname(os.path.realpath(__file__))
gpu = subprocess.run(["bash", "-c", f'[ ! -f "{here}/local.env" ] || . "{here}/local.env"; printf %s "${{MELTY_WORK:-}}"'], stdout=subprocess.PIPE, text=True).stdout
if gpu:  # one job on the graphics card at a time
    lock = open(f"{gpu}/.gpu.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
os.chdir(work)
W, H, N = 320, 180, 12
MLT = f"{prefix}/share/mlt-7"
ENV = {**{k: v for k, v in os.environ.items() if k != "MLT_REPOSITORY"}, "MLT_DATA": MLT, "MLT_PROFILES_PATH": f"{MLT}/profiles"}
A, B, C = 0.17883277, 0.28466892, 0.55991073
sdr = lambda y: 255 * np.where(y < 0.018, 4.5 * y, 1.099 * y ** 0.45 - 0.099)  # light to R'G'B'
hlg = lambda y: 255 * np.where(y <= 1 / 12, np.sqrt(3 * y), A * np.log(np.maximum(12 * y - B, 1e-9)) + C)


def ffmpeg(*args, data=None):
    return subprocess.run([f"{prefix}/bin/ffmpeg", "-v", "error", "-y", *args], input=data, stdin=None if data else subprocess.DEVNULL, check=True, stdout=subprocess.PIPE).stdout


def bars(name, matrix, coefficients, full=False):
    """Four bars with the same R'G'B' in every file."""
    kr, kb = coefficients
    rgb = np.repeat(np.array(BARS)[None], H, 0).repeat(W // len(BARS), 1) / 255
    y = rgb @ [kr, 1 - kr - kb, kb]
    s = (0, 255, 255) if full else (16, 219, 224)
    planes = np.round(np.stack([s[0] + s[1] * y, 128 + s[2] * (rgb[..., 2] - y) / (2 - 2 * kb), 128 + s[2] * (rgb[..., 0] - y) / (2 - 2 * kr)])).astype("u1")
    tag = "pc" if full else "tv"
    ffmpeg("-f", "rawvideo", "-pix_fmt", "yuv444p", "-color_range", tag, "-s", f"{W}x{H}", "-r", "25", "-i", "-", "-vf",
           f"scale=flags=neighbor:in_range={tag}:out_range={tag},format=yuv420p,loop={N - 1}:1,setparams=range={tag}:color_primaries=bt709:color_trc=bt709:colorspace={matrix}",
           "-c:v", "ffv1", "-color_range", tag, "-colorspace", matrix, "-color_primaries", "bt709", "-color_trc", "bt709", name, data=planes.tobytes())


def project(tracks, whole=(), wide=False, lowest=False, name="project.mlt"):
    """Tracks from the bottom: (what to play, filters); more than one thing is played one after the other. `lowest`: the lowest one is blended with a black below it, too."""
    prop = lambda ps: "".join(f'<property name="{k}">{v}</property>' for k, v in ps.items())
    filters = lambda fs: "".join(f"<filter>{prop(f)}</filter>" for f in fs)
    source = lambda s: {"resource": s, "mlt_service": "color", "mlt_image_format": "rgba", "length": N} if s.startswith("#") or s == "0" else \
        {"resource": f"{os.getcwd()}/{s}", "mlt_service": "xml" if s.endswith(".mlt") else "avformat-novalidate", "audio_index": -1, "length": N}
    out, length = "", 0
    for i, (sources, fs) in enumerate(tracks):
        sources = [sources] if isinstance(sources, str) else sources
        length = max(length, N * len(sources))
        out += "".join(f'<producer id="p{i}_{k}">{prop(source(s))}{filters(fs)}</producer>' for k, s in enumerate(sources))
        out += f'<playlist id="t{i}">' + "".join(f'<entry producer="p{i}_{k}" in="0" out="{N - 1}"/>' for k in range(len(sources))) + "</playlist>\n"
    with open(name, "w") as f:
        f.write(f'''<mlt LC_NUMERIC="C" producer="main"><profile width="{W}" height="{H}" progressive="1" sample_aspect_num="1" sample_aspect_den="1"
 display_aspect_num="16" display_aspect_den="9" frame_rate_num="25" frame_rate_den="1" colorspace="{2020 if wide else 709}"/>
<producer id="black" in="0" out="{length - 1}">{prop({**source(BLACK if lowest else "0"), "length": length})}</producer>
{out}<tractor id="main" in="0" out="{length - 1}">{prop({"shotcut": 1, "shotcut:processingMode": "Linear10GpuCpu", **({"shotcut:colorTransfer": "arib-std-b67"} if wide else {})})}
<track producer="black"/>{"".join(f'<track producer="t{i}"/>' for i in range(len(tracks)))}''' + "".join(
            f'<transition>{prop({"a_track": min(i, 1), "b_track": i + 1, "mlt_service": "movit.overlay", "always_active": 1, "disable": int(i == 0 and not lowest)})}</transition>' for i in range(len(tracks))) + f"{filters(whole)}</tractor></mlt>")
    return name


def melt(file, consumer, *args):
    if os.path.exists("out.mkv"):
        os.replace("out.mkv", "before.mkv")
    return subprocess.run([f"{prefix}/bin/melt", file, "-consumer", *consumer, "terminate_on_pause=1", *args], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)


def render(tracks, whole=(), wide=False, lowest=False, args=("real_time=-1",)):
    """All frames as R'G'B' [frame, y, x, colour]."""
    r = melt(project(tracks, whole, wide, lowest), ["qglsl", "0=avformat:out.mkv"], *args, "0.mlt_image_format=yuv420p10", "0.an=1", "0.vcodec=ffv1", "0.pix_fmt=yuv420p10le",
             *(["0.color_primaries=bt2020", "0.color_trc=arib-std-b67"] if wide else []))
    if r.returncode or not os.path.exists("out.mkv"):
        sys.exit(f"melt: exit code {r.returncode}\n{r.stdout}")
    y, u, v = np.frombuffer(ffmpeg("-i", "out.mkv", "-vf", "scale=flags=neighbor,format=yuv444p10le", "-f", "rawvideo", "-"), "<u2").reshape(-1, 3, H, W).astype(float).transpose(1, 0, 2, 3)
    kr, kb = (0.2627, 0.0593) if wide else (0.2126, 0.0722)
    y, u, v = (y - 64) / 876, (u - 512) / 896, (v - 512) / 896
    red, blue = y + v * (2 - 2 * kr), y + u * (2 - 2 * kb)
    return 255 * np.stack([red, (y - kr * red - kb * blue) / (1 - kr - kb), blue], axis=3)


bad = 0


def line(name, got, want, difference, limit):
    global bad
    bad += (wrong := bool(difference > limit))
    print(f"{name:66} {got:>15} {want:>15}  {difference:5.1f}  (at most {limit}) {'WRONG' if wrong else ''}", flush=True)


def report(name, video, *points, limit=2):
    """points: (frame, x, y, right R'G'B'). Prints the worst one."""
    worst = max(((video[f, y - 2:y + 3, x - 2:x + 3].mean(axis=(0, 1)), np.broadcast_to(want, 3)) for f, x, y, want in points), key=lambda p: np.abs(p[0] - p[1]).max())
    text = lambda c: " ".join(f"{abs(round(float(v))):.0f}" for v in c)
    line(name, text(worst[0]), text(worst[1]), np.abs(worst[0] - worst[1]).max(), limit)


movit = lambda name, **props: {"mlt_service": f"movit.{name}", **props}
opacity = lambda x: movit("opacity", opacity=x)
rect = lambda r, **props: movit("rect", rect=r, **props)
BLACK, WHITE, RED, BLUE = "#ff000000", "#ffffffff", "#ffff0000", "#ff0000ff"
BARS = [(192, 48, 32), (48, 160, 64), (48, 64, 192), (128, 128, 128)]
INSIDE, OUTSIDE = (100, 75), (250, 150)  # of the rectangle 50 50 100 50
over_black = lambda f: render([(BLACK, []), (WHITE, f)])

for o, light in (("0.5", 0.5), ("0", 0), ("1", 1), ("50%", 0.5)):
    report(f"movit.rect, opacity {o}", over_black([rect(f"50 50 100 50 {o}")]), (5, *INSIDE, sdr(light)), (5, *OUTSIDE, 0))
report("movit.rect without an opacity is opaque", over_black([rect("50 50 100 50")]), (5, *INSIDE, 255), (5, *OUTSIDE, 0))
report("also with keyframes, smooth ones too", over_black([rect("0~=50 50 100 50;5~=40 50 110 50;9=50 50 100 50")]), *((f, *INSIDE, 255) for f in range(N)))
report("keyframes of the opacity", over_black([rect("0=50 50 100 50 0;10=50 50 100 50 1")]), *((f, *INSIDE, sdr(f / 10)) for f in range(11)))
report("a keyframe without an opacity is opaque next to one with", over_black([rect("0=50 50 100 50;10=50 50 100 50 0")]), *((f, *INSIDE, sdr(1 - f / 10)) for f in range(11)))
report("keyframes that loop", over_black([rect("0=50 50 100 50 0;4=50 50 100 50;8=50 50 100 50 0;loop")]), (0, *INSIDE, 0), (4, *INSIDE, 255), (8, *INSIDE, 0), (10, *INSIDE, sdr(0.5)))
report("opacity of movit.rect 0.5 and of movit.opacity 0.5", over_black([rect("50 50 100 50 0.5"), opacity(0.5)]), (5, *INSIDE, sdr(0.25)))
report("a layer that is half transparent, opacity 0.5", render([(BLACK, []), ("#80ffffff", [rect("50 50 100 50 0.5")])]), (5, *INSIDE, sdr(128 / 255 / 2)))
report("the lowest layer over black, opacity 0.5", render([(WHITE, [rect("50 50 100 50 0.5")])], lowest=True), (5, *INSIDE, sdr(0.5)), (5, *OUTSIDE, 0))
report("HLG video: opacity 0.5", render([(BLACK, []), (WHITE, [rect("50 50 100 50 0.5")])], wide=True), (5, *INSIDE, hlg(0.5)), (5, *OUTSIDE, 0))

report("movit.rect with percentages", render([(BLUE, []), (RED, [rect("50% 50% 50% 50% 1")])]), (5, 50, 45, (0, 0, 255)), (5, 200, 120, (255, 0, 0)))
report("percentages, keyframes, opacity", over_black([rect("0=0% 0% 50% 50% 100%;10=50% 50% 50% 50% 0%")]), (0, 40, 40, 255), (0, 200, 120, 0), (5, 100, 60, sdr(0.5)), (10, 200, 120, 0))

report("a layer that grows from size 0 is not there in the first frame", over_black([rect("0=0 0 0 0 1;10=0 0 320 180 1")]), (0, 160, 90, 0), (1, 160, 90, 0), (1, 8, 6, 255), (10, 160, 90, 255))
for r in ("0 0 320 0 1", "0 0 0 180 1", "10 10 0.3 100 1", "0 0 -20 -20 1", "0 0 1 1 1"):
    report(f"nothing in a rectangle of size 0: {r}", over_black([rect(r)]), (5, 160, 90, 0), (5, 14, 60, 0))
report("the same with distort", over_black([rect("0 0 320 0 1", distort=1)]), (5, 160, 90, 0), (5, 14, 60, 0))

for wide in (False, True):
    for grey in (128, 64):
        shadow = movit("rounded_shadow", rect="20 50 100 50 1", radius=0, shadow_color=f"#ff{grey:02x}{grey:02x}{grey:02x}", shadow_radius=0, shadow_x=150, shadow_y=0)
        report(f"{'HLG' if wide else 'SDR'} video: a shadow with the grey {grey}", render([(WHITE, []), (RED, [rect("20 50 100 50 1"), shadow])], wide=wide), (5, 220, 75, grey), (5, 145, 75, 255))

bars("709.mkv", "bt709", (0.2126, 0.0722))
bars("601.mkv", "smpte170m", (0.299, 0.114))
bars("full.mkv", "bt709", (0.2126, 0.0722), full=True)
order = ["709.mkv", "601.mkv", "full.mkv", "709.mkv"]
right = [(N * k + f, 80 * b + 40, 90, BARS[b]) for k in range(len(order)) for f in (1, 6) for b in range(4)]
report("clips with other matrices and ranges, a filter on each", render([(order, [opacity(1)])]), *right, limit=4)
report("the same, a filter on the whole video", render([(order, [])], [opacity(1)]), *right, limit=4)
length = N
project([(order, [])], name="inner.mlt")
N = length * len(order)
report("the same as a project in a project, with a filter", render([("inner.mlt", [opacity(1)])]), *right, limit=4)
N = length


# With all keyframes written as text in every frame, 100 frames took 6 s, also of the sound alone.
N = 5000
many = project([(WHITE, [rect(";".join(f"{i}={i % 7} {i % 5} 300 160 1" for i in range(N)))])], name="many.mlt")
start = time.monotonic()
melt(many, ["avformat:many.wav"], "real_time=-1", "vn=1", "video_off=1", "out=99")
took, N = time.monotonic() - start, length
line("100 frames of sound under 5000 keyframes, seconds", f"{took:.1f}", "short", took, 2)


def survives(name, r, message):
    """An error, which is not a crash, and a melt that says so."""
    ok = r.returncode == 1 and message in r.stdout
    line(name, "crash" if r.returncode < 0 else "ok" if ok else f"exit code {r.returncode}" if r.returncode != 1 else "no message", "ok", 1 - ok, 0)


# Nothing can convert to movit here: an error in the log, but no crash and no picture out of wrong memory.
W, H = 1920, 1080  # so much that reading it from a wrong place is noticed
survives("movit filters without OpenGL", melt(project([(WHITE, [rect("50 50 100 50 0.5"), opacity(1)])]), ["avformat:out.mkv"], "real_time=-1", "an=1", "vcodec=ffv1"), "use -consumer qglsl")
survives("movit.overlay without OpenGL", melt(project([("709.mkv", []), (WHITE, [])]), ["avformat:out.mkv"], "real_time=-1", "an=1", "vcodec=ffv1"), "use -consumer qglsl")
survives("the same with real_time=2", melt(project([("709.mkv", []), (WHITE, [])]), ["avformat:out.mkv"], "real_time=2", "an=1", "vcodec=ffv1"), "use -consumer qglsl")
for n in (2, -2, -4):
    survives(f"movit in threads that have no OpenGL: real_time={n}", melt(project([(WHITE, [])]), ["qglsl", "0=avformat:out.mkv"], f"real_time={n}", "0.an=1", "0.vcodec=ffv1"), "OpenGL")
sys.exit(1 if bad else 0)

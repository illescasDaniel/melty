#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Is it the right picture, in the right shape and colours, and of the right file?

  validate/pictures.py PREFIX [WORKDIR]

Time: clips whose pictures carry their number, with constant, low and variable frame rates, played and cut, against the timestamps in the
file. At any moment the last picture that has begun is shown. Between the evenly spaced pictures of video from 23.976 fps on, the
next one may come up to half a source frame early: the nearest picture is shown.
Colours: RGB video against FFmpeg. Shape: rotated clips with non-square pixels. Names: files with ? = % in their names.
Needs python3 with numpy; no graphics card and no display. The H.264 files need an `ffmpeg` in PATH with libx264 and are left out
otherwise. Generated media; takes under a minute. Prints WRONG for what is wrong and exits with 1 then.
"""
import math, os, random, re, shutil, subprocess, sys, tempfile
from fractions import Fraction
import numpy as np

if len(sys.argv) < 2:
    sys.exit("usage: pictures.py PREFIX [WORKDIR]")
P = os.path.realpath(sys.argv[1])
W = os.path.realpath(sys.argv[2]) if len(sys.argv) > 2 else tempfile.mkdtemp()
os.makedirs(W, exist_ok=True)
os.chdir(W)
FF, MELT = P + "/bin/ffmpeg", P + "/bin/melt"
ENV = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "MLT_DATA": P + "/share/mlt-7", "MLT_PROFILES_PATH": P + "/share/mlt-7/profiles"}
ENV.pop("MLT_REPOSITORY", None)
bad = 0

def ff(*args, exe=FF, **kw):
    r = subprocess.run([exe, "-v", "error", "-nostdin" if "input" not in kw else "-hide_banner", "-y", *map(str, args)], capture_output=True, **kw)
    if r.returncode:
        sys.exit("ffmpeg failed: " + r.stderr.decode()[-500:])
    return r.stdout

def melt(*args, timeout=60):
    try:
        r = subprocess.run([MELT, *map(str, args)], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        return r.returncode, r.stderr.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return "hangs", ""

def row(name, text, wrong):
    global bad
    bad += bool(wrong)
    print(f"{name:34}{text}{'  WRONG' if wrong else ''}", flush=True)

w, h = 160, 32  # eight bars of 20 pixels: the bits of the picture's number

def numbered(n):
    bits = (np.arange(n)[:, None] >> np.arange(8)) & 1
    return np.repeat(np.repeat((bits * 200 + 20).astype(np.uint8), 20, 1)[:, None, :], h, 1).tobytes()

def clip(name, times, *codec, exe=FF, r=30, tb="1/30000"):
    """A clip with one numbered picture at each of the times. Its header says r fps."""
    if not os.path.exists(name):
        def t(a, b):  # a tree, FFmpeg limits the depth
            return f"{times[a]:.7f}" if b - a == 1 else f"if(lt(N,{(a + b) // 2}),{t(a, (a + b) // 2)},{t((a + b) // 2, b)})"
        ff("-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", r, "-i", "-", "-vf", f"settb={tb},setpts='({t(0, len(times))})/TB',format=yuv420p",
           "-fps_mode", "passthrough", "-enc_time_base", tb, *codec, name, exe=exe, input=numbered(len(times)))

def rate(name, fps, n, *codec, exe=FF):
    """A clip with a constant frame rate."""
    if not os.path.exists(name):
        ff("-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", fps, "-i", "-", "-vf", "format=yuv420p", *codec, name, exe=exe, input=numbered(n))

def profile(fps):
    f = Fraction(fps)
    name = f"profile-{f.numerator}-{f.denominator}"
    with open(name, "w") as o:
        o.write(f"description=x\nframe_rate_num={f.numerator}\nframe_rate_den={f.denominator}\nwidth={w}\nheight={h}\nprogressive=1\n"
                "sample_aspect_num=1\nsample_aspect_den=1\ndisplay_aspect_num=5\ndisplay_aspect_den=1\ncolorspace=709\n")
    return name

def shown(name, fps, cuts):
    """The numbers of the pictures that melt shows for these cuts (in, out) of the clip."""
    with open("cuts.mlt", "w") as o:
        o.write(f'<mlt LC_NUMERIC="C"><producer id="c"><property name="resource">{name}</property><property name="mlt_service">avformat</property>'
                '<property name="length">100000</property><property name="out">99999</property></producer><playlist id="p">'
                + "".join(f'<entry producer="c" in="{a}" out="{b}"/>' for a, b in cuts) + "</playlist></mlt>")
    code, log = melt("-profile", profile(fps), "cuts.mlt", "-consumer", "avformat:cuts.nut", "vcodec=rawvideo", "pix_fmt=yuv420p", "an=1", "real_time=-1")
    if code:
        return []
    a = np.frombuffer(ff("-i", "cuts.nut", "-f", "rawvideo", "-pix_fmt", "gray", "-"), np.uint8).reshape(-1, h, w)
    return ((a[:, 8:24].mean(1).reshape(-1, 8, 20)[:, :, 6:14].mean(2) > 120) << np.arange(8)).sum(1).tolist()

def times_of(name):
    out = subprocess.run([P + "/bin/ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time", "-of", "csv=p=0", name],
                         capture_output=True, text=True).stdout
    t = sorted(float(x.strip(",")) for x in out.split())
    return [x - t[0] for x in t]

def last_begun(times, t, tolerance):
    return max([i for i, x in enumerate(times) if x <= t + tolerance], default=0)

# Time
print("Pictures at the right time     project: wrong pictures when played, and when cut")
random.seed(5)
mpeg4 = ["-c:v", "mpeg4", "-bf", 2, "-g", 40, "-q:v", 2]
x264 = ["-c:v", "libx264", "-bf", 3, "-g", 90, "-preset", "fast"]
sys264 = shutil.which("ffmpeg")
if sys264 and b"libx264" not in subprocess.run([sys264, "-v", "quiet", "-encoders"], capture_output=True).stdout:
    sys264 = None
grid, loose = [0.0], [0.0]
while len(grid) < 60:
    grid.append(grid[-1] + random.choice([1, 2, 3, 3, 5]) / 30)
    loose.append(loose[-1] + random.uniform(0.02, 0.2))
still = [i / 30 for i in range(31)] + [4 + i / 30 for i in range(30)]          # a picture that stays for 3 s in an ordinary clip
jitter = [max(0, i / 30 + random.uniform(-.0018, .0018)) for i in range(120)]  # a phone's camera
jitter[0] = 0
F = {}
for name, times in [("grid", grid), ("loose", loose), ("still", still)]:
    F[name + "-mpeg4.mp4"] = (times, mpeg4, FF)
    F[name + "-ffv1.mkv"] = (times, ["-c:v", "ffv1"], FF)
    F[name + "-mjpeg.mov"] = (times, ["-c:v", "mjpeg", "-q:v", 2], FF)
    if sys264:
        F[name + "-h264.mp4"] = F[name + "-h264.mkv"] = (times, x264, sys264)
F["jitter-mpeg4.mp4"] = (jitter, mpeg4, FF)
for name, (times, codec, exe) in F.items():
    clip(name, times, *codec, exe=exe, r=1000 if name[:5] == "loose" else 30)
R = {"0.5 fps": ("1/2", 6, 0), "2 fps": (2, 8, 0), "10 fps": (10, 40, 0), "15 fps": (15, 60, 0), "23.976 fps": ("24000/1001", 90, 1), "24 fps": (24, 90, 1),
     "25 fps": (25, 90, 1), "29.97 fps": ("30000/1001", 120, 1), "30 fps": (30, 120, 1), "50 fps": (50, 200, 1), "59.94 fps": ("60000/1001", 240, 1), "60 fps": (60, 240, 1)}
for name, (fps, n, _) in R.items():
    for c, (x, codec) in enumerate([("mp4", mpeg4), ("mkv", ["-c:v", "ffv1"])]):
        rate(f"rate {name}.{x}", fps, n, *codec)
        F[f"rate {name}.{x}"] = (None, None, None)

for name in F:
    times = times_of(name)
    fps = float(Fraction(R[name[5:-4]][0])) if name[:4] == "rate" else 0
    text, wrong = "", False
    for project in ("30",) if name[:5] == "jitte" else ("30", "60000/1001", "24") if fps < 23 else ("30", "60"):
        p = Fraction(project)
        def right(m):
            """The pictures that are right for frame m of the project."""
            t = m / float(p)
            if name[:5] == "jitte":
                return {min(m, len(times) - 1)}
            if fps > 23:
                return {min(len(times) - 1, math.ceil(t * fps - 0.5 - 1e-6))}
            i = last_begun(times, t, 0.0005)
            ok = {i, last_begun(times, t, 0.004)}  # timestamps are rounded
            # Matroska doesn't say that the rate varies: where the pictures are evenly spaced, the nearest one
            if name in ("grid-ffv1.mkv", "grid-h264.mkv", "still-ffv1.mkv", "still-h264.mkv") and i + 1 < len(times):
                if times[i + 1] - t < 0.5 / 30 + 0.001 and times[i + 1] - times[i] < 1.5 / 30:
                    ok.add(i + 1)
            return ok
        end = int((times[-1] + 0.1) * p)
        cuts = [(a, a + random.choice([0, 0, 1, 7])) for a in random.sample(range(end), min(end, 25))]
        n = []
        for c in ([(0, end)], cuts):
            want = [right(m) for a, b in c for m in range(a, b + 1)]
            got = shown(name, project, c)
            n.append(sum(a not in b for a, b in zip(got, want)) if len(got) == len(want) else "?!")
        text += f" {project}: {n[0]} {n[1]}"
        wrong |= n != [0, 0]
    row(name, text, wrong)

# MLT itself, to ask for one picture
import ctypes
if __name__ == "__main__":
    os.environ.update({k: ENV[k] for k in ("QT_QPA_PLATFORM", "MLT_DATA", "MLT_PROFILES_PATH")})
mlt = ctypes.CDLL(P + "/lib/libmlt-7.so")
for f in "factory_init factory_producer profile_init service_properties producer_service properties_get".split():
    getattr(mlt, "mlt_" + f).restype = ctypes.c_char_p if f == "properties_get" else ctypes.c_void_p
V, C = ctypes.c_void_p, ctypes.c_char_p
mlt.mlt_factory_init(C((P + "/lib/mlt-7").encode()))
RGB, RGBA, YUV422, RGBA64 = 1, 2, 3, 10

def picture(name, fmt=0, prof="colours", service="avformat", force=None):
    """The first picture, as MLT gives it for this format (0: whatever the producer likes), and what it says about it."""
    pr = V(mlt.mlt_profile_init(C(prof.encode())))
    producer = V(mlt.mlt_factory_producer(pr, C(service.encode()), C(name.encode())))
    if not producer.value:
        return None
    frame, buf, f, a, b = V(), V(), ctypes.c_int(fmt), ctypes.c_int(0), ctypes.c_int(0)
    mlt.mlt_service_get_frame(V(mlt.mlt_producer_service(producer)), ctypes.byref(frame), 0)
    mlt.mlt_frame_get_image(frame, ctypes.byref(buf), ctypes.byref(f), ctypes.byref(a), ctypes.byref(b), 0)
    say = {k: (mlt.mlt_properties_get(frame, C(k.encode())) or b"").decode() for k in ("colorspace", "color_primaries", "aspect_ratio", "width", "height")}
    say |= {k: (mlt.mlt_properties_get(producer, C(("meta.media." + k).encode())) or b"").decode() for k in ("sample_aspect_num", "sample_aspect_den")}
    n = {RGB: 3, RGBA: 4, YUV422: 2, RGBA64: 8}.get(f.value, 0) * a.value * b.value
    data = np.frombuffer(ctypes.string_at(buf, n), np.uint16 if f.value == RGBA64 else np.uint8) if n and buf.value else None
    size = (b.value, a.value)
    mlt.mlt_frame_close(frame)
    mlt.mlt_producer_close(producer)
    return f.value, data, size, say

def rgb_of(p, x, y):
    """The colour of a pixel as the frame's own labels say it, 0..255."""
    f, d, (hh, ww), say = p
    if d is None:
        return [-99] * 3
    if f in (RGB, RGBA):
        return d.reshape(hh, ww, -1)[y, x, :3].tolist()
    if f == RGBA64:
        return (d.reshape(hh, ww, 4)[y, x, :3] / 257).tolist()
    d = d.reshape(hh, ww // 2, 4).astype(float)[y, x // 2]
    kr, kb = {601: (.299, .114), 2020: (.2627, .0593), 9: (.2627, .0593)}.get(int(say["colorspace"] or 0), (.2126, .0722))
    Y, u, v = (d[0] - 16) / 219, (d[1] - 128) / 224, (d[3] - 128) / 224
    r, b = Y + 2 * (1 - kr) * v, Y + 2 * (1 - kb) * u
    return [255 * r, 255 * (Y - kr * r - kb * b) / (1 - kr - kb), 255 * b]

# Colours
print("Colours of RGB video           picture: largest difference, as it is and as Y'CbCr")
with open("colours", "w") as o:
    o.write("description=x\nframe_rate_num=30\nframe_rate_den=1\nwidth=1280\nheight=720\nprogressive=1\n"
            "sample_aspect_num=1\nsample_aspect_den=1\ndisplay_aspect_num=16\ndisplay_aspect_den=9\ncolorspace=709\n")
bars = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255), (255, 0, 255), (255, 255, 0), (128, 128, 128), (30, 200, 90)]
for size in ((1280, 720), (320, 180)):  # by its size, a file without a matrix has that of Rec.709 or Rec.601
    src = np.repeat(np.repeat(np.array(bars, np.uint8), size[0] // 8, 0)[None], size[1], 0).tobytes()
    for x, pix, codec in [("mkv", "gbrp", ["ffv1"]), ("mkv", "bgr0", ["ffv1"]), ("mkv", "gbrp10le", ["ffv1"]), ("mkv", "gbrp12le", ["ffv1"]), ("mkv", "gbrp", ["utvideo"]),
                          ("mov", "rgb24", ["qtrle"]), ("mkv", "gbrp", ["libx264rgb", "-pix_fmt", "bgr0", "-qp", 0])]:
        for tag in (["-colorspace", "rgb"], ["-colorspace", "rgb", "-color_primaries", "bt2020"],
                    ["-vf", "setparams=colorspace=unknown", "-color_primaries", "bt2020"])[:1 if codec[0] == "qtrle" else 3]:
            exe = sys264 if codec[0] == "libx264rgb" else FF
            if not exe:
                continue
            name = f"colours {codec[0]} {codec[2] if codec[2:] else pix} {size[0]}{' bt2020' if tag[2:] else ''}{' no matrix' if tag[0] == '-vf' else ''}.{x}"
            if not os.path.exists(name):
                ff("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", 30, "-i", "-", "-pix_fmt", pix, "-c:v", *codec, *tag, name, exe=exe, input=src)
            off, primaries = [], ""
            for fmt in (0, YUV422):
                p = picture(name, fmt)
                off.append(max(abs(a - b) for i, c in enumerate(bars) for a, b in zip(rgb_of(p, i * size[0] // 8 + size[0] // 16 & ~1, size[1] // 2), c)) if p else 999)
                if not fmt and p:
                    primaries = p[3]["color_primaries"]
            lost = tag[2:] and primaries != "9"
            row(name, f" {off[0]:.0f} {off[1]:.0f}{' loses its primaries' if lost else ''}", max(off) > 5 or lost)

# Shape
print("Shape of rotated clips         the size and the pixels' shape that MLT and a profile made from the clip get")
from math import gcd
for w0, h0, sar, turn in ((160, 240, (1, 2), 90), (720, 480, (32, 27), 90), (720, 480, (32, 27), 270), (720, 480, (32, 27), 180), (720, 480, (32, 27), 0), (640, 360, (1, 1), 90)):
    name = f"shape {w0}x{h0} {sar[0]}-{sar[1]} {turn}.mp4"
    if not os.path.exists(name):
        ff("-f", "lavfi", "-i", f"color=red:s={w0}x{h0}:d=0.2,setsar={sar[0]}/{sar[1]}", *mpeg4, "flat.mp4")
        ff("-display_rotation", turn, "-i", "flat.mp4", "-c", "copy", name)
    want = (h0, w0, sar[::-1]) if turn in (90, 270) else (w0, h0, sar)
    _, _, _, say = picture(name, YUV422)
    got = (int(say["width"]), int(say["height"]), (int(say["sample_aspect_num"]), int(say["sample_aspect_den"])))
    row(name[6:-4], f" {got[0]}x{got[1]} {got[2][0]}:{got[2][1]} {float(say['aspect_ratio']):.3f}", got != want or abs(float(say["aspect_ratio"]) - want[2][0] / want[2][1]) > 1e-4)

# Names
print("Names of files                 what comes out")

def colour(*args, frames=3):
    """The names of the colours of the first pictures that melt makes from these arguments."""
    if os.path.exists("name.nut"):
        os.unlink("name.nut")
    code, _ = melt("-profile", "colours", *args, "out=" + str(frames - 1), "-consumer", "avformat:name.nut", "vcodec=rawvideo", "pix_fmt=rgb24", "an=1", "real_time=-1", timeout=20)
    if code or not os.path.exists("name.nut"):
        return f"exit {code}"
    a = np.frombuffer(ff("-i", "name.nut", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"), np.uint8).reshape(-1, 720, 1280, 3)[:, 360, 640]
    return " ".join({(1, 0, 0): "red", (0, 1, 0): "green", (0, 0, 1): "blue"}.get(tuple((x > 128).astype(int)), "?") for x in a)

def still(name, c):
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    if not os.path.exists(name):
        ff("-f", "lavfi", "-i", f"color={c}:s=320x180", "-frames:v", 1, "-update", 1, "-pix_fmt", "rgb24", "-c:v", "png", "-f", "image2", "-y", "still.tmp.png")
        os.rename("still.tmp.png", name)

still("pct/shot%d.png", "red"), still("pct/shot1.png", "blue"), still("pct/shot2.png", "lime")
still("50% sale/a.png", "red"), still("50% sale/b%d.png", "red"), still("100%sure.png", "red"), still("two/x%%y.png", "red"), still("two/x%y.png", "blue"), still("%n%n%s.png", "red")
still("seq/a001.png", "red"), still("seq/a002.png", "lime"), still("seq/a003.png", "blue"), still("seq/5%_1.png", "red"), still("seq/5%_2.png", "blue"), still("bad/a%d%s1.png", "red"), still("bad/x%1", "blue")
for name, want in [("pct/shot%d.png", "red red red"), ("50% sale/a.png", "red red red"), ("50% sale/b%d.png", "red red red"), ("100%sure.png", "red red red"),
                   ("two/x%%y.png", "red red red"), ("%n%n%s.png", "red red red"), ("seq/a%03d.png", "red green blue"), ("seq/5%%_%d.png", "red blue red"), ("qimage:seq/a%.3d.png?begin=2", "green blue green"),
                   ("avformat:pct/shot%d.png", "red"), ("avformat:seq/a%03d.png", "red green blue"),
                   ("bad/a%d%s2.png", "exit 1"), ("bad/no%%.png", "exit 1"), ("bad/%s%s%n.png", "exit 1"), ("bad/%99999999d.png", "exit 1")]:
    got = colour(name)
    row(name, " " + got, got != want)
still("dot.png", "red"), still("other.png", "blue")

def project(name, c):
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w") as o:
        o.write(f'<mlt><producer id="a" out="2"><property name="mlt_service">qimage</property><property name="resource">{W}/{c}.png</property></producer></mlt>')

for name in ("why?.mlt", "100% done/a.mlt", "50%d.mlt", "a=b/a.mlt", "a=b.mlt", "q?/a.mlt", "q?a=b&c%41.mlt", "100%", "in=1.mlt", "x:y=z.mlt"):
    project(name, "dot")
    for given in (name, f"{W}/{name}"):
        got = colour(("xml:" if name == "100%" else "") + given)
        row(given if given == name else "…/" + name, " " + got, got != "red red red")
project("plain name.mlt", "dot"), project("whyA.mlt", "other")
for given in ("plain%20name.mlt", "xml:plain%20name.mlt?a=b", "file://plain name.mlt", "xml:whyA.mlt?a=b"):  # still URLs
    got, want = colour(given), "blue blue blue" if "why" in given else "red red red"
    row(given, " " + got, got != want)
got = colour("dot.png", "length=2", "a=b")  # still properties
row("dot.png length=2 a=b", " " + got, got[:3] != "red")

print("all right" if not bad else f"{bad} wrong")
sys.exit(bad > 0)

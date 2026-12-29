#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Does movit.lut3d (in our MLT fork) give the colours that FFmpeg's lut3d gives?

  validate/lut3d.py PREFIX [WORKDIR]

Renders patches of random colours and grey ramps through movit.lut3d and compares them with FFmpeg's tetrahedral lut3d: a table
that changes nothing, a strong look in several sizes, and one with a DOMAIN (which FFmpeg reads wrong, so it is compared with
the same look without one); SDR and HLG. Also half the strength, clips whose colours are not those of the video, words that some
programs write into tables, and broken files, which have to be an error in the log and leave the picture as it is.
Needs python3 with numpy and an X server (xvfb-run -a works; no graphics card needed). Prints the difference in steps of 10 bits.
"""
import fcntl, os, subprocess, sys
import numpy as np

if len(sys.argv) < 2:
    sys.exit("usage: lut3d.py PREFIX [WORKDIR]")
prefix = os.path.realpath(sys.argv[1])
work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.realpath(__file__)), "../build/lut3d")
os.makedirs(work, exist_ok=True)
here = os.path.dirname(os.path.realpath(__file__))
gpu = subprocess.run(["bash", "-c", f'[ ! -f "{here}/local.env" ] || . "{here}/local.env"; printf %s "${{MELTY_WORK:-}}"'], stdout=subprocess.PIPE, text=True).stdout
if gpu:  # one job on the graphics card at a time
    lock = open(f"{gpu}/.gpu.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
os.chdir(work)
W, H, PATCH = 640, 360, 20
MLT = f"{prefix}/share/mlt-7"
ENV = {**{k: v for k, v in os.environ.items() if k != "MLT_REPOSITORY"}, "MLT_DATA": MLT, "MLT_PROFILES_PATH": f"{MLT}/profiles"}
KIND = {"sdr": (709, "bt709", "bt709", "bt709"), "hlg": (2020, "bt2020nc", "bt2020", "arib-std-b67"),
        "sd": (601, "smpte170m", "smpte170m", "smpte170m")}


def look(r, g, b):
    y = 0.3 * r + 0.6 * g + 0.1 * b
    s = lambda x: np.clip(x, 0, 1) ** 1.2 * (1.15 - 0.15 * np.clip(x, 0, 1))
    return s(y + 1.3 * (r - y) + 0.03), s(y + 0.8 * (g - y)), s(y + 1.1 * (b - y) * (1 - 0.3 * y) + 0.05 * (1 - y))


def cube(name, size, f, low=0.0, high=1.0):
    with open(name, "w") as out:
        out.write(f'TITLE "test"\n# comment\nLUT_3D_SIZE {size}\nDOMAIN_MIN {low} {low} {low}\nDOMAIN_MAX {high} {high} {high}\n\n')
        x = np.linspace(low, high, size)
        b, g, r = np.meshgrid(x, x, x, indexing="ij")
        for v in zip(*(np.ravel(c) for c in f(r, g, b))):
            out.write("%.7f %.7f %.7f\n" % v)


def ffmpeg(*args, data=None):
    return subprocess.run([f"{prefix}/bin/ffmpeg", "-v", "error", "-nostdin" if data is None else "-y", "-y", *args], input=data, check=True, stdout=subprocess.PIPE).stdout


def picture(kind):
    """Grey ramps and colours as R'G'B', written as 4:4:4 10-bit with the right tags."""
    rng = np.random.default_rng(1)
    p = rng.random((H // PATCH, W // PATCH, 3))
    p = p.mean(axis=2, keepdims=True) + 0.6 * (p - p.mean(axis=2, keepdims=True))  # movit can't pass on every colour of BT.2020
    p[:6] = np.linspace(0, 1, 6 * (W // PATCH)).reshape(6, -1, 1)
    rgb = np.kron(p, np.ones((PATCH, PATCH, 1)))
    _, matrix, primaries, transfer = KIND[kind]
    planes = np.stack([rgb[..., 1], rgb[..., 2], rgb[..., 0]]).astype("<f4").tobytes()
    ffmpeg("-f", "rawvideo", "-pix_fmt", "gbrpf32le", "-s", f"{W}x{H}", "-r", "25", "-i", "-", "-vf",
           f"scale=out_color_matrix={matrix.replace('nc', '')}:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p10le,loop=39:1,setparams=range=tv:color_primaries={primaries}:color_trc={transfer}:colorspace={matrix}",
           "-c:v", "ffv1", "-color_range", "tv", "-colorspace", matrix, "-color_primaries", primaries, "-color_trc", transfer, f"{kind}.mkv", data=planes)


def read(file, chain="null"):
    raw = ffmpeg("-i", file, "-vf", f"select=eq(n\\,20),{chain},format=yuv444p10le", "-frames:v", "1", "-f", "rawvideo", "-")
    a = np.frombuffer(raw, "<u2").reshape(3, H, W).astype(float)
    return a[:, PATCH // 2::PATCH, PATCH // 2::PATCH]  # the middle of each patch


def melt(kind, out, properties, service="movit.lut3d", clip=None, broken=False, whole=False):
    """`kind`: the video, and the clip if that is not another one. `whole`: the filter is on the whole video, not on the clip. Renders a project like Meltor's. (`melt file.mkv` without one doesn't always convert the colours the same way.)"""
    space, _, primaries, transfer = KIND[kind]
    prop = lambda ps: "".join(f'<property name="{k}">{v}</property>' for k, v in ps.items())
    here = os.getcwd()
    filter = f'<filter in="0" out="39">{prop({"mlt_service": service, **properties})}</filter>'
    with open(f"{kind}.mlt", "w") as f:
        f.write(f'''<mlt LC_NUMERIC="C" producer="main"><profile width="{W}" height="{H}" progressive="1" sample_aspect_num="1" sample_aspect_den="1"
 display_aspect_num="16" display_aspect_den="9" frame_rate_num="25" frame_rate_den="1" colorspace="{space}"/>
<playlist id="main"><property name="xml_retain">1</property></playlist>
<producer id="black" in="0" out="39">{prop({"length": 40, "resource": 0, "mlt_service": "color", "mlt_image_format": "rgba", "set.test_audio": 0})}</producer>
<producer id="p" in="0" out="39">{prop({"resource": f"{here}/{clip or kind}.mkv", "mlt_service": "avformat-novalidate", "audio_index": -1})}
{"" if whole else filter}</producer>
<tractor in="0" out="39">{prop({"shotcut": 1, "shotcut:processingMode": "Linear10GpuCpu", **({"shotcut:colorTransfer": transfer} if kind == "hlg" else {})})}
<track producer="black"/><track producer="p"/><transition>{prop({"a_track": 0, "b_track": 1, "mlt_service": "movit.overlay", "disable": 1})}</transition>{filter if whole else ""}</tractor></mlt>''')
    args = [f"{prefix}/bin/melt", f"{kind}.mlt", "-consumer", "qglsl", f"0=avformat:{out}", "terminate_on_pause=1", "real_time=-1", "0.mlt_image_format=yuv420p10",
            "0.an=1", "0.vcodec=ffv1", "0.pix_fmt=yuv420p10le", *(["0.color_primaries=bt2020", f"0.color_trc={transfer}"] if kind == "hlg" else [])]
    open(out, "w").close()  # never compare the picture of the render before
    r = subprocess.run(args, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    # Without a graphics card, xvfb and Mesa can fail while melt closes: the picture counts.
    if not os.path.getsize(out) or (r.returncode < 0 and not broken):
        sys.exit(f"{r.stdout}\nWRONG: melt made no {out}, status {r.returncode}")
    return r.returncode, r.stdout


table_of = lambda name, **more: {"resource": f"{os.getcwd()}/{name}.cube", **more}
bad = 0


def report(name, a, b, limit):
    global bad
    d = np.abs(a - b)
    wrong = d.max() > limit
    bad += wrong
    print(f"{name:34} mean {d.mean():.2f}  max {d.max():.0f}  (at most {limit}) {'WRONG' if wrong else ''}", flush=True)


identity = lambda r, g, b: (r, g, b)
cube("same.cube", 17, identity)
cube("look17.cube", 17, look)
cube("look33.cube", 33, look)
cube("look65.cube", 65, look)
cube("domain.cube", 65, look, -0.5, 1.5)  # the points of look33, and more around them
for kind in ("sdr", "hlg"):
    picture(kind)
    space = KIND[kind][1].replace("nc", "")
    exact, table_exact = 3, 4
    reference = lambda table, space=space: f"scale=in_color_matrix={space}:in_range=tv:flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=gbrpf32le,lut3d=file={table}:interp=tetrahedral,scale=out_color_matrix={space}:out_range=tv:flags=accurate_rnd+full_chroma_int"
    melt(kind, "plain.mkv", {"opacity": 1}, "movit.opacity")
    report(f"{kind}: no table", read("plain.mkv"), read(f"{kind}.mkv"), exact)
    for table in ("same", "look17", "look33", "look65", "domain"):
        melt(kind, "out.mkv", table_of(table))
        report(f"{kind}: {table}", read("out.mkv"), read(f"{kind}.mkv", reference("look33.cube" if table == "domain" else f"{table}.cube")),
               table_exact)
        if table == "look33":
            full = read("out.mkv")
    melt(kind, "out.mkv", table_of("look33", strength=0.5))
    report(f"{kind}: half the strength", read("out.mkv"), (full + read("plain.mkv")) / 2, table_exact)
    melt(kind, "out.mkv", table_of("look33", strength=0))
    report(f"{kind}: no strength", read("out.mkv"), read("plain.mkv"), 0)
    ffmpeg("-i", f"{kind}.mkv", "-vf", "lutyuv=y=64:u=512:v=512", "-c:v", "ffv1", f"{kind}-black.mkv")
    melt(kind, "out.mkv", table_of("same"), clip=f"{kind}-black")
    report(f"{kind}: black", read("out.mkv"), read(f"{kind}-black.mkv"), 0)

picture("sd")
for kind, clip in (("sdr", "hlg"), ("hlg", "sdr"), ("sdr", "sd")):  # against what the clip looks like in that video without a table
    space = KIND[kind][1].replace("nc", "")
    melt(kind, "plain.mkv", {"opacity": 1}, "movit.opacity", clip)
    for table in ("same", "look33"):
        melt(kind, "out.mkv", table_of(table), clip=clip)
        report(f"{clip} clip in {kind} video: {table}", read("out.mkv"), read("plain.mkv", reference(f"{table}.cube", space)), 4)
for kind, clip in (("sdr", "sdr"), ("hlg", "hlg"), ("sdr", "hlg"), ("hlg", "sdr"), ("sdr", "sd")):
    melt(kind, "clip.mkv", table_of("look33"), clip=clip)
    melt(kind, "out.mkv", table_of("look33"), clip=clip, whole=True)
    report(f"{clip} clip, {kind}: table on all", read("out.mkv"), read("clip.mkv"), 2)

look17 = open("look17.cube").read()
for name, text in {"bom": "\ufeff" + look17, "range": "LUT_3D_INPUT_RANGE 0.0 1.0\n" + look17, "word": "MADE_BY someone\n" + look17}.items():
    with open(f"{name}.cube", "w", encoding="utf-8") as f:
        f.write(text)
    melt("sdr", "out.mkv", table_of(name))
    report(f"look17 with {name}", read("out.mkv"), read("sdr.mkv", "scale=in_color_matrix=bt709:in_range=tv:flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=gbrpf32le,lut3d=file=look17.cube:interp=tetrahedral,scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"), 4)
unchanged = read("sdr.mkv")

for name, text in {"none": None, "empty": "", "short": "LUT_3D_SIZE 2\n0 0 0\n", "long": "LUT_3D_SIZE 2\n" + "0 0 0\n" * 9, "huge": "LUT_3D_SIZE 100000\n", "minus": "LUT_3D_SIZE -3\n0 0 0\n",
                   "words": "LUT_3D_SIZE 2\n" + "a b c\n" * 8, "nan": "LUT_3D_SIZE 2\n" + "nan nan nan\n" * 8, "one": "LUT_1D_SIZE 2\n0 0 0\n1 1 1\n", "first": "0 0 0\n", "twice": "LUT_3D_SIZE 2\nLUT_3D_SIZE 3\n",
                   "domain0": "LUT_3D_SIZE 2\nDOMAIN_MAX 0 0 0\n" + "0 0 0\n" * 8, "binary": "\0\1\2" * 5000}.items():
    if text is not None:
        with open(f"bad-{name}.cube", "w") as f:
            f.write(text)
    code, log = melt("sdr", "out.mkv", table_of(f"bad-{name}"), broken=True)
    said = [l for l in log.splitlines() if f"bad-{name}.cube: " in l]
    changed = np.abs(read("out.mkv") - unchanged).max()
    wrong = code < 0 or not said or changed > 0
    bad += wrong
    print(f"broken file {name:22} {said[0].split('.cube: ')[-1] if said else f'nothing in the log, status {code}'} {f'WRONG, changed by {changed:.0f}' if wrong else ''}", flush=True)
sys.exit(1 if bad else 0)

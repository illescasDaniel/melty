# Inventory: what our headless GPU renders use

Status: phase 1 (inventory), 2026-12-20. Nothing is built yet.

The renders are made by pymlt-gpu (branch `perf/parallel-gpu`). It runs `melt` from the extracted Shotcut 26.11.15
AppImage as a subprocess and renders on the GPU: movit, then NVENC AV1 10-bit HLG. This file lists exactly what those
renders need, so the new repo can build only that from source.

## 1. MLT services in our projects

Sources:

- The MLT XML of all 8 projects in `$CHANNEL/projects`:
  - 3 long videos: `*/edit/*.mlt`.
  - 5 Shorts: `*/shorts/*/*.mlt`.
- The services that `pymlt_gpu/filters.py` and the builders (`projects/start-vibe-coding/code/edit/build_shotcut.py`,
  `tools/shorts/`) can write. These are the same set; no builder writes a service that the projects don't already use.

| Service | Kind | MLT module | Uses (all 8 projects) |
|---|---|---|---|
| `avformat-novalidate` | producer | avformat | 667 |
| `qimage` | producer | qt6 | 82 (PNG titles, panels) |
| `color` (alias of `colour`) | producer | core | 8 (background) |
| `tractor`, `multitrack`, `playlist` | producers | framework | every project |
| `movit.lift_gamma_gain` | filter | movit | 348 |
| `movit.rect` | filter | movit | 319 |
| `movit.saturation` | filter | movit | 133 |
| `movit.opacity` | filter | movit | 117 |
| `qtcrop` | filter (CPU) | qt6 | 137 (**patched**, `perf/qt-bbox`) |
| `dropshadow` | filter (CPU) | qt6 | 91 (**patched**, `perf/qt-bbox`) |
| `crop` | filter | core | 46 |
| `volume` | filter | normalize | 207 |
| `rnnoise` | filter | rnnoise | 114 |
| `movit.overlay` | transition | movit | 46 |
| `mix` | transition | core | 82 |

Services pymlt-gpu adds when it renders:

| Service | Module | Where |
|---|---|---|
| `xml` producer | xml | loads the `.mlt` file |
| `qglsl` consumer | qt6 | video pass: an offscreen Qt OpenGL context for movit; needs `QT_QPA_PLATFORM=xcb` (desktop GL; Wayland gives GLES and movit's resample shader fails on NVIDIA) |
| `avformat` consumer | avformat | NVENC encode (video pass), PCM WAV (audio pass) |
| `multi` consumer | core | used inside `qglsl` |
| `glsl.manager`, `movit.convert`, `movit.resample`, `movit.resize`, `movit.crop` | movit | normalisers that the loader attaches (`core/loader.ini`, `chain_normalizers.ini`) |
| `deinterlace` | **xine** | the loader's `deinterlace=deinterlace,avdeinterlace` normaliser (see §2) |
| `swscale`, `avcolor_space`, `swresample` | avformat | normalisers |
| `color_transform`, `imageconvert`, `audioconvert`, `audiochannels`, `fieldorder` | core | normalisers |

## 2. The minimal module set, proven on a real render

MLT dlopens every module in `MLT_REPOSITORY` when it starts. The process maps below therefore list all 27 AppImage
modules, and they don't show which ones a render needs. So I rendered a 30-frame window (ccdv-f frames 4860-4889: a
camera row and the start of a presenter row) with only some of the modules symlinked into `PYMLT_GPU_MLT_MODULES`.
I then compared the decoded video (framemd5) with the render that had all modules. The script is
`$WORK/mlt-stack-inv/try.sh`.

| Modules | Video vs all modules | Audio WAV |
|---|---|---|
| all 27 | reference | reference |
| core avformat movit qt6 rnnoise xml normalize | **every frame differs** (PSNR ~51.9 dB) | bit-identical (md5) |
| ... + resample plus plusgpl | differs | |
| ... + **xine** | **bit-identical** | bit-identical |

So the render needs exactly **8 modules**: `core avformat movit qt6 rnnoise xml normalize xine`.

- **xine matters although every source is progressive.** Without xine's `deinterlace` filter, the loader falls back
  to `avdeinterlace`, and that changes every frame slightly. My guess is that it does so by asking for a different
  image format before the movit chain; I have not proven that. xine has no external dependencies: it vendors its
  deinterlacer code, which is GPL-2.0-or-later.
- **resample** (libsamplerate) **is not needed.** `audio.wav` is bit-identical without it.
- **plus, plusgpl, rubberband, sox, frei0r, ladspa, opencv, vid.stab, sdl2, glaxnimate, spatialaudio, kdenlive,
  oldfilm, openfx, decklink, jackrack, rtaudio, vorbis** are not needed. None of them is in the minimal set, and that
  set's output is identical.
- Since 2026-12-28 melty also builds **rubberband**, for clips at another speed (`rbpitch`): not for these renders, but
  Shotcut writes it into projects, and without the module the pitch changed.
- The GPU render is deterministic: two runs with all modules gave the same framemd5 on 180 frames.

## 3. Libraries those modules need

All of them are from the real process maps of a render (`/proc/<pid>/maps`, sampled every 2 s, of the video worker
and of the audio pass), plus the build files of each module.

| Module or tool | Libraries it needs |
|---|---|
| framework, melt | (libc only) |
| core | (none) |
| xml | libxml2 |
| avformat | FFmpeg: libavformat, libavcodec, libavfilter, libavutil, libswscale, libswresample, libavdevice |
| movit | **movit** (it needs Eigen 3 headers, libepoxy and FFTW3 to build, and SDL2 for its configure), libepoxy, OpenGL (glvnd), X11 |
| qt6 | **Qt 6**: Core, Gui, Widgets, Xml, Svg, SvgWidgets, OpenGL. Platform plugin `platforms/libqxcb.so` and `xcbglintegrations/libqxcb-glx-integration.so`. Image plugins are optional: the sources are PNG, which is built into QtGui. FFTW3 and libexif are optional and not needed (audiospectrum, EXIF). |
| rnnoise | **rnnoise** (librnnoise.so.0) |
| normalize, xine | (none) |
| FFmpeg for our use | decoders h264, hevc (Main 10), prores (4444), pcm, mp3 and png (all native); `av1_nvenc` / `hevc_nvenc` via **nv-codec-headers**; **libopus** (Opus encode in the mux step); **dav1d** optional, for AV1 sources (waymux takes) |

**Not needed (evidence):**

- **libebur128**: only MLT's plus module links it, for its loudness filters. plus isn't in the minimal set.
  pymlt-gpu measures loudness with FFmpeg's own `ebur128` filter, which is native in libavfilter.
- **rubberband, sox, libsamplerate**: their MLT modules aren't in the minimal set (§2). (rubberband is built since 2026-12-28.)
- **x264, x265, libaom, SVT-AV1, libvpx, libvmaf, whisper.cpp, OpenCV, frei0r, LADSPA, glaxnimate**: Shotcut ships
  them for its GUI and other exports. Our renders only decode the 5 source formats below and encode with NVENC.

What the 321 distinct resources in the 8 projects are (ffprobe on the ones still on disk):

| Codec | Count |
|---|---|
| HEVC Main 10, yuv420p10, HLG (screen clips, VHS, raea) | 63 |
| ProRes 4444, yuva444p12, HLG (panels, rail, cameos) | 58 |
| H.264 High, yuv420p, HLG (camera, after eye contact + RIFE) | 53 |
| PCM s16le (audio in .mov / .wav) | 61 |
| MP3 (music) | 4 |
| PNG (via `qimage`) | 74 |

**Taken from the system at run time** (the same today with the AppImage):

- glibc, libstdc++, libgcc_s.
- The NVIDIA driver (620.85.02): libcuda, libnvidia-encode, libnvcuvid, libGLX_nvidia, libnvidia-glcore and friends.
- glvnd: libGL, libGLX, libOpenGL, libEGL, libGLdispatch.
- X11/xcb (libX11, libxcb and the xcb-util family that Qt's xcb plugin needs; xkbcommon) and a running X server
  (XWayland), because of `QT_QPA_PLATFORM=xcb`.
- fontconfig, zlib, libdrm/gbm.

## 4. Exact versions in the Shotcut 26.11.15 AppImage

Sources: `$WORK/shotcut-appimage/squashfs-root`, `melt --version`, `ffmpeg -version`, the
sonames in `usr/bin/lib`, and Shotcut's own `scripts/build-shotcut.sh` at tag `v26.11.15`.

| Component | AppImage | How it was pinned |
|---|---|---|
| MLT | 7.43.0 (`melt 7.43.0`, libmlt-7.so.7.43.0) | `MLT_HEAD=1`: mltframework/mlt master on the build day |
| movit | libmovit.so.8.0.3 | github.com/ddennedy/movit branch `shotcut-opengl3`; its tip `e1124694c8` (2026-01-10, `movit_ltversion = 8:3:0`, `MOVIT_VERSION 1037`) gives exactly that soname |
| FFmpeg | `n9.0.2-57-gd838f9f9ae` (release/9.0; libavcodec 63.1.102). Built with gcc 11 on Ubuntu 22.04 and `--enable-gpl --enable-version3` | `FFMPEG_REVISION=origin/release/9.0` |
| nv-codec-headers | `sdk/12.0` branch; tip `87f7b045326f` = 12.0.16.3 | `NV_CODEC_REVISION=sdk/12.0` |
| Qt | 6.10.3 (Core, Gui, Widgets, Xml, Svg, OpenGL, XcbQpa, DBus, ...) | `QT_VERSION_DEFAULT=6.10.3` |
| rnnoise | librnnoise.so.0.4.1 | `RNNOISE_HEAD=1`: xiph/rnnoise master, `70f1d256acd4` (2025-02-22) on the build day; model `rnnoise_data-0a8755f8e2d8...` (sha256 in `model_version`) |
| libopus | 1.5.2 (libopus.so.0.10.1) | `xiph/opus` |
| dav1d | libdav1d.so.7.0.0 | `DAV1D_REVISION=1.5.1` |
| libepoxy | libepoxy.so.0 (from the build host) | |
| FFTW | 3.3.8 (from the build host) | |
| libxml2, zlib, libpng, libjpeg | from the build host (Ubuntu 22.04 era) | |

Not from the AppImage, but used in the v2 export:

- **The second FFmpeg.** pymlt-gpu calls `ffmpeg`/`ffprobe` from `PATH` without melt's environment, so the concat of
  the pieces, the Opus mux, the ebur128 loudness and `verify` all ran on the **system FFmpeg 9.1** (`/usr/bin/ffmpeg`)
  with the **system libopus 1.6.1**. v2's container says `encoder=Lavf63.16.100`, which is 9.1.
- So in v2 only the video (decode, movit and NVENC) and `audio.wav` come from the AppImage.

The system's own packages, for reference (CachyOS, 2026-12-20): mlt 7.42.0, qt6-base 6.12.1, ffmpeg 9.1, libepoxy
1.5.10, fftw 3.3.11, rnnoise 0.2, opus 1.6.1, dav1d 1.5.5. movit, eigen and nv-codec-headers are not installed.

## 5. Our MLT

- github.com/illescasDaniel/mlt, branch `perf/qt-bbox`: `4d685c4f` on `c2eb2397`. Since 2026-12-20 melty pins
  `perf/shadow-cache` (`55901d3f`, on `perf/qt-bbox`: dropshadow cache, direct same-format copy; `docs/profile.md`),
  and since v0.1.3 `perf/speed` (`26240b6e`, on `perf/shadow-cache`: no input copy into movit, deferred 420
  conversion, dropshadow fast path, all always on; `docs/perf-experiments.md`). The fork's `develop` keeps every
  experiment of that night as opt-in flags.
- `c2eb2397` is `v7.42.0-73` (2026-11-27). Its module metadata matches the AppImage's 7.43.0 exactly, but it is **not
  the AppImage's exact snapshot**: Shotcut built from master on its own build day.
- The patch makes qtcrop and dropshadow work only on the layer's area, and it is bit-exact: 144 cases, plus the GPU
  renders' framemd5 (`$WORK/gpu-perf/REPORT.md`).
- It still has two test switches, `MLT_*_FULL_FRAME`. Drop them before an upstream PR; keeping them in our build does no harm.

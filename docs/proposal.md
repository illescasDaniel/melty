# Proposal: layout, build, name, acceptance

Status: proposal, 2026-12-20. Nothing is built yet; this waits for Daniel's choices (the list at the end).

Goal: one repo that builds, from a clean checkout and with one command, everything our headless GPU renders need
(`docs/inventory.md`), into a prefix that pymlt-gpu runs instead of the Shotcut AppImage.

## 1. What gets built

Pins for the **first build: the AppImage's own versions**, so the v2 comparison tests "built from source" and not
version drift. We move to newer versions in a later step, one at a time.

| # | Component | Pin | Source | Build system |
|---|---|---|---|---|
| 1 | nv-codec-headers | `87f7b045326f` (sdk/12.0, 12.0.16.3) | github.com/FFmpeg/nv-codec-headers | make |
| 2 | libopus | **1.6.1** (see below) | github.com/xiph/opus | CMake |
| 3 | dav1d | 1.5.1 | code.videolan.org/videolan/dav1d | meson + nasm |
| 4 | FFmpeg | `d838f9f9ae` (n9.0.2-57, release/9.0) | github.com/FFmpeg/FFmpeg | configure |
| 5 | libepoxy | 1.5.10 | github.com/anholt/libepoxy | meson |
| 6 | Eigen | 3.4.0 (headers) | gitlab.com/libeigen/eigen | CMake |
| 7 | FFTW | 3.3.10 release tarball (sha256) | fftw.org (git needs OCaml to generate codelets) | configure |
| 8 | movit | `e1124694c8` (shotcut-opengl3, libmovit.so.8.0.3) | github.com/ddennedy/movit | autotools |
| 9 | Qt qtbase + qtsvg | v6.10.3 | github.com/qt/qtbase, qt/qtsvg | CMake |
| 10 | rnnoise | `70f1d256acd4` + model `0a8755f8...` (sha256-pinned tarball) | github.com/xiph/rnnoise, media.xiph.org | autotools |
| 11 | MLT | `4d685c4f` (`perf/qt-bbox` on c2eb2397) | github.com/illescasDaniel/mlt | CMake |

libopus is the one exception to "match the AppImage". melt doesn't encode audio (it writes a PCM WAV). The Opus in
v2 was encoded by the system FFmpeg 9.1 with the **system libopus 1.6.1**. Pinning 1.6.1 gives the Opus mux the best
chance of matching v2.

Feature choices:

- **FFmpeg**: `--enable-shared --disable-static --disable-doc --enable-libopus --enable-libdav1d --enable-ffnvcodec
  --enable-nvenc --enable-nvdec`, programs `ffmpeg` and `ffprobe`. Native decoders and the `ebur128`/`concat`
  components stay at their defaults.
  - No `--enable-gpl`/`version3`: nothing we need requires them, so FFmpeg stays LGPL-2.1+.
  - Never `--enable-nonfree`.
  - nasm is required, or swscale and the decoders fall back to their C paths: slower, and swscale can change pixels.
    The host has no nasm; the container has it.
- **Qt**: qtbase with `-opengl desktop`, `xcb`, `xcb-xlib`, GLX and EGL; Widgets, Xml and OpenGL; no SQL, Network,
  DBus, printing, tests or examples. Bundled 3rd-party zlib, libpng, libjpeg, harfbuzz, freetype and pcre2, so the
  prefix asks little of the system. Then qtsvg. Nothing else from Qt.
  - **Desktop GL through xcb/GLX is a requirement, not a preference.** On Wayland, Qt gives a GLES context and
    movit's resample shader doesn't compile on NVIDIA. That is why pymlt-gpu sets `QT_QPA_PLATFORM=xcb`.
- **movit**: its configure hard-requires SDL2 (only for its tests and demo). Take SDL2 from the container at build
  time, or carry a one-line `patches/movit/` change that makes it optional. Its shaders install to `share/movit`
  (`MLT_MOVIT_PATH`).
- **rnnoise**: `autogen.sh` downloads its model from media.xiph.org. We fetch that tarball ourselves, check its sha256
  (the hash is its name), and never let the build download anything.
- **MLT**:
  - Only the 8 modules a render needs: `MOD_AVFORMAT MOD_MOVIT MOD_QT6 MOD_RNNOISE MOD_XML MOD_NORMALIZE MOD_XINE`
    plus core. Every other `MOD_*` is OFF.
  - `GPL=ON`, `GPL3=OFF`, `RELOCATABLE=ON`.
  - melt, libmlt and libmlt++ are built as well.

## 2. Repo layout: git submodules (recommended)

Three ways were weighed:

| | Submodules pinned to commits/tags + `patches/` | Vendored copies | Manifest (URLs + sha256), fetched at build |
|---|---|---|---|
| Pins visible and reviewable | yes: `git submodule status`, and bumps show up in diffs | yes, but a bump is a huge diff | yes, in one lock file |
| Repo size | small; the checkout is shallow (`shallow = true`, `--depth 1`): about 0.5 GB of sources, mostly Qt and FFmpeg | about 1 GB of source **in git history**, and it grows with every bump | small |
| Clean checkout, offline | after one `git submodule update` | always | after one fetch (cache) |
| Upstream history for patches | yes (`git -C sources/mlt log`) | no | no |
| GPL "corresponding source" | the repo tag plus its submodules: `make source-dist` | the repo itself | the tag plus the cached tarballs |
| Works for FFTW (no usable git) and the rnnoise model | no: these 2 need tarballs anyway | yes | yes |

**Recommendation: submodules**, in `sources/<component>`, each pinned to the commit of its tag (the table above).

- The 2 sources that only exist as tarballs (the FFTW release and the rnnoise model) are listed in
  `sources/tarballs.lock` (URL + sha256) and downloaded into a git-ignored `sources/_tarballs/`.
- Our patches live in `patches/<component>/NNNN-*.patch`. They are applied to a copy in the build tree, never to the
  submodule, so `git status` stays clean.
- MLT's patch lives on Daniel's fork (`perf/qt-bbox`), and the submodule points at that commit. When upstream takes
  the PR, the submodule moves back to mltframework/mlt.
- Why not vendored: a gigabyte of third-party source in our own history, and every update is an unreadable diff.
- Why not a pure manifest: we would lose the upstream git history, which we use when writing and rebasing patches.
  GitHub's `archive/<sha>.tar.gz` is also not byte-stable, so sha256 pins on it can break.

## 3. Build: CMake superbuild, run in a container (recommended)

- **One command:** `./build.sh`. It:
  1. initialises the submodules (shallow);
  2. fetches and checks `tarballs.lock`;
  3. builds the container image;
  4. runs the superbuild in it;
  5. writes the prefix to `out/prefix/` and two tarballs to `dist/`:
     - `melty-<version>-linux-x86_64.tar.zst`
     - `...-source.tar.zst`
- `./build.sh --native` builds on the host instead (needs cmake, ninja, meson, nasm, autotools and the X11/xcb dev
  headers; it lists any that are missing).
- **Superbuild:** a top-level `CMakeLists.txt` with one `ExternalProject_Add` per component, in dependency order.
  - It mixes configure, autotools, meson, make and CMake projects.
  - Stamps give incremental rebuilds, so changing MLT rebuilds only MLT.
  - There is one log per step, and `cmake --build build --target mlt` builds a single component.
  - A plain bash superbuild is the alternative. It is easier to read but has none of that bookkeeping.
- **Container:** podman (rootless, installed on the host). Base: **Debian 13 "trixie"**:
  - pinned by image digest, with apt sources from snapshot.debian.org at a fixed date;
  - glibc 2.41 and GCC 14. That is older than CachyOS's, so the prefix runs here and on most current distros.
  - Shotcut uses Ubuntu 22.04 for wider reach; we don't need that, and a newer toolchain is easier.
- **Reproducibility:** fixed source paths inside the container (`/src`, `/build`, `/prefix`), `SOURCE_DATE_EPOCH`
  from the repo's commit, `-ffile-prefix-map`, and sorted tar entries. Bit-for-bit reproducible tarballs are a later
  goal; the first goal is "same pins in, same render out".
- **Flags:** `-O2`, generic x86-64 (not `-march=native`), so the tarball is portable. An `x86-64-v3` variant can be
  measured later.
- **Prefix layout:** relocatable, with RPATH `$ORIGIN/../lib`:

```
bin/        melt  ffmpeg  ffprobe
lib/        libmlt-7.so*  libmlt++-7.so*  libmovit.so*  libav*.so*  libQt6*.so*  librnnoise.so*  libopus.so*  ...
lib/mlt-7/  8 modules
lib/qt6/plugins/  platforms/libqxcb.so  xcbglintegrations/  imageformats/ (png is built in; jpeg, svg)
share/mlt-7/  share/movit/  share/licenses/<component>/
VERSION  (repo tag, plus every submodule's commit)
```

- **Taken from the system at run time:** glibc and libstdc++; the NVIDIA driver; glvnd's libGL/GLX/EGL; X11/xcb and
  a running X server (XWayland); fontconfig. This is the same as today with the AppImage.
- **Rough cost on this machine** (estimate, to be measured): first build 30-45 min with 32 threads, of which Qt is
  about half; about 10 GB of disk in `<repo>/build`. There are 139 GB free.

## 4. pymlt-gpu: point it at a prefix

Today `runtime.py` expects the AppImage layout (`$PYMLT_GPU_DIR/usr/bin/bin/melt`). The plan, on its branch:

- Add `PYMLT_GPU_PREFIX=<prefix>` and `--mlt-prefix`. runtime.py recognises the layout: `bin/melt` is a prefix,
  `usr/bin/bin/melt` is an AppImage. It then sets `MLT_REPOSITORY`, `MLT_DATA`, `MLT_PROFILES_PATH`,
  `MLT_MOVIT_PATH`, `QT_PLUGIN_PATH` and `LD_LIBRARY_PATH` from that layout.
- **If the prefix ships `bin/ffmpeg` and `bin/ffprobe`, pymlt-gpu uses them** for the concat, the Opus mux, the
  loudness check and `verify`, instead of whatever `ffmpeg` is on `PATH`. Then the whole render runs on one pinned
  stack (Daniel's choice, D5). The cost: v2's Opus came from the system FFmpeg 9.1, so the Opus packets may differ.
  The decoded PCM before encoding must still match.
- `setup` gains `--prefix-tarball` to unpack a release tarball.

## 5. Acceptance (to approve now, measured in phase 3)

Bit-identity with v2 is not realistic: GCC 14 instead of 11, FFTW, Qt's blur on the CPU, piece boundaries. These are
the thresholds I propose:

1. **Window:** `--frames 4260:10259` (the 100 s window from REPORT.md, 65 % presenter rows), rendered with the
   AppImage + overlay and with the prefix.
   - Same frame count.
   - Video Y PSNR at least 60 dB on every frame.
   - The framemd5 bit-identical share is reported for information.
   - `audio.wav` bit-identical. Same rnnoise and the same decoders, so this is expected; if not, find out why before
     the full render.
2. **Full ccdv-f render vs `videos/export/ccdv-f-dec-2026-av1-v2.mp4`:**
   - 53917 video frames and 60/1.
   - `av1`, `yuv420p10le`, tv range, `bt2020nc`/`bt2020`/`arib-std-b67`, and the `colr` box present.
   - Opus 48 kHz stereo, with the same packet count (44932).
   - Video PSNR: average at least 75 dB, every frame at least 50 dB. The branch run against v2 gave 82.4 dB average
     and 53.8 dB minimum, at piece boundaries.
   - Loudness -14.0 LUFS ±0.1 LU, true peak -0.5 dBFS ±0.1.
   - **10-bit reds:** `0.mlt_image_format=yuv420p10` stays in the consumer args. A spot check on the terracotta and
     red frames of the learning palette: mean Cb/Cr within ±2 10-bit code values of v2's.
   - `pymlt-gpu verify` OK.
3. **Speed:** the wall time of the full render, against **48 min** (2882 s, AppImage + Qt overlay, 3 workers).
   - Report it.
   - If it is more than 10 % slower, find the cause (flags, Qt build) before sign-off.

## 6. Name

Proposed: **`melty`**. It says what it is: the runtime that pymlt-gpu runs.

- It doesn't claim to be MLT, so there is no clash with MLT's own name and releases.
- It sorts next to `mlt`, and it can be used without pymlt-gpu.

Alternatives: `pymlt-gpu-stack`, `melt-gpu`, `mlt-gpu-prefix`.

This repo uses the chosen name (on GitHub since v0.1.0).

## Decisions for Daniel

**Decided 2026-12-20** (Daniel): all recommendations below, with these changes. Name **melty**. Every component's
version is ours to choose (Qt and FFmpeg included, e.g. our FFmpeg master), never a system build; one place to change a
pin. Build with podman as proposed. GitHub stays local for now. The binding list is in `AGENTS.md`.

| # | Decision | Recommended | Alternatives |
|---|---|---|---|
| D1 | Repo licence | **GPL-3.0-or-later** (the product is GPL-3 anyway, `docs/licensing.md`) | MIT for the scripts |
| D2 | Layout | **Shallow git submodules pinned to commits/tags + `patches/` + `tarballs.lock`** for FFTW and the rnnoise model | vendored copies; a manifest of tarballs |
| D3 | Build | **CMake ExternalProject superbuild via `./build.sh`, in a podman Debian 13 container** (pinned digest and snapshot), plus `--native` | a bash superbuild; native only |
| D4 | Qt | **From source, 6.10.3** (qtbase + qtsvg), matching the AppImage | the system Qt 6.12: a faster build, but it ties the prefix to Arch and breaks "whole stack from source" |
| D5 | FFmpeg CLI in the prefix, used by pymlt-gpu for mux, loudness and verify | **yes**, with libopus 1.6.1 | no: keep the system FFmpeg 9.1 for those steps |
| D6 | Versions in the first build | **the AppImage's** (§1); upgrades later, one at a time | newest releases now |
| D7 | Optional extras | **dav1d yes** (AV1 sources, small); no x264/x265/SVT/aom | none |
| D8 | Acceptance thresholds | **§5** as written | |
| D9 | Name | **melty** | §6 |
| D10 | GitHub | stays local until you say so; public or private? | |

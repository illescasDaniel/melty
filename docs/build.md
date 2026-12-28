# Build

Status: phase 2, 2026-12-20.

## One command

```bash
./build.sh                  # container (Debian 13, --network=none) -> out/prefix, dist/*.tar.zst
./build.sh --native         # this host -> out/prefix-native (needs cmake ninja meson nasm autotools patchelf)
./build.sh --target mlt     # one component and what it needs (the prefix is not relocated yet: run
                            # ./build.sh --no-dist before using it, or melt loads /usr/lib/libmlt-7)
./build.sh --no-dist        # everything up to date, relocated and checked, no tarballs (quick after a pin change)
./build.sh --clean          # trash build/container and out/prefix first (do this for a release; not with --target)
./build.sh --rebuild-image  # build the container image again even if it exists
```

Steps: `scripts/pins.sh sync` (shallow submodules at their pins, sha256-checked tarballs), the container image
(`container/Containerfile`, tagged by the Containerfile's hash), the CMake superbuild (`CMakeLists.txt`) inside it,
then on the host `scripts/check-prefix.sh` (libraries of every ELF) and the two tarballs in `dist/`.

`scripts/test.sh` tests the argument handling and checks of `pins.sh`, `check-prefix.sh`, `build.sh` and the validation
scripts, offline, in temporary clones (with a built `out/prefix`, or `MELTY_TEST_PREFIX`, also on a copy of it).

## Pins: one place

`versions.lock` holds every component: git ones by full commit, tarballs by sha256. The submodule gitlinks must agree
with it; `scripts/pins.sh check` (run by `build.sh`) fails otherwise. To move a component:

```bash
scripts/pins.sh set ffmpeg <tag|branch|commit> [version-label] [--url URL] [--branch BRANCH]
git commit versions.lock .gitmodules sources/ffmpeg
```

`set` needs the submodule checked out (`scripts/pins.sh sync`). If it fails, the lock and the submodule's origin stay
as they were.

The superbuild keys each component's work tree on its pin, its patches, its recipe and the keys of what it depends
on, so a bump rebuilds that component and everything above it (an FFmpeg bump rebuilds FFmpeg and MLT, not Qt).

## Layout

- `sources/<name>`: shallow submodules (never patched in place). `sources/_tarballs/`: FFTW and the rnnoise model
  (git-ignored, fetched by `pins.sh sync`).
- `patches/<name>/NNNN-*.patch`: applied with `patch -p1` to a copy in the work tree by `scripts/prep-source.sh`.
- `build/container/work`: the superbuild; `build/container/src/<name>-<key>/{src,build,stamp}` per component, with
  logs in `stamp/<name>-<step>-{out,err}.log`.
- `out/prefix`: the installed prefix (bind-mounted at `/prefix` in the container).

## Flags

- Generic x86-64 (no `-march`), `-O2`, `-ffile-prefix-map` for the work tree, `SOURCE_DATE_EPOCH` = melty's last
  commit.
- rnnoise and movit (since v0.1.1; v0.1.0 used Shotcut's flags, which build them at -O0):
  - **rnnoise**: `CFLAGS=-O2 -ffp-contract=off -DNDEBUG` and `--enable-x86-rtcd`. Shotcut sets `CFLAGS=-DNDEBUG`,
    which stops autoconf from adding `-O2`, so the AppImage's `librnnoise.so.0.4.1` is -O0 (8589 of 18926
    instructions address `%rbp`; its 21 `vfmadd` come from intrinsics, not FMA contraction). `-ffp-contract=off`
    keeps GCC from fusing a*b+c into FMA in the AVX2/FMA files (`-mavx -mfma -mavx2`), so the floating-point results
    stay those of -O0: `audio.wav` is bit-identical, and the audio pass is 2.3x faster (100 s window: 36 s -> 15.5 s).
  - **movit**: `CXXFLAGS=-O2 -DNDEBUG`, only `libmovit.la` (its work is on the GPU; no measurable change).
  - **MLT**: CMake `Release` with `-O3` (CMake's default, as Shotcut).
  - FFmpeg, dav1d: their own defaults (FFmpeg `-O3`, meson `release` = `-O3`).
- **FFmpeg** is LGPL: no `--enable-gpl/--enable-version3/--enable-nonfree`. `--disable-autodetect`, then by name:
  pthreads, zlib, libopus, libdav1d, libsvtav1, libzimg (zscale, since build 3), libfreetype + libharfbuzz + libfontconfig (drawtext, since build 4), ffnvcodec, cuda (the dynlink loader, not nvcc), nvenc, nvdec, cuvid, x86asm,
  runtime CPU detection. The AppImage's FFmpeg also autodetected vaapi/drm/vulkan/xlib/iconv/bzlib/lzma; our renders
  use none of them.
- **HDR10** (since 2026-12-22): `libsvtav1` (SVT-AV1 v4.3.0, library only, its own `-O3` + LTO) and the 13.0 NVENC
  headers. FFmpeg compiles NVENC's mastering-display and MaxCLL/MaxFALL output only with headers 13.0 or newer
  (`NVENC_HAVE_HEVC_AND_AV1_MASTERING_METADATA`, `libavcodec/nvenc.h`); with older ones they
  silently write none. The cost is the driver: FFmpeg refuses **every** NVENC encode, not only HDR ones, when the
  driver is older than the headers. `av1_nvenc` is given the values too, but no metadata reaches the AV1 stream
  (driver 620.85.02, also with the system FFmpeg 9.1), so AV1 HDR10 needs `libsvtav1`. `validate/hdr10.sh <prefix>`
  checks a build.

  | Headers | Minimum Linux driver (their README) | HDR metadata from `hevc_nvenc` |
  |---|---|---|
  | 12.0 (melty up to v0.1.3) | 520.56.06 | no |
  | 12.1 / 12.2 | 530.41.03 / 550.54.14 | no |
  | **13.0 (pinned)** | **570.0** | yes |
  | 13.1 | 610.0 | yes; nothing else we use |
- **Qt**: qtbase with desktop GL, xcb + GLX and EGL integrations, Widgets/Xml/OpenGL; no DBus, glib, ICU,
  Network, SQL, printing, tests. Bundled harfbuzz, png, jpeg, pcre2; our zlib, freetype and fontconfig. Plugins in
  `lib/qt6/plugins`, relocatable (Qt finds them from `libQt6Core.so`'s location), plus `bin/qt.conf`.
- **Qt's fonts** (since 2026-12-25): with fontconfig, text in SVG files (`qimage`) gets the host's fonts; before, Qt found
  none and drew a box for each letter. Qt takes fontconfig only together with a freetype from outside, so it uses ours.
  Colour emoji are PNG pictures in the font, so that freetype has libpng: Qt's copy, static and hidden
  (`scripts/freetype-png.sh`). Without it Qt leaves gaps. `patches/qtbase/0001`: with `QT_QPA_FONTDIR` set, Qt takes only
  the fonts of that folder, as it did without fontconfig. Meltor chooses the fonts itself that way, and gets the same
  picture from this build and from older ones.
- **Rubber Band** 4.0.0 (since 2026-12-28, for MLT's `rbpitch`): meson, shared library only, with its built-in FFT and
  resampler, so it needs no other library; no command, plugins, JNI or tests. 0.7 MB.
- **MLT**: modules `avformat movit qt6 rnnoise xml normalize xine rubberband` (+ core), `GPL=ON GPL3=OFF RELOCATABLE=ON`.
  With `RELOCATABLE`, melt finds `lib/mlt-7`, `share/mlt-7` and `share/movit` from `/proc/self/exe`/.. and
  **ignores `MLT_REPOSITORY` and `MLT_MOVIT_PATH`** (it still honours `MLT_DATA`, `MLT_PROFILES_PATH`).
- **opus** 1.6.1 without the DNN features (DRED/OSCE/deep PLC, which need a model download). The system libopus
  1.6.1 that encoded v2's Opus has them compiled in; FFmpeg's encoder doesn't request DRED, so this should not change
  the packets, but it is a difference to remember if they differ.

## Changes of MLT

They are commits on the fork, not patches here.

The HLG curve of movit is a patch here (`patches/movit/0002-HLG-curve.patch`), because movit isn't our fork. MLT from 3f63ccb1 on
needs it: `movit.lut3d` and `movit.convert` count on the real curve. Worth sending to ddennedy/movit.

`rbpitch` (723c58f2) uses the finer engine of Rubber Band 4, which MLT's check of the version missed. It also fixes a
crash: sound with more than 10 channels was written past the end of an array on the stack. Worth sending upstream.

**`movit.lut3d`** (864dbedd): a `.cube` 3D table (`resource`) on the graphics card, tetrahedral like FFmpeg's `lut3d`, with
`strength` from 0 to 1 that can have keyframes. It works on the values as they are in the file (R'G'B', Rec.709 or HLG), as
`avfilter.lut3d` does, so the same table gives the same picture. It takes `LUT_3D_SIZE` 2 to 129, `DOMAIN_MIN`,
`DOMAIN_MAX` and Resolve's `LUT_3D_INPUT_RANGE`, and skips other words, comments and a byte order mark. With a broken file it logs an error and leaves the picture as it is. Transparency stays.

## Relocation

`scripts/fixup-prefix.sh` sets every ELF's RUNPATH to `$ORIGIN/<relative path to lib>` with patchelf, writes
`bin/qt.conf`, `share/licenses/` and `VERSION`. `scripts/check-prefix.sh` then requires every `NEEDED` library to be in
the prefix or on the host list (glibc, libstdc++/libgcc_s, glvnd, X11/xcb/xkbcommon), every dependency to resolve
with `ldd`, and no absolute RUNPATH. It also requires `melt`, `ffmpeg`, `ffprobe`, libmovit, the MLT modules with their
data and movit's shaders, and that the prefix's `melt` loads every module.

## Gotchas

- `git submodule add --depth 1 -b <branch>` fails for a non-default branch ("origin/sdk/12.0 is not a commit"):
  `pins.sh` adds at the default branch and then fetches the pinned commit by SHA (GitHub and GitLab allow it).
- The bash tool hook blocks `rm`; scripts that clean generated trees inside the container use `rm`, the host side
  of `build.sh --clean` uses `trash`.
- An incremental build after a pin bump leaves the old version's files in the prefix (e.g. `libavcodec.so.63.1.102`
  next to `63.31.100`; the symlinks point at the new one). Build releases with `--clean`.
- `zscale` comes from zimg (build 3) and `drawtext` from freetype + harfbuzz + fontconfig (build 4); `--disable-autodetect`
  had dropped both. pymlt-gpu `to709` and `compare` work with the prefix's ffmpeg. The render path does not use them.
- fontconfig: built with autotools (2.18.4 needs meson >= 1.11, Debian 13 has 1.7), `--sysconfdir=/etc
  --localstatedir=/var`, so it reads the host's `/etc/fonts/fonts.conf`, fonts and caches like any program there;
  installed via a DESTDIR stage (only the prefix part is copied). Its XML parser is our libxml2. The container gets
  gperf, gettext and autopoint for it. harfbuzz is built without its subset/raster/vector/gpu libraries, png and zlib.
- A module of MLT with a missing symbol builds; `check-prefix.sh` catches it, as melt says "failed to dlopen" at its start.
  `movit.lut3d` needed `#include <Eigen/LU>` for that reason. `ldd -r lib/mlt-7/*.so` finds it.
- `qglsl` renders of fewer than about 25 frames can give an empty file, and `melt file.mkv` without a project isn't
  repeatable in its colours. Tests use a `.mlt` with 40 frames or more.
- zimg 3.0.6 has a nested submodule (googletest, tests only); `pins.sh` initialises nested submodules shallow.
- `build.sh --native` needs meson, nasm and patchelf, which this host (CachyOS) doesn't have installed; only the
  container path has been run so far.

## Sanitizer build (2026-12-22)

`./build.sh --sanitize` builds MLT (framework, melt and our modules) with ASan and UBSan into `out/prefix-sanitize`,
starting from a copy of the last container build, so only MLT is compiled. Work tree: `build/sanitize`; neither the
release prefix nor `dist/` is touched. FFmpeg, movit and Qt are not instrumented.

- `USE_MLT_POOL=0`: MLT's pool recycles frame buffers and rounds their size up, which would hide overflows from ASan.
- libasan and libubsan come from the host (GCC's runtimes; the `check-prefix.sh` exception is for this prefix only).
- Run with `ASAN_OPTIONS=protect_shadow_gap=0:detect_leaks=0:log_path=...` (`protect_shadow_gap=0` is for the NVIDIA
  driver) and `UBSAN_OPTIONS=print_stacktrace=1`. An ASan error stops melt; UBSan only logs `runtime error`.
- `-fsanitize=undefined` does not include float-to-int overflow, and ASan does not see data races.
- With `detect_leaks=1` every melt run reports about 700 bytes (`mlt_profile_clone` in melt, FFmpeg stream metadata), with
  or without our filters.
- After changing pins or rebuilding the release, `trash build/sanitize` first, so the copy is made again.

`./build.sh --sanitize-thread` does the same with ThreadSanitizer, in `out/prefix-sanitize-thread` / `build/sanitize-thread`:

- No NVENC: libnvcuvid starts threads that TSan does not know, and melt crashes inside libtsan. So not through pymlt-gpu:
  run `melt` on the `work/*.video.mlt` of an earlier render with a CPU encoder (`-consumer qglsl 0=avformat:out.mkv
  0.vcodec=ffv1 0.pix_fmt=yuv420p10le 0.mlt_image_format=yuv420p10 real_time=-1 terminate_on_pause=1`).
- `TSAN_OPTIONS=exitcode=0:history_size=4:log_path=...`. Qt, FFmpeg and the driver are not instrumented, so their own
  locking is invisible and they report false races; look only at reports whose accesses are in `framework/` or `modules/`.

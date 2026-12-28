# Licensing

Status: proposal, 2026-12-20. Daniel chooses.

There are two separate questions:

1. **The repo's own files**: build scripts, CMake, docs, tests.
2. **The built prefix tarball**: melt, its modules and the libraries. Its effective licence follows from what it
   links, whatever the repo's licence says.

## Components

| Component | Licence | Kind | Notes |
|---|---|---|---|
| MLT framework (libmlt, libmlt++) | LGPL-2.1-or-later | | |
| MLT modules: core, avformat, xml, rnnoise | LGPL-2.1-or-later | | |
| MLT qt6 module | GPL-2.0-or-later as a whole | GPL-2+ | Mixed files: qtcrop, dropshadow and qglsl are LGPL-2.1+; producer_qimage and qimage_wrapper are GPL-2+ (CMake marks the module "(GPL)"). With `GPL3=ON` it also adds transition_vqm, which is GPL-3; our build turns `GPL3` off, since we don't need it |
| MLT modules: movit, normalize, xine, rubberband | GPL-2.0-or-later | GPL-2+ | |
| melt (the program) | GPL-2.0-or-later | GPL-2+ | |
| Our MLT changes (branch `melty`) | the licence of each file they change: LGPL-2.1-or-later, or GPL-2.0-or-later in movit and rubberband | GPL-2+ | so they can go upstream |
| movit (ddennedy fork) | GPL-2.0-or-later | GPL-2+ | README: "either version 2 or (at your option) any later version" |
| FFmpeg | LGPL-2.1-or-later as configured below | | It becomes GPL-2+ with `--enable-gpl` and GPL-3 with `--enable-version3`; we need neither. **Never** `--enable-nonfree`, `--enable-cuda-nvcc` or `--enable-libnpp`: they make the binaries undistributable. NVENC needs only nv-codec-headers, not the CUDA toolkit |
| nv-codec-headers | MIT | | headers only; the driver's libnvidia-encode is loaded at run time from the system |
| Qt 6 qtbase, qtsvg | LGPL-3.0-only (also GPL-2.0-only or GPL-3.0-only; commercial) | LGPL-3 | We take LGPL-3.0 |
| rnnoise (code and model data) | BSD-3-Clause | | |
| libopus | BSD-3-Clause | | |
| dav1d | BSD-2-Clause | | optional |
| SVT-AV1 | BSD-3-Clause-Clear + Alliance for Open Media Patent License 1.0 | | FFmpeg `libsvtav1` (added 2026-12-22 for HDR10 output). GPL-compatible, and FFmpeg needs no `--enable-gpl`/`version3` for it. The patent licence must travel with the binaries: `PATENTS.md` goes in `share/licenses/svt-av1/`, with the licences of the third-party code compiled in (libaom, fastfeat, safestringlib) |
| `movit.lut3d` (our MLT fork) | GPL-2.0-or-later | GPL-2+ | the licence of the movit module it is in |
| Rubber Band | GPL-2.0-or-later (or commercial) | GPL-2+ | added 2026-12-28 for `rbpitch` with its own FFT and resampler, so nothing else is compiled in |
| libepoxy | MIT | | |
| FFTW 3 | GPL-2.0-or-later | GPL-2+ | movit links it |
| Eigen 3 | MPL-2.0 | | headers, build only; GPL-compatible (not "Incompatible With Secondary Licenses") |
| SDL2 | zlib | | build only, for movit's configure (its tests) |
| libxml2 | MIT | | built from source (v2.13.8) |
| zimg | WTFPL | | FFmpeg `zscale` (added 2026-12-20 for pymlt-gpu `to709`); GPL-compatible |
| FreeType | FTL or GPL-2.0-or-later | | FFmpeg `drawtext` (added 2026-12-20 for pymlt-gpu `compare`) and Qt; taken under FTL |
| HarfBuzz | MIT | | FFmpeg `drawtext` |
| Fontconfig | MIT-style | | FFmpeg `drawtext` and Qt; reads the host's font configuration |

**No component is GPL-2.0-only.** Qt also offers GPL-2.0-only, but we take it under LGPL-3.0. That matters, because
LGPL-3 is not compatible with GPL-2.0-only code.

**Not built** (Shotcut ships them; we don't need them): x264, x265 (GPL-2+), sox, libebur128 (MIT),
frei0r, OpenCV, vid.stab, whisper.cpp.

## Effective licence of the built prefix: GPL-3.0-or-later

- melt and the qt6/movit modules are GPL-2.0-or-later.
- They run in the same process as Qt under LGPL-3.0.
- GPL-2.0-only can't be combined with LGPL-3.0, but GPL-2.0-*or-later* can, as GPL-3.0.
- So the combined binary can only be distributed under **GPL-3.0** (or later). This is the same as Shotcut's AppImage,
  whose `COPYING` is GPL-3.

What distributing the tarball requires: GPL-3 §6 and LGPL-3 §4.

- Ship every component's licence text in `share/licenses/<component>/`.
- Offer the corresponding source. The repo tag plus the exact pinned sources and patches is that source.
  `make source-dist` will build the source tarball that sits next to each binary release.
- Keep the Qt libraries as shared libraries, so they can be replaced (LGPL-3). We build them shared anyway.

**pymlt-gpu stays MIT.** It runs melt as a separate program (subprocess) and does not link to it, so this repo's
GPL does not reach it.

## The repo's own licence: recommendation

**GPL-3.0-or-later**, with SPDX headers in each script. Reasons:

- It matches the only licence the built product can have. Nobody has to explain why the scripts and the binaries
  differ.
- `patches/` holds changes to GPL and LGPL code. Each patch keeps its upstream file's licence. A per-folder
  `patches/<component>/LICENSE` note says which, REUSE-style.
- Shotcut, MLT's main consumer, is GPL-3 too.

Alternative: **MIT** for the scripts, like pymlt-gpu. It is allowed, because build scripts are not derivative works.
But the repo would then hold MIT scripts, LGPL/GPL patches and a GPL-3 product, which is three licences to explain
for no practical gain. I don't recommend it.

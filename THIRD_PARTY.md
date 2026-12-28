# Third-party components

melty's own files (build scripts, CMake, docs) are GPL-3.0-or-later (`LICENSE`). The built prefix combines the
components below; as a whole it can only be distributed under **GPL-3.0-or-later** (`docs/licensing.md`). Every
component's licence files are installed in `share/licenses/<component>/` of the prefix, and the exact version of each
is in `versions.lock` and the prefix's `VERSION`.

| Component | Licence | Source | In the prefix |
|---|---|---|---|
| MLT (framework, melt, modules core avformat xml rnnoise) | LGPL-2.1-or-later | github.com/illescasDaniel/mlt (fork of github.com/mltframework/mlt), branch `melty` | `bin/melt`, `lib/libmlt*`, `lib/mlt-7/` |
| MLT modules movit, normalize, xine, qt6, rubberband; melt | GPL-2.0-or-later | same | `lib/mlt-7/` |
| movit (Shotcut's fork) | GPL-2.0-or-later | github.com/ddennedy/movit, branch `shotcut-opengl3` | `lib/libmovit*`, `share/movit/` |
| FFmpeg (configured LGPL: no `--enable-gpl/version3/nonfree`) | LGPL-2.1-or-later | github.com/FFmpeg/FFmpeg | `bin/ffmpeg`, `bin/ffprobe`, `lib/libav*`, `lib/libsw*` |
| nv-codec-headers | MIT | github.com/FFmpeg/nv-codec-headers | build only (headers) |
| Qt qtbase, qtsvg | LGPL-3.0-only (taken under LGPL-3) | github.com/qt/qtbase, github.com/qt/qtsvg | `lib/libQt6*`, `lib/qt6/plugins/` |
| Qt's bundled 3rd-party code in qtbase (harfbuzz, libpng, libjpeg-turbo, pcre2, double-conversion, md4c, libb2, ...) | their own (MIT, libpng, IJG/BSD, BSD, ...) | inside qtbase `src/3rdparty` | inside `lib/libQt6*`; libpng also in `lib/libfreetype*` |
| rnnoise (code and model data) | BSD-3-Clause | github.com/xiph/rnnoise; model media.xiph.org/rnnoise/models (sha256-pinned) | `lib/librnnoise*` |
| libopus | BSD-3-Clause | github.com/xiph/opus | `lib/libopus*` |
| dav1d | BSD-2-Clause | code.videolan.org/videolan/dav1d | `lib/libdav1d*` |
| SVT-AV1 | BSD-3-Clause-Clear + Alliance for Open Media Patent License 1.0; includes code from libaom (BSD-2-Clause), fastfeat (BSD-3-Clause) and safestringlib (MIT) | gitlab.com/AOMediaCodec/SVT-AV1 | `lib/libSvtAv1Enc*` (FFmpeg `libsvtav1`) |
| libepoxy | MIT | github.com/anholt/libepoxy | `lib/libepoxy*` |
| FFTW 3 | GPL-2.0-or-later | fftw.org release tarball (sha256-pinned) | `lib/libfftw3*` |
| Rubber Band 4 (with its built-in FFT and resampler) | GPL-2.0-or-later; the built-in KISS FFT is BSD-3-Clause and the Speex resampler BSD-style | github.com/breakfastquay/rubberband | `lib/librubberband*` (MLT `rbpitch`) |
| Eigen 3 | MPL-2.0 | gitlab.com/libeigen/eigen | build only (headers) |
| zimg | WTFPL | github.com/sekrit-twc/zimg | `lib/libzimg*` (FFmpeg `zscale`) |
| FreeType 2 | FTL (BSD-style, chosen over GPL-2) | gitlab.freedesktop.org/freetype/freetype | `lib/libfreetype*` (FFmpeg `drawtext`, Qt) |
| HarfBuzz | MIT ("Old MIT") | github.com/harfbuzz/harfbuzz | `lib/libharfbuzz*` (FFmpeg `drawtext`) |
| Fontconfig | MIT-style (HPND) | gitlab.freedesktop.org/fontconfig/fontconfig | `lib/libfontconfig*` (FFmpeg `drawtext`, Qt); uses the host's `/etc/fonts` and fonts |
| libxml2 | MIT | github.com/GNOME/libxml2 | `lib/libxml2*` |
| zlib | Zlib | github.com/madler/zlib | `lib/libz*` |

Build-time only, from the pinned Debian 13 container (not shipped): GCC, CMake, Ninja, Meson, NASM, autotools,
patchelf, and the headers of the libraries the host provides at run time (glvnd GL/EGL, X11/xcb, xkbcommon).

Taken from the host at run time (not shipped): glibc, libstdc++/libgcc_s, the NVIDIA driver, 570 or newer (libcuda,
libnvidia-encode, loaded by FFmpeg at run time), glvnd libGL/libGLX/libEGL/libOpenGL, X11/xcb/xkbcommon client
libraries and a running X server (XWayland); for FFmpeg `drawtext`, the font configuration in `/etc/fonts` and fonts.

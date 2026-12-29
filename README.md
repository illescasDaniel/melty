<p align="center"><img src="assets/icon.svg" width="112" alt="melty icon: three stacked layers melting together into one block"></p>

<h1 align="center">melty</h1>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-blue" alt="GPL-3.0-or-later license"></a>
  <img src="https://img.shields.io/badge/platform-linux%20x86__64%20%2B%20NVIDIA-lightgrey" alt="Platform: Linux x86_64 with an NVIDIA GPU">
</p>

melty builds, entirely from pinned sources, the headless GPU video render stack that
[pymlt-gpu](https://github.com/illescasDaniel/pymlt-gpu) runs: `melt` and MLT 7 (with
[our speed-ups and fixes](https://github.com/illescasDaniel/mlt/tree/melty)), movit, Qt 6, rnnoise, and FFmpeg
with NVENC, SVT-AV1, Opus, dav1d, `zscale` and `drawtext`, including the `ffmpeg` and `ffprobe` tools. Everything lands in one
relocatable folder that replaces the Shotcut AppImage as pymlt-gpu's runtime. Every version is ours to choose, one
line each in [`versions.lock`](versions.lock).

<p align="center"><img src="assets/build.svg" alt="Build: versions.lock pins, build.sh runs a CMake superbuild in a pinned Debian 13 podman container, producing a relocatable prefix, whose binaries are checked for host libraries, then packed as a release that pymlt-gpu uses"></p>

Text version: `versions.lock` (git submodules by commit, tarballs by sha256, `patches/`) → `build.sh`: CMake
superbuild in a pinned Debian 13 podman container with no network → relocatable prefix (`bin/melt`, `bin/ffmpeg`,
`bin/ffprobe`, `lib/`, `share/`) → check that every binary needs only driver-level host libraries → release
`melty-<version>-linux-x86_64.tar.zst` plus its source tarball → pymlt-gpu.

## Quick start

Download `melty-<version>-linux-x86_64.tar.zst` from the [releases](https://github.com/illescasDaniel/melty/releases),
then:

```bash
pymlt-gpu setup --prefix-tarball melty-<version>-linux-x86_64.tar.zst
export PYMLT_GPU_PREFIX=<the folder it prints>   # or: pymlt-gpu render ... --mlt-prefix <folder>
pymlt-gpu render project.mlt out.mp4
```

Or unpack it anywhere (`tar --zstd -xf ...`) and run `bin/melt`, `bin/ffmpeg` or `bin/ffprobe` from it: each binary
finds its libraries, MLT modules and Qt plugins relative to itself. `VERSION` in the folder lists the exact commit of
every component.

## Requirements and limits

- Linux x86_64, glibc 2.38 or newer (built on Debian 13).
- From the host, as with any GPU program: libstdc++, the NVIDIA driver, 570 or newer (NVENC, CUDA), glvnd OpenGL/EGL,
  X11/xcb/xkbcommon client libraries and a running X server (XWayland is fine); for `drawtext`, the fonts and
  `/etc/fonts`.
- Built for pymlt-gpu's renders: only the MLT modules they use (core, avformat, movit, qt6, rnnoise, xml, normalize,
  xine), and rubberband for Shotcut projects with clips at another speed; no GUI, no x264/x265/aom.

## Build it

```bash
git clone --recurse-submodules --shallow-submodules https://github.com/illescasDaniel/melty
cd melty
./build.sh --clean        # -> out/prefix and dist/melty-<version>-{linux-x86_64,source}.tar.zst
```

Needs podman (rootless) and about 6 GB of disk; a clean build takes about 10 minutes on a 32-thread CPU. Move a
component with `scripts/pins.sh set <name> <tag|branch|commit>`. `./build.sh --native` builds on the host instead
(untested). Details: [docs/build.md](docs/build.md).

## Validation

At the first release (v0.1.0), a 4K60 HLG edit (11 min) rendered by pymlt-gpu with melty against the Shotcut AppImage: on
a 100 s window all 6000 frames and the audio are bit-identical (same `--jobs`); the full render passes every check of
[docs/proposal.md](docs/proposal.md) §5 against the AppImage's export, at the same speed (+1.2 %). Method and numbers:
[docs/validation.md](docs/validation.md); the scripts are in [`validate/`](validate/) (most need that
project or the GPU). After v0.3.1, blends of HLG videos are different on purpose, because the old
ones were wrong. `hlg.py`, `layers.py`, `lut3d.py`, `pictures.py`, `rbpitch.sh`, `sound-cuts.sh` and
`sound-start.py` work anywhere with a prefix, `hdr10.sh` with an
NVIDIA card.

## Docs

- [docs/build.md](docs/build.md): flags, layout, relocation, gotchas.
- [docs/inventory.md](docs/inventory.md): which MLT services and libraries a render needs.
- [docs/licensing.md](docs/licensing.md) and [THIRD_PARTY.md](THIRD_PARTY.md): every component's licence and source.
- [docs/status.md](docs/status.md): what is built and what is next.

## License

The build scripts are [GPL-3.0-or-later](LICENSE). The built folder combines GPL-2.0-or-later, LGPL and permissive
components and is distributed as a whole under GPL-3.0; each component's licence is in `share/licenses/` inside it.
Each release carries `melty-<version>-source.tar.zst`, the complete corresponding source.

# AGENTS.md: melty

melty builds, entirely from source, the headless GPU video render stack that pymlt-gpu runs: melt, MLT (with our
patches), movit, Qt, FFmpeg (with NVENC) and their libraries, into one relocatable prefix. It replaces the Shotcut
AppImage that pymlt-gpu runs today. Owner: Daniel (github.com/illescasDaniel). Start by reading `docs/proposal.md`,
`docs/inventory.md` and `docs/licensing.md` (phase 1, 2026-12-20). `$CHANNEL` (the video channel repo) and `$WORK`
(its scratch folder: gpu-perf, melty-val, the GPU lock) are local paths, set in `CLAUDE.local.md` and
`validate/local.env` (both git-ignored).

## Decisions (Daniel, 2026-12-20)

- **Name:** melty (this folder).
- **Licence (D1):** GPL-3.0-or-later for the repo (the built prefix is GPL-3 anyway, `docs/licensing.md`). Add `LICENSE`
  and a `THIRD_PARTY.md` listing every component, its licence and its source.
- **Versions are ours, never the system's.** Every component, Qt and FFmpeg included, is built from a source we pin, and
  any of them can be moved to any version we want (a release, a fork branch, or a master commit such as the FFmpeg
  master we use for waymux recordings in the video repo, `tools/waymux/setup.sh` and a local FFmpeg master build).
  Changing a version is a one-line change in one place (the submodule pin plus `versions.lock` or similar), and the
  build reports the exact commits it used. Nothing links against or falls back to system libraries except the
  driver-level ones that must come from the host: glibc, libGL/EGL/libGLX (vendor), libnvidia-encode/libcuda, X11/
  Wayland client libs if needed. Check every built binary with `ldd` for stray system libs.
- **Layout (D2):** shallow git submodules pinned to exact commits/tags, plus `patches/` and a checksummed tarball list
  for sources without a usable git repo (FFTW, the rnnoise model).
- **Build (D3):** one `./build.sh`: a CMake ExternalProject superbuild run inside a pinned **podman** container
  (Debian 13, pinned digest and snapshot), plus `--native` for quick iteration. Output: a relocatable prefix and
  `melty-<version>-linux-x86_64.tar.zst`.
- **Qt (D4):** from source (qtbase + qtsvg only).
- **FFmpeg CLI (D5):** the prefix ships `ffmpeg`/`ffprobe`, and pymlt-gpu uses them (join, Opus encode, loudness,
  verify) instead of the system FFmpeg.
- **First build (D6):** the Shotcut AppImage's versions (`docs/inventory.md`), so phase 3 can compare against v2
  cleanly; MLT from Daniel's fork github.com/illescasDaniel/mlt, branch `perf/qt-bbox` (local clone
  a local clone). Then upgrade one component at a time, FFmpeg to our master commit first, re-validating
  after each.
- **Extras (D7):** dav1d yes; no x264/x265/aom. SVT-AV1 was a no too; added 2026-12-22 for HDR10 output.
- **Acceptance (D8):** `docs/proposal.md` §5 as written.
- **GitHub (D10):** public at github.com/illescasDaniel/melty since v0.1.0 (2026-12-20). Push, tag or publish a
  release only when Daniel says so.
- **Branches (2026-12-22):** changes are made on `develop`; they go to `main` only once tested and working.

## Phases

1. Inventory, licensing, proposal: done (`docs/`).
2. Build: submodules, patches, `./build.sh`, the container; build on this machine (CachyOS, RTX 4070 laptop, CUDA in
   `/opt/cuda`). Stop and report if a component needs a decision.
3. Validate: point pymlt-gpu at the prefix (branch `perf/parallel-gpu`, clone
   `$WORK/gpu-perf/pymlt-gpu`; add a prefix option, `docs/proposal.md` §4), render the 100 s
   window and then the full ccdv-f project from `$CHANNEL`, and compare against
   `videos/export/ccdv-f-dec-2026-av1-v2.mp4` per §5; speed against 48 min (2882 s).

## Rules

- Delete with `trash`, never `rm` (a hook blocks `rm`).
- Bash scripts: `#!/usr/bin/env bash`. Daniel's interactive shell is fish: commands for him to paste must be
  fish-compatible.
- Build trees, caches and test renders stay on local disk (this folder's `build/`, git-ignored, or
  `$WORK/mlt-stack-inv/`), never on network storage or in `~/.cache`.
- Every GPU job runs under `flock $WORK/.gpu.lock` (the video repo's renders share the GPU).
- Never commit build outputs, tarballs of the prefix or video files.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Record what you learn (versions, build flags, gotchas) in `docs/` in the same session, and keep `docs/status.md`
  (what is built, what passed, what is next) current before ending a session.

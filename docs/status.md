# Status

Updated 2026-12-28.

What comes next: the list at the top of [ideas.md](ideas.md).

## Done

- MLT fork (2026-12-24): all our changes are on one branch, `melty`, its default; `master` follows upstream. The branches
  that older notes name are gone, and their commits are in `melty`: `perf/qt-bbox` `4d685c4f`, `perf/shadow-cache`
  `55901d3f`, `perf/speed` `26240b6e`, `perf/gpu-layers` `245acd2d`, `fix/held-frame` `05436622`, `fix/closed-chains`
  `1b9446c4`, `perf/gpu-encode` `d76fc385`.
- Phase 1: `docs/inventory.md`, `docs/licensing.md`, `docs/proposal.md`; Daniel's decisions in `AGENTS.md`.
- Phase 2: `LICENSE`, `THIRD_PARTY.md`, `versions.lock` + `scripts/pins.sh`, 14 shallow submodules and 2
  sha256-pinned tarballs, `patches/movit/0001`, the superbuild, the Debian 13 container, `build.sh`
  (`docs/build.md`). A clean container build takes about 15 min on this machine; the prefix is 159 MB, the runtime
  tarball 31 MB, the source tarball 152 MB. `scripts/check-prefix.sh` passes in the container and on the host: every
  `NEEDED` library is in the prefix or is glibc, libstdc++/libgcc_s, glvnd (libGLX/libEGL/libOpenGL) or X11/xcb/
  xkbcommon.
- Phase 3 (`docs/validation.md`): pymlt-gpu prefix option on `perf/parallel-gpu` (`4d1b474`, a
  local commit, not pushed). Build 1 (AppImage versions): 100 s window bit-identical to the AppImage (video and
  `audio.wav`); full render passes all of §5 against v2, 2929 s (+1.6 %).
- First upgrade, FFmpeg -> master `39c3d594c4`: window bit-identical again; full render 2917 s (+1.2 %), AV1
  bitstream and `audio.wav` identical to build 1, so §5 passes.
- zimg added (FFmpeg `zscale`, build 3) and freetype + harfbuzz + fontconfig (`drawtext`, build 4): pymlt-gpu `to709`
  and `compare` work with the prefix's ffmpeg; the window with `--jobs 3` stays bit-identical.

## Chosen here, for Daniel to confirm

- zlib v1.3.1 and libxml2 v2.13.8 built from source (the AppImage took them from its build host).
- libstdc++/libgcc_s from the host, as with the AppImage (AGENTS.md lists only driver-level host libs).
- rnnoise and movit at -O2 since v0.1.1 (rnnoise with `-ffp-contract=off`; audio bit-identical), MLT at -O3.
- opus 1.6.1 without DRED/OSCE/deep PLC (no model download).
- fontconfig 2.18.4 reads the host's `/etc/fonts` and fonts (`drawtext` in pymlt-gpu `compare`, and Qt for text in SVG files); FreeType
  taken under its FTL licence.

## Released (2026-12-20/21)

- melty **v0.1.3** (MLT `perf/speed`: no input copy, deferred 420 conversion, dropshadow fast path, always on: 54 s
  window 162 -> 135 s, bit-identical), installed by pymlt-gpu **0.6.0** (local uv tool install upgraded, v0.1.2 trashed).
- melty **v0.1.2** (dropshadow shadow cache: 100 s window 396 -> 348 s, bit-identical; FFmpeg unstripped), **v0.1.1**
  (rnnoise and movit at -O2, audio pass 2.3x faster, output bit-identical) and **v0.1.0**: public repo
  github.com/illescasDaniel/melty, releases with the runtime and source tarballs and
  SHA256SUMS. The public history starts at the v0.1.0 commit (local paths trimmed); the earlier local history is the
  local branch `pre-release-history` (not pushed). A fresh `git clone --recurse-submodules --shallow-submodules`
  matches every pin; the two tarball sources come with `build.sh` (`pins.sh sync`).
- pymlt-gpu **0.5.1** (installs melty v0.1.2), **0.5.0** (memory cap from RAM; installs melty v0.1.1), **0.4.0** (`setup` downloads melty and makes it the
  default runtime) and **0.3.0** on PyPI and GitHub (main fast-forwarded from `perf/parallel-gpu`): melty prefix support,
  parallel GPU workers. `pip install pymlt-gpu==0.3.0` + `PYMLT_GPU_PREFIX` sees melty v0.1.0.
- melty **v0.2.0** (2026-12-22; GPU rounded shadow, SVT-AV1, NVENC headers 13.0, driver 570+). Checked from the release
  tarball: the ccdv-f window in 85 s (hash `bfd5026ac0f2`), `validate/hdr10.sh` OK, pymlt-gpu's 6 HDR10 render tests, and
  a 10 s `--youtube` sample of ccdv-f. pymlt-gpu 0.8.0 installs it (tag pushed; PyPI through its Release workflow).
- melty **v0.2.1** (2026-12-23; held-frame fix, only MLT changed). Checked from the release tarball: the held-frame
  repros, `validate/hdr10.sh`, and ccdv-f 4000-5499 (GPU shadow) identical to v0.2.0. meltor's repo pins it (50 tests pass,
  8 s of its demo identical) and meltor 0.1.1 on npm installs it. pymlt-gpu 0.8.0 still installs v0.2.0; its README points to meltor.

## Next

- **Not released (2026-12-28)**: `movit.lut3d`, `.cube` tables on the GPU, and MLT's rubberband module with Rubber Band 4.0.0,
  so that `rbpitch` in Shotcut projects works. The changes of MLT are PR 1 of the fork; merge it with a merge commit, so that
  the pin stays on its branch `melty`. Built and checked in a container without an NVIDIA card (end of `docs/validation.md`).
  To do: a render on a real card, then a release, then Meltor's pin.
- **Not released (2026-12-28)**: HLG videos are blended in linear light, with the colours of BT.2020 (`patches/movit/0002`, the last
  three commits of PR 1 of the MLT fork; numbers at the end of `docs/validation.md`). Fades and blends of HLG videos look different.
  To do: `validate/hlg.py` on the RTX 4070 (look at the dark clip and the greys), compare a real HLG video, then the changes in
  Meltor that are listed there, together with its pin. For Daniel to decide: §5 of the proposal compares with an export that
  has the old blends, so for HLG it needs a new one to compare with.
- **MLT, after a test campaign (2026-12-28, not released)**: branch `claude/qa-fixes` of the fork, on top of its PR 1. Opacity of
  `movit.rect` and of frames, fades on the lowest track, clips of BT.601 and Rec. 709 after each other, sound that starts late,
  mono from stereo, pictures one frame early, names with `%`, and errors with exit code 1 where `melt` crashed, hung or wrote
  something wrong (end of `docs/validation.md`; `validate/layers.py`, `sound-start.py` and `pictures.py` show them). Checked with
  Mesa's software renderer only: full container build `v0.3.1-12-g8cd5fbf`, all scripts in `validate/` that need no
  NVIDIA card pass. To do on the RTX 4070: these scripts, a render over CUDA and NVENC, hardware decoding (the loop
  that finds a picture in a file is largely new), and a real Shotcut project next to its last render.
- **Scripts, after a test campaign (2026-12-28, not released)**: `pins.sh set` in a clone without its submodules changed
  melty's own repository; `check-prefix.sh` passed an empty prefix, and one with a module that melt can't load; a
  difference or FAIL in `compare.sh` and `reds.sh` was exit code 0. `scripts/test.sh` tests all that. To do: a real
  build, because `check-prefix.sh` now also starts the prefix's melt, in the container too.

- **Speed review (2026-12-23, `docs/perf-review.md`, results at its end)**: every patch built and timed on v0.2.2. Kept, on by
  default and released in v0.3.0: frames go from the GPU straight to NVENC, held clips and stills are uploaded once, and ProRes
  is decoded a frame ahead. 31.6 -> 65.2 fps on a real 4K60 window, bit-identical (MLT branch `perf/gpu-encode`). v0.3.0
  also ends with an error where melt crashed or went on after one (`docs/validation.md`, last section).

- **Sanitizers (2026-12-22, on `develop`)**: `./build.sh --sanitize` (ASan + UBSan on MLT); windows clean and identical to
  v0.2.0; `--sanitize-thread` (TSan): no race in MLT (end of `docs/validation.md`). Open: clamp absurd shadow offsets.
- **Held-frame fix (2026-12-23, released in v0.2.1)**: a render piece starting after a clip's last frame gave white
  frames, or crashed with ProRes 4444; held SD/full-range clips changed colour. Fixed in the MLT fork (`fix/held-frame`,
  `05436622`); test windows identical to v0.2.0 (`docs/validation.md`, last section). Worth sending
  upstream.

- **Closed-chains fix (2026-12-23, released in v0.2.2)**: melt crashed when a playlist with `autoclose` closed a clip whose
  frames still waited for the encoder (short clips or gaps). Fixed in the MLT fork (`fix/closed-chains`, `1b9446c4`);
  `validate/autoclose.sh`, results at the end of `docs/validation.md`. Worth sending upstream.
- **Exact sound of cut sources (2026-12-26, released in v0.3.1)**: Opus, MP3, AAC and Vorbis files were up to 23 ms off after a cut.
  Fixed in the MLT fork (`fe8e26bb`, `53662c5c`); `validate/sound-cuts.sh`, results at the end of `docs/validation.md`. Worth sending upstream.
- **Speed experiments (2026-12-21, `docs/perf-experiments.md`)**: the three winning patches (no input copy, deferred 420
  conversion, dropshadow fast path) are now MLT's default behaviour, no flags (fork branch `perf/speed`, pushed; the
  fork's `develop` keeps all experiments as opt-in flags): 54 s window 162 -> ~133 s (-18 %, 1.21x), bit-identical.
  Released as melty v0.1.3, installed by pymlt-gpu 0.6.0.
- **Crop and shadow on the GPU (2026-12-22, end of `docs/perf-experiments.md`)**: `movit.rounded_shadow`, released in
  v0.2.0 (MLT fork `perf/gpu-layers` `245acd2d`, pushed): window 120 -> 80 s (1.5x), about 60 dB before the encoder.
  pymlt-gpu 0.8.0 (branch `feat/gpu-shadow`, on `feat/hdr10-pq`) swaps the filter in when it renders, so projects don't
  change. A full ccdv-f render with it is not done.
- **HDR10 output (2026-12-22)**: released in v0.2.0. SVT-AV1 v4.3.0 (`libsvtav1`) and NVENC headers 12.0 -> 13.0, so
  `libsvtav1` and `hevc_nvenc` write the mastering-display and MaxCLL/MaxFALL metadata (`docs/build.md`, HDR10; results in
  `docs/validation.md`). **Minimum NVIDIA driver 520.56.06 -> 570.0 for every NVENC encode.**
- CPU profile done (`docs/profile.md`). MLT now pinned to `perf/shadow-cache` `55901d3f` (dropshadow cache: window
  396 -> 348 s, bit-identical); FFmpeg built unstripped. Released as melty v0.1.2 (MLT branch pushed;
  pymlt-gpu 0.5.1 installs it; the local uv tool install uses both, v0.1.0/v0.1.1 trashed). Remaining CPU work (premultiplied dropshadow, ProRes swscale, async read-back) needs §5 tolerances
  or a consumer change. The full ccdv-f render is not re-timed on this build yet.
- Local paths (`$CHANNEL`, `$WORK`) live in `CLAUDE.local.md` and `validate/local.env` (git-ignored).
- Further upgrades, one at a time (Qt, MLT master, movit, ...), each re-validated the same way.
- `--native` is untested (the host lacks meson, nasm, patchelf).

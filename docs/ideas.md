# Ideas: later improvements to melty and pymlt-gpu

Each change is re-validated against `docs/proposal.md` §5 (output identical or within tolerance, speed measured
against the previous build). Status as of 2026-12-20 below each idea: **done**, **skipped** (with why) or open.

## Next (2026-12-24)

For melty and [Meltor](https://github.com/illescasDaniel/meltor), which runs it. Each one starts only when Daniel says so.

1. **movit: measure first.** Since v0.3.0 the graphics card is the limit (`perf-review.md`: 85-90 % busy, NVENC near 100 %
   at times), but only the CPU was ever profiled. Find out which movit steps take the time on a real video. If one or
   two stand out, try a small patch in `patches/movit` before a fork: merge steps, or skip layers that are fully
   covered. If it is mostly the encoder, stop there.
   **Done (2026-12-25), closed:** a patch of movit gives 1-2 % at most.
2. **Meltor: draw the scenes faster.** Probably the biggest gain for a whole video: a Blender scene of 2 s with Cycles
   took 15-18 minutes, longer than the export of a 15-minute video.
   **Done** in Meltor 0.2.5.
3. **Meltor: smaller transparent clips.** They are ProRes 4444, about 2 GB for a scene of 45 s. **Done** in Meltor 0.2.5.
4. **A newer MLT.** Upstream is about 50 commits ahead of the base of our branch `melty`, with conflicts in the core files.
   It has three security fixes (XML, image sequences); not checked yet if they affect melty. Needs all picture, speed
   and crash checks and a release.
5. **Replace Qt** (medium term, perhaps before 1.0). For a smaller engine that is simpler to build; little or no speed is
   expected. Three things need another way:
   - the OpenGL context for movit (the `qglsl` consumer): EGL without a window could also end the need for an X
     server. It must be desktop GL, not GLES, and work with the frames that go straight to NVENC;
   - still images (`qimage`): FFmpeg can read PNG and JPEG; SVG needs another library;
   - rounded corners and shadows on the CPU (`qtcrop`, `dropshadow`): `movit.rounded_shadow` already does most of them; the
     cases that fall back to the CPU remain. Projects must still open in Shotcut.

6. **HLG in linear light**: movit blends HLG on the Rec.709 curve (end of `validation.md`). A fix changes how fades and blends
   of HLG videos look; compare on a real video first.

Not worth it for speed: forks of FFmpeg, Qt, rnnoise or the other libraries. Faster CPU code gains little now, and lighter
NVENC presets gained 2-4 %.

## melty (the engine)

- **Compiler flags.** movit and rnnoise are built at `-O0` to match Shotcut for the phase 3 comparison. Try `-O2`/`-O3`
  (rnnoise on the CPU side is the likely win).
  **Done (v0.1.1):** both at `-O2`, rnnoise with `-ffp-contract=off` so no FMA fusion changes its rounding. The 100 s
  audio pass alone: 36.0 s -> 15.5 s (2.3x, two runs each), `audio.wav` bit-identical; the 100 s window with
  `--jobs 3`: 6000/6000 frames and the audio bit-identical to the AppImage reference, wall 414 -> 408 s (noise: the
  audio pass runs on the CPU while the GPU renders, so it was never the bottleneck; the gain is ~3 CPU minutes per
  full render left to the video workers). movit at -O2 changed nothing measurable (its work is on the GPU). `-O3`
  not tried: -O2 already removes the -O0 stack traffic, and -O3 would need the same re-validation for little more.
- **CPU target and LTO.** `-march=x86-64-v3` (AVX2) and LTO across MLT, movit and FFmpeg. Note a v3 build would not
  run on CPUs without AVX2.
  **Skipped:** the prefix would stop running on CPUs without AVX2, and the hot paths already pick AVX2 at run time
  (FFmpeg and rnnoise dispatch by CPU, dav1d too); LTO across autotools/CMake/meson components is a large build change
  for an uncertain gain on a GPU-bound render. Worth it only after profiling shows CPU-side hot spots.
- **Newer components, one at a time.** FFmpeg master first (already planned), then movit, then MLT upstream rebased
  with our `perf/qt-bbox` changes.
  **FFmpeg master done (v0.1.0, `39c3d594c4`).** The rest **skipped for now:** each needs its own clean build and a
  full re-validation (window plus the 48 min render), so they don't fit together with other changes.
- **Profile `melt`.** `perf` and Nsight on a real render: where the time goes (GPU uploads and readbacks, Qt CPU
  filters, encode).
  **Done with `perf` (2026-12-20), see `profile.md`:** the render is bound by MLT's one render thread per worker, not
  the GPU. Biggest CPU costs on it: movit's final read-back (~30 %), the qt `dropshadow` filter (~22 %, plus Qt's
  thread pool) and swscale conversions (~19 %). Nsight not tried. The dropshadow cache took the window from 396 to
  348 s, bit-identical (`profile.md`, "What was done").
- **Distribution.** Publish `melty-<version>-linux-x86_64.tar.zst` as a GitHub release (only when Daniel says so);
  note the host needs glibc ≥ 2.41 (Debian 13) and an NVIDIA driver with NVENC.
  **Done:** github.com/illescasDaniel/melty releases (v0.1.0, v0.1.1), with the source tarball and SHA256SUMS. The
  binaries need glibc 2.38+ (highest symbol version used), not 2.41.

## pymlt-gpu (the driver)

- **Install melty itself.** `setup --prefix-tarball` (or download by pinned URL + sha256) so users get the prefix with
  one command, as `setup` gets the AppImage today.
  **Done (pymlt-gpu 0.4.0):** `pymlt-gpu setup` downloads the tested melty release, checks its SHA256SUMS, unpacks
  it into `~/.local/share/pymlt-gpu` and points the `melty` link there, which makes it the default runtime.
- **Generalise `auto_jobs()`** (`pymlt_gpu/render.py`), today tuned for the RTX 4070 laptop:
  - RAM cap from the machine's available memory (for example 70% of `MemAvailable`) instead of the fixed `20G`.
    **Done (pymlt-gpu 0.5.0), from `MemTotal`:** `--memory-max auto` (the default) is 20G, or 70 % of the RAM where
    that is less (16 GB -> 11G -> 1 worker). Not `MemAvailable`: on this 32 GB laptop it is ~23 GB with the desktop
    open, and 70 % of it (16G) would have cut the 3 workers that a full render needs (slice peak 18-20 GB) to 2.
    This machine keeps 20G and 3 workers (checked); the smaller-machine case is covered by unit tests only.
  - Per-worker VRAM (2000 MiB) and RAM (about 6.5 GB) costs scaled to the project's resolution and frame rate; they
    were measured on 4K60 HLG.
    **Skipped:** only 4K60 HLG has been measured; scaling by pixels would be a guess. Needs a 1080p project rendered
    with 1-3 workers first (that is what `calibrate` below would do).
  - Worker limit from the GPU (VRAM, NVENC session limit of consumer cards) instead of the fixed `MAX_AUTO_JOBS = 3`.
    **Skipped:** 4 workers were slower than 3 on this card for reasons not yet understood (RAM reclaim is the guess),
    so raising the limit elsewhere has no measurement behind it; it belongs with `calibrate`.
- **`pymlt-gpu calibrate`.** Render a short sample with 1, 2, 3… workers, record fps and peak VRAM/RAM, stop when
  speed stops improving, save the best setting per machine and resolution; `auto_jobs()` reads it, falling back to
  the estimate.

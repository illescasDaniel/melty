# Ideas: later improvements to melty and pymlt-gpu

Not scheduled. Each starts only after phase 3 passes, and each change is re-validated against `docs/proposal.md` §5
(output identical or within tolerance, speed measured against the previous build).

## melty (the engine)

- **Compiler flags.** movit and rnnoise are built at `-O0` to match Shotcut for the phase 3 comparison. Try `-O2`/`-O3`
  (rnnoise on the CPU side is the likely win).
- **CPU target and LTO.** `-march=x86-64-v3` (AVX2) and LTO across MLT, movit and FFmpeg. Note a v3 build would not
  run on CPUs without AVX2.
- **Newer components, one at a time.** FFmpeg master first (already planned), then movit, then MLT upstream rebased
  with our `perf/qt-bbox` changes.
- **Profile `melt`.** `perf` and Nsight on a real render: where the time goes (GPU uploads and readbacks, Qt CPU
  filters, encode).
- **Distribution.** Publish `melty-<version>-linux-x86_64.tar.zst` as a GitHub release (only when Daniel says so);
  note the host needs glibc ≥ 2.41 (Debian 13) and an NVIDIA driver with NVENC.

## pymlt-gpu (the driver)

- **Install melty itself.** `setup --prefix-tarball` (or download by pinned URL + sha256) so users get the prefix with
  one command, as `setup` gets the AppImage today.
- **Generalise `auto_jobs()`** (`pymlt_gpu/render.py`), today tuned for the RTX 4070 laptop:
  - RAM cap from the machine's available memory (for example 70% of `MemAvailable`) instead of the fixed `20G`.
  - Per-worker VRAM (2000 MiB) and RAM (about 6.5 GB) costs scaled to the project's resolution and frame rate; they
    were measured on 4K60 HLG.
  - Worker limit from the GPU (VRAM, NVENC session limit of consumer cards) instead of the fixed `MAX_AUTO_JOBS = 3`.
- **`pymlt-gpu calibrate`.** Render a short sample with 1, 2, 3… workers, record fps and peak VRAM/RAM, stop when
  speed stops improving, save the best setting per machine and resolution; `auto_jobs()` reads it, falling back to
  the estimate.

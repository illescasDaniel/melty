# Speed review (2026-12-23)

Results at the end. Some `MLT_*` variables named here were experiments and are not in the fork's `melty` branch that
`versions.lock` pins. Review by Fable 5.2 on a chosen file list, main code claims then checked by Opus 5.6. Reference: 54 s window, `--jobs 3`, `movit.rounded_shadow`: 80 s. Earlier work:
`perf-experiments.md`.

## Where the time goes

Sampled for 10 s on a live meltor render (another project, 3 workers, 47 fps total, GPU 60 %; user space, no call
stacks). The GL render thread of every worker is at 93-101 %; encoder and decoder threads have slack. Its time:

| | Fast worker (52 ms/frame) | Slow worker (107 ms/frame) |
|---|---:|---:|
| NVIDIA driver (probably uploads and read-back) | 31 % | 37 % |
| memcpy | 24 % | 26 % |
| RGBA16 -> planar loop in `render_frame_ycbcr` | 22 % | 12 % |
| mutex/clock calls, probably the driver waiting for the GPU | 20 % | 12 % |
| swscale, ProRes 4444 -> RGBA | - | 8 % |

`render_frame_ycbcr` reads 66 MB per 4K frame and rewrites it as 50 MB of yuv444p10; yuv420p10 is 25 MB.

## Ideas (gains are estimates)

| # | Idea | How | Expected | Pixels |
|---|---|---|---|---|
| 0 | Measure first | timers around render, `glReadPixels`, `glMapBuffer`, the loop; a call-stack profile | - | same |
| 1 | Planar read-back | `YCBCR_OUTPUT_PLANAR` + `render_to_texture` to 3 R16 textures, read straight into the planes | 10-13 ms/frame | should be identical |
| 2 | Overlap GPU and CPU | PBO ring + fence; map frame N while N+1 is prepared; hold one frame in `consumer_read_ahead_thread` | ~10 ms/frame if the wait is real | identical |
| 3 | Fewer decoded-frame copies | (a) skip the image cache on sequential renders (error concealment must keep its own reference); (b) give movit the decoder's planes | 3-6 ms each | identical |
| 4 | Less VRAM per worker, then 4-6 workers | `buffer=2 0.buffer=2`; or release the output texture right after the read-back (today each queued frame holds 66 MB) | 0-30 %, low confidence | identical for the same pieces |
| 5 | 4:2:0 in the shader | half-size chroma pass, read back yuv420p10 (25 MB) | 3-5 ms more, less memory traffic | chroma changes slightly |
| 6 | Stills uploaded once | `producer_qimage` copies and movit uploads the same image every frame | 6-9 ms per frame with a full-size still | identical |
| 7 | ProRes 4444 | retest p6 (decode ahead); or convert in a shader | ~8 % in those stretches | p6 identical, shader changes |
| 8 | GL -> CUDA -> NVENC, no RAM | register the GL texture with CUDA | ~3 ms after 1, 2, 5 | to check |
| 9 | NVENC `p5`, split encode | consumer options | only near 90 fps | p5 changes quality |
| 10 | Pipeline tail | loudness pass earlier, no per-piece frame count | seconds per render | same |

Order: 0, 4 (settings only), 1, 3a, 2, 3b, profile again, then 6, 5, 7, and 4 and 9 again. 1 is the first half of 5;
2 and 5 make 8 mostly pointless.

Rejected: NVDEC with a copy back to RAM as a main bet (decoding is off the critical thread, and
`av_hwframe_transfer_data` runs on it; `MLT_AVFORMAT_HWACCEL=cuda` still allows a free test run), `-march=x86-64-v3`
(memory-bound loops), 10-bit intermediate textures (precision).

Not checked: who calls the memcpy and mutex time, the number of NVENC engines, piece start-up time.

## Patches (2026-12-23)

One per idea, written by Sonnet agents and reviewed by Opus 5.6. All opt-in, local and unpushed; MLT branches start at
`05436622`, worktrees next to this repository in `mlt-wt/`. **Only syntax checks and small CPU tests so far: nothing is
built into MLT, run on the NVIDIA GPU or timed.**

| # | Branch | Switch | Known before the first run |
|---|---|---|---|
| 0 | `exp/q0-timers` | `MLT_MOVIT_TIMERS=1` | prints at exit; doesn't cover the planar path of 1 |
| 1 | `exp/q1-planar-readback` | `MLT_MOVIT_PLANAR_READBACK=1` | same pixels on llvmpipe |
| 2 | `exp/q2-overlap-readback` | `MLT_MOVIT_ASYNC_READBACK=1` | queue tested on the CPU |
| 3a | `exp/q3-frame-copies` `1c5367e1` | `MLT_AVFORMAT_NO_IMAGE_CACHE=1` | same pixels on the CPU |
| 3b | same, `a4856ad2` + `d75a174b` | `MLT_AVFORMAT_BORROW_PLANES=1` (needs 3a) | logs borrowed/copied counts at close (`-verbose`) |
| 4 | `exp/q4-release-texture` | `MLT_MOVIT_RELEASE_TEXTURE=1` | |
| 5 | `exp/q5-gpu-420` (on 1) | `MLT_MOVIT_GPU_420=1` | same chroma as swscale in CPU tests |
| 6 | `exp/q6-stills` | `MLT_STILL_UPLOAD_ONCE=1`, `_MB` (256) | |
| 7a | `exp/q7-prores` `6f843c2b` | `MLT_AVFORMAT_DECODE_AHEAD=1` (2: every source) | same pixels on the CPU |
| 7b | same, `30b15d6c` | `MLT_MOVIT_YUVA444P12=1` | up to ~1 code of 8 bits off; crop -> convert wiring never run |
| 8 | `exp/q8-cuda-encode` | `MLT_MOVIT_CUDA_ENCODE=1` | prototype; falls back silently: check the log for `frames go to the encoder on the GPU`; no fallback if the real encoder open fails; ~225 MB more VRAM per worker (estimate) |
| 9, 10 | pymlt-gpu `exp/q10-tail` | `PYMLT_GPU_MELT_ARGS="..."` | preset, split encode, `buffer=2`; tail changes |

Merging: 0, 1, 2, 4 and 5 all edit `render_frame_ycbcr`; 2's async condition must be extended to 5; 3 and 7 both edit
`producer_get_image` and wrap the same call in `movit.crop` (keep both hints); 3b, 6 and 7b edit `convert_image` and
`mlt_movit_input`; 8 replaces the read-back, so it is an alternative to 1, 2 and 5.

Don't use interlaced sources for bit-identity: an agent's CPU harness gave deinterlaced frames that depend on
uninitialised memory in the base too (probably yadif; not pinned down).

## Test plan

An older project of `$CHANNEL` (all clips present), frames 21060:24299 (54 s, mixed layers),
`--jobs 3`. Baseline and timers, then each switch alone (speed, peak VRAM, decoded-frame hash), `buffer=2` with 4-6
workers, then the best combination. The ccdv-f window can't be used: its 17 panel and 8 rail clips are missing.

## Results (2026-12-23, on v0.2.2)

All patches were merged onto MLT `1b9446c4` (v0.2.2) in the fork's local branch `exp/speed`, built with
`mlt-wt/build-mlt.sh` and timed with `mlt-wt/b3.sh`: three melts at once, 600 frames each, from the render copy of
a real 15-minute edit (4K60 HLG: camera, scene, and a transparent ProRes 4444 frame that is held on its last
picture for most of the video), `av1_nvenc` p6. Every row but 7b decodes to exactly the frames of v0.2.2.

| Switches | Time | fps |
|---|---:|---:|
| v0.2.2; the new build with everything off | 56.9 s; 56.8 s | 31.6; 31.7 |
| 1 planar read-back | 49.9 s | 36.1 |
| 2 overlap | 54.6 s | 33.0 |
| 3a no image cache; 3a + 3b | 59.2 s; 56.5 s | 30.4; 31.9 |
| 4 release texture | 52.0 s | 34.6 |
| 5 4:2:0 on the GPU | 45.4 s | 39.7 |
| 6 stills (no still image in this project) | 57.2 s | 31.5 |
| 7a decode ahead; 7b ProRes in a shader (other pixels) | 57.3 s; 55.8 s | 31.4; 32.3 |
| 5 + 2; 5 + 2 + 4 + 3 | 40.6 s; 38.9 s | 44.4; 46.3 |
| 8 GPU to NVENC | 35.8 s | 50.2 |
| 8 + 3 | 36.2 s | 49.7 |
| 5 + 2 + 4 + 6 with held clips | 34.6 s | 52.0 |
| **8 + 6 with held clips** | **30.4 s** | **59.2** |

- **Held clips** (new, part of 6): the image cache copied a held picture for every frame, movit copied it again and
  uploaded it. Now those frames share one copy and one texture, if only movit reads it.
- **Kept: 8, 6 and 7a**, released in v0.3.0 (MLT branch `perf/gpu-encode`) and on by default.
  `MLT_MOVIT_CUDA_ENCODE=0`, `MLT_STILL_UPLOAD_ONCE=0` and `MLT_AVFORMAT_DECODE_AHEAD=0` turn them off. The others add
  nothing to 8, or do the same job.
- **7a pays once 8 is there**: 28.5 / 28.2 s -> 27.2 / 27.0 s (two workers, 900 frames each, alternating), 28.6 -> 27.4 s
  with three. A clip that is held on its last picture is left to the held-clip path. All three, three workers: **27.6 s, 65.2 fps**.
- Now the graphics card is the limit (85-90 % busy, NVENC near 100 % at times): in this window two workers are as fast as
  three (63 fps, a third less graphics memory and RAM), and presets p5 and p4 gain 2-4 %, so p6 stays.
- With Meltor 0.2.2 (`--engine`), old against new, picture and sound identical: HDR10 stretch of 30 s 77 -> 47 s, Short
  25 -> 22 s, demo 36 -> 26 s, website film 55 -> 44 s, `hevc_nvenc` 20 -> 19 s.
- The whole edit in HDR10 (55,420 frames, `--memory-max 12G`, 8 and 6 only): one worker 1115 s (49.7
  fps), two 801 s (69.2 fps); 55-63 dB against the last export, a separate encode. Meltor 0.2.2 counts 6.5 GB of RAM for each
  worker, so it takes one there. One melt needs up to 2.7 GB (anonymous and shared), so 0.2.3 counts 4. With all of
  v0.3.0 and three workers: **759 s, 73.0 fps**.
- Three workers against two, whole Meltor renders: demo 25 / 29 s, website film 41 / 45 s, one minute of HDR10 65 / 71 s, a
  Short 20 / 26 s. So three stay the most.

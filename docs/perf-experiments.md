# Speed experiments on the render thread (2026-12-20/21)

Follow-up to `profile.md`. Each idea was written as an opt-in patch (environment variable, default off) on its own
branch of the MLT fork (`exp/p1-…` to `exp/p9-…`), written by subagents in worktrees (`~/Projects/Code/C++/mlt-wt/`),
reviewed, and merged into the fork's `develop` so one build runs every variant. Ideas came from this session and two
reviews by Fable 5.2 (before and after the first round; p8, p9 and the P-core run came from the second). With every
variable unset the build renders the same frames at the same speed as v0.1.2 (run `off`). Some of these variables are
not in the fork's `melty` branch that `versions.lock` pins.

## Result

**Best bit-identical setting: `MLT_DROPSHADOW_FAST=1 MLT_MOVIT_NO_INPUT_COPY=1 MLT_MOVIT_DEFERRED_READBACK=1`.**
The 54 s sample renders in **133.4-134.0 s instead of 161-162 s (-18 %, 1.21x)**, using 11 % less CPU (680 vs 767
CPU s), and every decoded frame hashes the same as v0.1.2. The slowest stretch (frames 4860-5459 on one worker)
goes from 90 s to 68 s (1.32x).

2x is not reachable bit-identically with what was tried: what remains is Qt's 64-bit compositing on its thread
pool (52 % of samples in the slow stretch), memcpy and the NVIDIA driver on the render thread, and decoding.

## Method

- Sample: frames 4260-7499 (3240 frames, 54 s) of the ccdv-f project, `--jobs 3` (9 pieces). It holds the
  slowest stretch of the edit (frames 4860-6059 at ~5 fps per worker; the rest at 13-17 fps).
- `mlt-wt/bench2.sh NAME PREFIX [render args]` with the variant's env vars: `validate/render.sh` under the GPU lock,
  `perf stat -e task-clock` around pymlt-gpu (CPU seconds of all processes), and a hash of every decoded frame
  (`ffmpeg -f hash -hash murmur3`; the first four runs used `framemd5`). Same hash = bit-identical frames.
  Different piece counts (`--jobs 4`) give a different, equally valid, stream (keyframes move), so no hash compare.
- Raw numbers: `mlt-wt/results.tsv`. Noise: about ±1.5 s (see the repeats).
- Wall time includes the audio pass, the join and the checks (about 8 s).

## The patches

| # | Env var | What it does | Branch head |
|---|---|---|---|
| p1 | `MLT_SWS_SLICES=N` | avformat: the RGB conversion (ProRes 4444 yuva444p12 → rgba) in N column strips on MLT's slice pool | b8e618dd |
| p3 | `MLT_MOVIT_NO_INPUT_COPY=1` | movit.convert takes over the frame's own image buffer instead of copying it (`make_input_copy`); adds `mlt_properties_get_destructor` to the framework | daa1a477 |
| p5 | `MLT_MOVIT_DEFERRED_READBACK=1` | the read-back stays yuv444p10; the 4K yuv444p10 → yuv420p10 conversion moves from the render thread to the encoder thread | dc71f65a |
| p6 | `MLT_AVFORMAT_DECODE_AHEAD=1` | each avformat producer decodes and converts frame N+1 on a worker thread | b513376f |
| p7 | `MLT_DROPSHADOW_CLIP=1` | dropshadow does not draw the shadow under the layer's opaque interior | 9ea869e1 |
| p8 | `MLT_DROPSHADOW_FAST=1` (`_VERIFY=1` checks every frame) | dropshadow with a static layer: outside the layer the first frame's output is replayed, the opaque interior is left as is, only the edge ring is drawn by Qt (supersedes p7) | 925a9132 |
| p9 | `MLT_QTCROP_FAST=1` (`_VERIFY=1`) | qtcrop rounded rect: the interior is left as is, only the corner/edge strips are drawn by Qt | b617b4e7 |
| - | `__GL_YIELD=USLEEP` | the NVIDIA driver yields instead of spinning | - |
| - | `--jobs 4`, consumer `buffer=4` | a 4th worker; a smaller frame queue to fit VRAM | - |
| - | `taskset -c 0-15` | P-cores only | - |

## Runs

| Run | Variant | Wall s | CPU s | Frames |
|---|---|---:|---:|---|
| base1, base2 | melty v0.1.2 | 162.4, 161.9 | 765, 769 | reference |
| off | `develop` build, all off | 161.0 | 767 | identical |
| yield1, yield2 | `__GL_YIELD=USLEEP` | 162.4, 161.9 | 772, 773 | identical |
| p1 | `MLT_SWS_SLICES=4` | 164.5 | 843 | identical |
| p3 | no input copy | 151.9 | 745 | identical |
| p5 | deferred conversion | 155.5 | 811 | identical |
| p6 | decode ahead | 162.0 | 844 | identical |
| p7 | shadow clip | 155.9 | 743 | identical |
| p8 | **dropshadow fast** | **147.4** | 662 | identical |
| p9 | qtcrop fast | 158.4 | 755 | identical |
| c_all | p1+p3+p5+p6 | 149.4 | 958 | identical |
| c_no6 | p1+p3+p5 | 146.4 | 846 | identical |
| c_no1 | p3+p5+p6 | 146.4 | 867 | identical |
| c_35 | p3+p5 | 144.9 | 781 | identical |
| c_35_clip, c_357_b | p3+p5+p7 | 143.4, 144.9 | 761, 769 | identical |
| c_357_pcore | same, `taskset -c 0-15` | 142.4 | 758 | identical |
| c_3579 | p3+p5+p7+p9 | 148.9 | 752 | identical |
| **c_358 ×3** | **p3+p5+p8** | **133.9, 133.4, 134.0** | 682, 679, 682 | identical |
| j4_35 | p3+p5, `--jobs 4 --memory-max 26G` | 154.2 | 1005 | - |
| j4_35_buf4 | same + `buffer=4` | 145.6 | 995 | - |
| j4_358_buf4 | p3+p5+p8, 4 jobs, `buffer=4` | 135.6 | 867 | - |

## Findings

- **p8 (dropshadow fast path) is the biggest win, -9 % alone**, and cuts 14 % of all CPU time. The edit's 36
  dropshadows sit on layers whose shape and position do not change for seconds, so most of each shadowed frame is
  the same as the previous one.
- **p3 -6 %, p5 -4 %**, and they add up with p8: p3+p5+p8 is -18 %.
- **p1 and p6 do not help**, alone or combined, and cost 10-25 % more CPU: they move work off the render thread,
  but the render thread was not waiting on that work (the ProRes conversion, decoding).
- **p7 helps alone (-3.5 %) but adds nothing on top of p3+p5**, and p8 supersedes it. **p9 is neutral to slightly
  worse** (qtcrop's extra alpha scan costs about what it saves).
- **`__GL_YIELD=USLEEP` changes nothing**: the time in `libnvidia-glcore` is driver work (uploads, copies), not
  spinning.
- **P-core pinning: -1.7 %**, about the noise; not worth it.
- **A 4th worker does not help**: VRAM peaks at 7.7 of 8 GB (about 1.65 GB per worker plus 1.2 GB for the desktop).
  Even with p8 and `buffer=4`, 4 workers (135.6 s) only match 3 (133.4 s), with 27 % more CPU.
- Every variant kept every frame bit-identical. p8 and p9 were also checked by their VERIFY modes in offline
  harnesses against the prefix's Qt (p8: 12 layouts × 24 frames; p9: 392 cases), and p9's VERIFY reported no
  mismatch on a real 240-frame render.

Where the slow stretch spends its time now (one worker, frames 4860-5459, `cycles:u`, 68 s): Qt's thread pool 52 %
(`convertARGBToRGBA64PM`, `destStore64RGBA8888`, `comp_func_SourceOver_rgb64`: the 64-bit compositing path for
RGBA8888, from the dropshadow edge rings, qtcrop and the first frame of each static layer); on the render thread
the NVIDIA driver (20 % of its samples) and memcpy (18 %); swscale and decoding.

## Recommendation and what was released

1. **p3, p5 and p8 are MLT's default behaviour since melty v0.1.3** (fork branch `perf/speed`; their flags are
   gone): -18 %, bit-identical. p8's exactness depends on Qt 6.10.3 internals: after any Qt bump, render once with
   `MLT_DROPSHADOW_FAST_VERIFY=1` and check the log for `dropshadow-fast verify: MISMATCH`.
2. **p1, p6, p7 and p9 are not in the release**: no gain. They stay, with their flags, on the fork's `develop`
   (which the env-var names in the tables above refer to).
3. **Keep `--jobs 3`.** VRAM, not CPU, caps the worker count.
4. **For 2x, pixels have to change** (§5 tolerances instead of bit-identity): draw the rounded-rect crop and the
   shadow on the GPU as a movit effect, so the Qt filters and their GPU → CPU → GPU round trips leave the chain.
   That is the next experiment worth doing; the remaining bit-exact options (reading back only the layer's box, a
   premultiplied path through Qt) look like a few percent each.

Not done: the full ccdv-f render and the 100 s window were not re-timed with the best setting.

# Rounded crop and shadow on the GPU (2026-12-22)

`movit.rounded_shadow` (MLT fork, branch `perf/gpu-layers`, `245acd2d`) replaces a `qtcrop` + `dropshadow` pair. The
crop is computed per pixel in the shader; the shadow is a small one-channel texture blurred on the CPU with the same
algorithm as Qt's (`expblur`) and uploaded only when the geometry changes. The layer stays in the movit chain: no
read-back, no Qt, no second upload. `validate/gpu-layers.py IN.mlt OUT.mlt` rewrites a project (36 pairs in ccdv-f).

Same 54 s window as above, `--jobs 3`. **pymlt-gpu is 0.7.0 here, itself faster than the 0.6.0 used above**, so the
baseline was measured again; don't compare with the tables above.

| | Wall s (two runs) | CPU s | Slow stretch, fps per worker | Peak VRAM |
|---|---:|---:|---:|---:|
| melty v0.1.3, original project | 119.2, 120.8 | 593, 592 | 6.1-6.4 | 6.9 GB (desktop included) |
| `movit.rounded_shadow` | **79.9, 80.3** | 497, 497 | 11.3-11.6 | 6.8-7.2 GB |

**1.50x on the window, 1.8x in the stretch made of these layers.**

Picture, against v0.1.3:

- Before the encoder (ffv1, 2 frames from each of the 18 scenes with these layers): Y 59.5-60.5 dB, U/V over 69 dB.
  Frames without these layers are bit-identical. The difference is the 8-bit RGBA round trip (with dither) that the Qt
  filters needed and the GPU path skips: rms 1.5 of 1023 in the layers, at most 5 away from the edges.
- Largest differences (up to 98 of 1023, about 190 pixels per frame) are the anti-aliased corner pixels. Qt blended
  them in gamma space, which left pixels darker than the shadow next to them; the GPU blends in linear light.
- Encoded files: average 79.6 dB, minimum 55.6 dB, so within §5.2 (75 / 50). Audio identical. **§5.1 (Y at least
  60 dB on every frame of a window) is not met**: 167 of 3240 frames are below, the lowest at 54.5 dB.
- Animated, percentage, off-screen and very small rectangles were compared with the Qt pair on synthetic projects.

Limits: the shadow is the rectangle's, not the layer's, so the layer must be opaque and fill the rectangle (true for
all 36 here); no `circle`, no coloured outside.

One worker alone now does 16 fps on the slow stretch and no Qt shows in its profile. What is left: decoding, the final
yuv444p10 -> yuv420p10 conversion in swscale (encoder thread, 24 % of E-core samples), memcpy and the driver.

pymlt-gpu 0.8.0 replaces the pairs itself while rendering (`pymlt_gpu/shadows.py`; it checks that the source is opaque and
fills the rectangle). The unmodified ccdv-f project gives the same frames as the converted one (hash `bfd5026ac0f2`).

Not done: a full ccdv-f render; 4 workers (3 already peak at about 7 of 8 GB).

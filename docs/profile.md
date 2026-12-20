# Profile of a melt render (2026-12-20)

What a pymlt-gpu render on melty spends its CPU on, and what to change next.

## Setup

- melty v0.1.1 (installed by pymlt-gpu 0.5.0), the ccdv-f 100 s window (frames 4260-10259, presenter and panel rows),
  `--jobs 3`: 11 pieces of 1080 frames, wall 396 s (video pass 392 s, 15.3 fps). Output checked as usual (verify OK).
- `perf record -e cycles:u --call-graph dwarf,8192 -F 49` around `pymlt-gpu render` (every melt worker, the audio
  pass and the FFmpeg steps), with `kernel.perf_event_paranoid=1` (call stacks need it; 2 refuses them). User space
  only; the kernel and the GPU itself are not in it. 90 376 samples, 776 MB of perf.data (not kept in git).
- FFmpeg's libraries are stripped, so time inside libavcodec/libswscale is attributed to the library, not the function.
  MLT, the MLT modules, movit and Qt have symbols.
- Scripts: a wrapper as `PYMLT_GPU_BIN` for `validate/render.sh`, then `perf script` and a small Python pass that
  attributes each sample to the innermost MLT service in its stack (static `get_image` functions told apart by address
  against `nm` of `libmltqt6.so`).

## Findings

**1. Each worker is bound by one CPU thread.** MLT renders a frame on one thread (the `QThread` that runs
`consumer_read_ahead_thread`). Those threads were on-CPU 82-97 % of their lifetime, in every piece. The whole render
averaged ~4.7 busy cores out of 32, and the GPU was far from saturated (`nvidia-smi dmon`: SM 41 % on average, never
above 90 %; NVENC 18 %), so the speed of that one thread sets the speed of a
worker. Anything taken off it speeds the render up almost one for one.

**2. Where the render thread's time goes** (45 575 samples, 50 % of all; the rest is decoders, the encoder feed,
Qt's thread pool and the audio pass):

| Share | What | Detail |
|---:|---|---|
| 29.5 % | movit `GlslManager::render_frame_ycbcr` | 18.5 % inside the NVIDIA GL driver on the CPU (`libnvidia-glcore`): most likely the read-back of the finished frame (the driver is stripped, so the exact call is not visible), 6.3 % in the module itself |
| 21.6 % | qt `dropshadow` (`draw_shadow` 15.3 % + its `get_image` 6.3 %) | the blur (`expblur`, 7.1 %), fills and copies; plus Qt's thread pool (below) |
| ~18.8 % | swscale | 11.7 % from avformat `convert_image` (decoded frame to the format the chain asks for) and 7.1 % more whose stack ends in stripped libswscale |
| 10.4 % | movit `render_frame_rgba` | 5.1 % in the GL driver (uploads/read-backs of the RGBA layers that Qt filters work on) |
| 7.9 % | movit `make_input_copy` | a plain `memcpy` of each input frame before upload |
| 4.3 % | avformat `producer_get_image` | `memcpy` |
| 3.4 % | qt `qtcrop` `get_image` | `qt_memfillXX` (clearing the frame outside the crop) |

**3. Qt's thread pool runs the dropshadow's drawing.** 19 % of all samples are Qt worker threads (`Thread (pooled)`)
painting with the 64-bit pipeline: `intermediate_adder_avx2`, `convertARGBToRGBA64PM`, `destStore64RGBA8888`,
`fetchTransformedBilinear...`, `blend_untransformed_generic_rgb64`. Of the same functions run on the render thread
itself, 97.5 % come from `draw_shadow` (through `QGraphicsDropShadowEffect` / `QGraphicsScene::render`). The
64-bit path is likely what Qt picks for a non-premultiplied `QImage::Format_RGBA8888` target (to be confirmed in the
source); ARGB32_Premultiplied would take the 8-bit AVX2 fast paths. The render thread waits for that pool, so it is on the critical path too.

**4. Small:** audio (rnnoise) 0.2 % of all samples at -O2; xmllint, ffmpeg steps and Python negligible.

## What to try next (each needs the window bit-identical or within §5, and a speed measurement)

1. **dropshadow (biggest, MLT qt module, our fork):** cache the shadow while the layer's image and the filter's
   parameters don't change (panels, rail and presenter frame are static for seconds at a time), and/or draw in
   `Format_ARGB32_Premultiplied` instead of RGBA8888 to leave Qt's 64-bit pipeline. Caching keeps the output
   bit-identical; the format change probably does not (8-bit vs 16-bit intermediates), so it needs §5 tolerances.
2. **Read-back of the final frame (MLT movit module):** read into a pixel-buffer object asynchronously and in the
   format the driver produces natively, so the CPU-side conversion in `libnvidia-glcore` and the stall leave the
   render thread (needs a look at which format `render_frame_ycbcr` asks for).
3. **swscale on the render thread:** find which conversions run (source pixel formats vs what movit wants) and drop
   or move the avoidable ones (e.g. let movit take the decoder's yuv420p10 directly); a non-stripped FFmpeg build
   (`--disable-stripping`) would show which swscale functions.
4. **`make_input_copy`:** upload from the producer's buffer instead of copying it first.
5. Build FFmpeg with `--disable-stripping` in melty, so the next profile names functions inside FFmpeg.

## What was done (2026-12-20, MLT `perf/shadow-cache` `55901d3f`)

All checked on the 100 s window with `--jobs 3` against the v0.1.1 render: 6000/6000 decoded frames identical,
audio md5 identical.

| Change | Result |
|---|---|
| **dropshadow shadow cache** (`3a5f1240`): `QGraphicsDropShadowEffect` + `QPixmapDropShadowFilter::draw` inlined as `CachedDropShadowEffect`; the colourised blur depends only on the layer's alpha and the parameters, so the last one is kept per filter and reused while both are equal (`MLT_DROPSHADOW_NO_CACHE=1` turns it off) | **kept**: window 396 → 348 s under perf, 350 s without (v0.1.1: 396 s profiled, ~400-408 s unprofiled), bit-identical. Dropshadow on the render thread 21.6 % → ~12 %; `expblur` is gone from the profile |
| avformat: copy the planes (`av_image_copy`) when the decoded frame already has the requested pixel format, matrix and range, instead of a libswscale context (`MLT_AVFORMAT_SWS_COPY=1` restores it) | **kept**, small: 162.0/158.9 s vs 163.4/162.4 s on 3240 frames (alternating runs, ~1.5 %, at the noise level), bit-identical |
| movit: frame read-back, RGBA read-back and input copy split over MLT's slice threads | **reverted**: 170.0/170.5 s vs 157.4/162.0 s single-threaded. Three melt workers already share the memory bandwidth, and waking slice threads costs more than it saves |
| FFmpeg `--disable-stripping` (melty `CMakeLists.txt`) | **kept**: perf now names FFmpeg functions (libavcodec 20 MB, libswscale 2.6 MB unstripped, no DWARF) |

Not done, and why:

- **Asynchronous read-back of the final frame (movit).** The 20 % in `libnvidia-glcore` under `render_frame_ycbcr` is
  mostly `render_to_fbo` (texture uploads of the inputs and the wait for the GPU), and the rest is the de-interleave
  loop, already SSE-vectorised and bound by memory bandwidth. Overlapping it needs MLT to render frame N+1 while
  frame N is read back, a change to the consumer's frame flow, not to this function.
- **swscale for the ProRes 4444 layers** (yuva444p12 → rgba, `yuv2rgba32_full_1_c`, plain C) and the 10/12-bit
  horizontal input stages. Splitting it into row bands is not bit-identical (the full-chroma RGB writer uses error
  diffusion dither across rows), and FFmpeg's own `threads` only apply to `sws_scale_frame`, a different code path.
  A change here needs §5 tolerances, not bit-identity.
- **Premultiplied drawing in dropshadow** (to leave Qt's 64-bit `blend_untransformed_generic_rgb64` path, still
  ~14 % of all CPU in Qt's thread pool): changes the output rounding; same §5 caveat.

New profile (final build, 80 655 samples): the render thread's biggest items are now movit `render_frame_ycbcr`
33 %, avformat `convert_image` 12.6 % (swscale `yuv2rgba32_full_1_c` 5.8 %), movit `render_frame_rgba` 11.6 %,
`make_input_copy` 9.4 % and dropshadow ~12 % in all.

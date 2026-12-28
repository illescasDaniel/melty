# Validation (phase 3)

Against `docs/proposal.md` §5. Scripts: `validate/render.sh` (pymlt-gpu render under the GPU lock, refuses while
waymux records), `validate/compare.sh` (metadata, framemd5, per-frame PSNR, audio md5, loudness), `validate/reds.sh`
(10-bit mean Cb/Cr). `compare.sh` exits 1 on any difference, `reds.sh` on FAIL. Renders in `$WORK/melty-val/<name>/`.

pymlt-gpu: branch `perf/parallel-gpu` with the prefix option (`4d1b474`), venv `gpu-perf/venv` (editable install of
the clone). Reference runtime: the Shotcut 26.11.15 AppImage + the patched Qt overlay (`gpu-perf/overlay610`), as in
the 48 min run. Both with auto jobs (3 workers), `--memory-max 20G`, `--decoder-threads 2`.

## Build 1: the AppImage's versions (melty `9b256f3`, FFmpeg n9.0.2-57-gd838f9f9ae)

### Smoke: frames 4860-4979 (camera row + start of a presenter row), 2026-12-20

- 120/120 decoded frames bit-identical to the AppImage + overlay render; `audio.wav` decoded md5 identical.
- The final Opus differs (expected, D5): the prefix muxes with its own FFmpeg 9.0 + libopus 1.6.1 (no DNN), the
  AppImage route with the system FFmpeg 9.1 + system libopus 1.6.1. Loudness -14.0 LUFS, peak -1.1 dBFS in both.

### §5.1 The 100 s window: frames 4260-10259, 2026-12-20

| | AppImage + overlay | melty prefix |
|---|---|---|
| Frames | 6000 | 6000 |
| Video pass | 393 s (15.3 fps), 3 workers, slice peak 13.5 GB | 393 s (15.3 fps), 3 workers, slice peak 14.3 GB |
| Wall | 395.6 s | 395.3 s |

- **Video: 6000 of 6000 decoded frames bit-identical** (framemd5), so PSNR is infinite on every frame (threshold:
  >= 60 dB Y). Same FFmpeg/NVENC headers and same pieces, so even the NVENC restarts at piece starts match.
- **`audio.wav`: bit-identical** (decoded md5 `58dd35bb...`). rnnoise built with Shotcut's flags (-O0 + x86 RTCD,
  `docs/build.md`) gives the same samples.
- Stream metadata identical: av1 yuv420p10le tv bt2020nc/bt2020/arib-std-b67 60/1; opus 48 kHz stereo, 5001
  packets. Final Opus differs as above; both -14.0 LUFS, true peak -1.1 dBFS.
- `verify` OK on both.

### §5.2 The full ccdv-f render vs v2


Full render, 2026-12-20: `validate/render.sh full-prefix out/prefix` (whole project, auto jobs = 3 workers), then
`validate/compare.sh v2 out.mp4` and `validate/reds.sh v2 out.mp4 120`.

| Criterion (§5.2/5.3) | Result | |
|---|---|---|
| 53917 frames, 60/1 | 53917, 60/1 | PASS |
| av1 yuv420p10le tv bt2020nc/bt2020/arib-std-b67, `colr` box | identical to v2; `verify` OK (checks the `colr` box) | PASS |
| Opus 48 kHz stereo, 44932 packets | 48 kHz stereo, 44932 packets | PASS |
| Video PSNR avg >= 75 dB, every frame >= 50 dB | avg 82.38 dB, min 53.79 dB (frame 28893); Y min 52.45 dB | PASS |
| Loudness -14.0 LUFS ±0.1, true peak -0.5 ±0.1 | -14.0 LUFS, -0.5 dBFS (v2: the same) | PASS |
| 10-bit reds: mean Cb/Cr within ±2 of v2 | 450 sampled frames (every 120th): max diff 0.045 / 0.040; 15 reddest: 0.016 | PASS |
| `0.mlt_image_format=yuv420p10` in the consumer args | unchanged (`render.py` `video_args`) | PASS |
| Speed vs 48 min (2882 s), > 10 % slower needs a cause | **2929 s (48.8 min), +1.6 %**; video pass 2900 s vs 2853 s | PASS |

- 28811 decoded frames (53.4 %) are bit-identical to v2, first difference at frame 1800 (the first piece boundary).
  These are exactly the numbers the AppImage branch run (`gpu-perf/full/v3-fast.mp4`, now deleted) gave against
  v2 (REPORT.md: 28811, first difference 1800, avg 82.4, min 53.8), and the 100 s window was bit-identical to the
  AppImage, so the prefix almost certainly reproduces v3-fast exactly; v2 differs from both by NVENC piece restarts.
- The decoded final audio differs from v2 (v2: system FFmpeg 9.1 + system libopus 1.6.1 with DNN code; melty: its
  own FFmpeg 9.0 + libopus 1.6.1 without), as expected from D5; packets, loudness and peak match. The PCM before
  encoding (`audio.wav`) was bit-identical to the AppImage's on the window.
- Slice peak 20.0 GB (at the `--memory-max 20G` cap) against 19.0 GB in the 48 min run: worth watching, since the
  4-worker run showed reclaim under the cap slows the render.
- Build-1 prefix kept as `$WORK/melty-val/prefix-b1`.

## Build 2: FFmpeg master `39c3d594c4` (2026-12-14), melty `5c11409`

The first upgrade: only the FFmpeg pin moves (9.1.git, libavcodec 63.31.100), the commit of
a local FFmpeg master build. Clean container build (`./build.sh --clean`), check OK. The runs below use the **dist
tarball**, unpacked with `pymlt-gpu setup --prefix-tarball` into `melty-val/dist-b2/`, so they also test that the
prefix is relocatable.

- **100 s window** (4260-10259): 6000/6000 decoded frames bit-identical to the AppImage + overlay; `audio.wav`
  bit-identical; 393 s video pass (15.3 fps), wall 394.1 s. The final Opus differs from build 1's (the newer FFmpeg
  muxes it); -14.0 LUFS, -1.1 dBFS.
- **Full render**: wall **2917 s (48.6 min, +1.2 % vs 2882 s)**, video pass 2884 s, slice peak 18.3 GB, `verify` OK,
  -14.0 LUFS / -0.5 dBFS, 53917 video and 44932 Opus packets.
  - **The AV1 bitstream is identical to build 1's** (md5 of the stream-copied video `9d783575...` in both), and
    `audio.wav` is identical too (`e7c36231...`). So every video number against v2 is build 1's: avg 82.38 dB, min
    53.79 dB, 28811 identical frames, reds within 0.045. All of §5 passes.

## Build 3: + zimg release-3.0.6 (FFmpeg `--enable-libzimg`), melty `1cf4ded`

Clean container build, check OK; tested from the dist tarball (`melty-val/dist-b3/`).

- `zscale` and `tonemap` are present. `pymlt-gpu to709` works with the prefix's ffmpeg (1 s ProRes 4444 sample ->
  prores yuva444p12le, bt709 primaries, arib-std-b67). `pymlt-gpu compare` still fails: it labels each tile with
  `drawtext`, which needs freetype + fontconfig in FFmpeg.
- **100 s window, auto jobs:** the desktop held more VRAM this time (rustdesk, a browser), so auto mode picked **2
  workers** (8 pieces of 1560 frames instead of 11 of 1080). The NVENC restarts then fall on other frames: 2180/6000
  decoded frames identical to the AppImage reference (up to its first piece boundary at 1080), PSNR avg 76.3 dB, min
  55.0 dB, at piece starts. That is the encoder, not the build.
- **100 s window, `--jobs 3`** (same pieces as the reference): **6000/6000 decoded frames bit-identical**, `audio.wav`
  identical, 417 s video pass (14.4 fps, against 15.3 earlier; the GPU was shared with those desktop apps).
- No full render: nothing on the render path changed (MLT doesn't use zscale), and the window matches bit for bit.
- Lesson: to compare renders bit for bit, pin `--jobs` (`validate/render.sh NAME RUNTIME FIRST:LAST --jobs 3`).

## Build 4: + freetype VER-2-15-0, harfbuzz 15.2.0, fontconfig 2.18.4 (FFmpeg `drawtext`), melty `bc6b2e0`

Clean container build, check OK; dist tarball 34 MB; tested from it (`melty-val/dist-b4/`).

- `drawtext` is present. `pymlt-gpu compare 30 cmp.png <appimage window> <build-3 window>` works with the prefix's
  ffmpeg: side-by-side PNG with readable labels, fonts found through the host's `/etc/fonts`.
- **100 s window, `--jobs 3`:** 6000/6000 decoded frames bit-identical to the AppImage reference, `audio.wav`
  identical, 412 s video pass (14.6 fps). No full render: the render path doesn't use the new libraries.

## Build 5 (v0.1.1): rnnoise and movit at -O2 (rnnoise with `-ffp-contract=off`)

Clean container build, check OK.

- **Audio pass alone** (the 100 s window's `render.mlt`, `video_off=1`, pcm_s24le), two runs each: v0.1.0 36.2 / 36.0 s,
  -O2 15.5 / 15.5 s (2.3x). `audio.wav` md5 `58dd35bb…` in all four, the same as the AppImage's.
- **100 s window, `--jobs 3`:** 6000/6000 decoded frames bit-identical to the AppImage reference, `audio.wav`
  identical, video pass 405 s (14.8 fps), wall 407.6 s (build 4: 414.4 s; within run-to-run noise, since the audio
  pass overlaps the GPU video pass).

## HDR10 build: SVT-AV1 v4.3.0, NVENC headers 13.0.19.2 (2026-12-22, driver 620.85.02)

- Container build and `scripts/check-prefix.sh` (container and host): OK. The prefix grows 158 -> 165 MB.
- `validate/hdr10.sh out/prefix`: `libsvtav1` and `hevc_nvenc` both OK (values read back from the raw streams).
  pymlt-gpu's own check (`hdr10._metadata_problem`, branch `feat/hdr10-pq`) returns None for both; on the previous build it
  reports no `libsvtav1` and a `hevc_nvenc` without metadata.
- pymlt-gpu `tests/test_hdr10_render.py` (`PYMLT_GPU_RENDER=1`, this prefix): 6 passed; `find_ffmpeg` picks the prefix's ffmpeg
  for both encoders, not the one on `PATH`.
- Regression, ccdv-f frames 4860-5459, `--jobs 2`, against the previous build (same MLT `245acd2d`, headers 12.0): 600 of
  600 decoded AV1 frames bit-identical, `audio.wav` and final audio identical, 58 s vs 60 s. The headers don't change
  the `av1_nvenc` output. The 100 s window and the full project were not rendered again.

## Sanitizers: MLT with ASan and UBSan (2026-12-22, MLT `245acd2d`)

`./build.sh --sanitize` (`docs/build.md`), one worker. No ASan error in any run, and nothing from UBSan in our patches
with real values.

| Run | Covers | Result |
|---|---|---|
| ccdv-f 4860-4919 | qtcrop + dropshadow, input buffers handed to movit, deferred 420 | clean; decoded frames identical to v0.2.0's |
| same, `gpu-layers.py` project | `movit.rounded_shadow` | clean |
| 5400-5639, same project | longer window | clean |
| CPU only: static, moving, tiny, negative blur | qtcrop + dropshadow | clean; `MLT_DROPSHADOW_FAST_VERIFY=1` matched on the one frame it compared |
| CPU only: shadow offset 1e10 px | absurd values | signed overflow, `filter_dropshadow.cpp:629` (the margin); `movit.rounded_shadow` computes it the same way. Not fixed |

UBSan also reports three `member access within null pointer` in upstream code (`mlt_playlist.c:481`,
`producer_xml.c:2236`, `filter_avcolour_space.c:164`): MLT's cast macros (`&(p)->parent`, offset 0) on a NULL. Harmless.

Not covered: data races (needs a ThreadSanitizer build), several workers, a full render.

### ThreadSanitizer (2026-12-22, same MLT)

Three windows with a CPU encoder (ffv1): 4860-4879 and 5400-5439 of the `gpu-layers.py` project, 4860-4879 of the original.
**No race with an access in MLT or our patches**, the deferred 420 conversion and the buffers handed to movit included. What
it reports is inside Qt's thread pool, FFmpeg (buffer reference counts, the ffv1 encoder) and the NVIDIA driver, none of
them instrumented; and two threads melt does not join before it exits.

## Held-frame fix: a render piece that starts after a clip's last frame (2026-12-23, MLT `05436622`)

A producer longer than its file holds the last frame. Up to v0.2.0 that failed in three ways, all fixed in the MLT fork,
branch `fix/held-frame` (the code is upstream's):

- **White frames**, exit code 0, when the first frame melt asks for is past the end (a pymlt-gpu piece, a still): the
  avformat producer had decoded nothing, so MLT showed its test image. After a jump it held an older frame instead. The
  producer now holds the last picture before the end of the file; for MPEG-TS/PS, where a seek past the end can land after
  the last key frame, it seeks back until it finds one.
- **A crash** on top of that with ProRes 4444 (SIGSEGV in `make_input_copy`; three core dumps from meltor):
  `deinterlace_yadif` let the next frame's format overwrite the current image's, so movit read a yuv422 image as rgba.
- **A colour shift in the hold**, also in renders that start before the end: held images kept the source's colorspace and
  range labels after they had been converted (SD/601 or full-range clips in a 709 project; 709 clips are not affected).

Checks:

| check | v0.2.0 | fixed |
|---|---|---|
| 12 clips (H.264 mp4/ts, HEVC, AV1, VP9, MPEG-2 ps, ProRes 4444, MJPEG, FFV1, longer audio, 25 fps, one frame), CPU path, first frame 1, 100 and 3000 past the end | white or an older frame; ProRes 4444 can crash | the true last frame in 11, bit for bit; the interlaced MPEG-2 one also goes through the deinterlacer, and its hold equals that of a render that starts before the end |
| meltor's ProRes 4444 clip and an HEVC clip on the GPU path, from frame 90 | crash; white | the held frame; ASan clean |
| MLT's `test_mod_avformat`, with a new `HoldStartsPastLastFrame` | not run | 17 passed, 1 skipped (no `blipflash`) |
| ccdv-f 4800-5099, and 4000-5499 of the `gpu-layers.py` project, `--jobs 3` | reference | decoded frames identical, same speed |

No full ccdv-f render. `test_mod_avformat` was built against the system's Qt and FFmpeg, not the prefix.

## Closed chains: no crash with short clips and `autoclose` (2026-12-23, MLT `1b9446c4`)

v0.2.1 segfaults when a playlist with `autoclose` closes a clip whose frames still wait for the encoder: the clip's movit
chain was deleted on the consumer's thread, which has no OpenGL context. Full container build `v0.2.1-3-ge06c4cb`:

- `validate/autoclose.sh`: 5 of 5 renders, v0.2.1 0 of 5. `check-prefix.sh` and `hdr10.sh` pass.
- Lossless (ffv1) 4K60 renders of 9 short timelines, HLG and SDR, against v0.2.1 without `autoclose`: identical frames.
- 200 clips, 3600 frames of 4K60 HLG, one melt with `av1_nvenc`: 167 s, 3.2-3.3 GB of RAM and 1386 MiB of graphics memory
  from start to end, as with v0.2.1; identical decoded frames.
- Not tested: a real project in full, the sanitizer builds, other graphics cards.

## v0.3.0: frames stay on the graphics card, and a failed render ends (2026-12-24, MLT `d76fc385`)

Speed: `docs/perf-review.md`, results at its end. The changes and what was found while testing them:

- **On by default**: finished frames go from OpenGL over CUDA to NVENC (`av1_nvenc` and `hevc_nvenc`, `p010le`, under
  `qglsl`); a still or held picture is uploaded once; clips with an expensive conversion (ProRes 4444) are decoded one frame ahead.
- **Crash when NVENC can't start** (graphics memory full, wrong `gpu`): `open_video()` took a failure for a success. Now
  melt ends with exit code 1.
- **melt went on after a fatal error**, without output, and could end with exit code 0: after an error while writing (a full
  disk) v0.2.2 leaves a broken file and says 0. Now 1, also for an error in the last write.
- **Use after free** when a playlist with `autoclose` closes a clip whose frames wait for the encoder: the clip's decoder
  state wasn't told that its producer was gone. Found by ASan with `validate/autoclose.sh`; older than this version.
- **Data race** on the flag of movit's texture pool, from upstream. Found by TSan.

| check | result |
|---|---|
| Meltor renders against v0.2.2: demo (HLG), website film (SDR), 30 s of HDR10, a Short (HLG), each with sound | decoded frames and sound identical |
| three windows of 600 frames, 4K60 HLG, three melts at once | decoded frames identical |
| every frame, or two of three, forced back over RAM (gdb) | decoded frames identical |
| ASan + UBSan: window, demo, short clips, failing encoder, full disk | clean, but for the two known upstream casts of NULL |
| TSan (ffv1, so without the way to NVENC), two windows | only the texture flag, fixed since |
| `validate/autoclose.sh` | 5 of 5 |
| the whole 15-minute edit as HDR10 with Meltor 0.2.3, 55,420 frames, three melts, 12 GB cap | 759 s, 73.0 fps; no errors, every check of the file passes |

**When other programs fill the graphics memory**, the driver moves textures of melt into RAM (`RssShmem`). With three melts
and 2 GB taken by something else for a minute, one melt goes from 1.7 to 4.3 GB, stays there, and renders the same frames.
v0.2.2 goes to 6.6 GB, and the 20 GB cap of the test killed one of three. Without such pressure one melt needs up to 2.7 GB.

Not tested: other graphics cards and drivers, two graphics cards, `h264_nvenc` beyond a short render (it goes over RAM, as before).

## Qt with fontconfig: text in SVG files (2026-12-25, released in v0.3.1)

Before, Qt found no fonts and drew a box for each letter. "Old" is v0.3.0, "Meltor" a version that chooses the fonts itself
(`QT_QPA_FONTDIR` and a copy of the SVG file).

| check | result |
|---|---|
| libraries needed from the host (`scripts/check-prefix.sh`, container and host) | the same list; libfontconfig and libfreetype were in the prefix already |
| size | libQt6Gui 12.80 → 12.06 MB (without its own freetype), libfreetype 1.00 → 1.21 MB (with libpng) |
| text with this build alone | readable: Latin, Arabic, Hindi, Chinese, Japanese, symbols between them, emoji in colour |
| text with Meltor, old against new: four files with all of these scripts, sizes 40 to 150 | 0 pixels differ |
| an SVG file without text, old against new | the same bytes |
| Meltor renders without text (clips, images, SVG shapes, fades, corners, shadows): SDR and HLG, 120 frames each | decoded frames identical |
| start without text | about 65 ms, both |
| start with text | 96 ms; 402 ms the first time in a new home, which writes 2.4 MB to `~/.cache/fontconfig` |
| fontconfig's configuration missing or broken, or its cache not writable | exit code 0 and right text; 2.2 s when the file is missing |
| no fonts at all | exit code 0, boxes as before |

Emoji in rotated text are left out, in both. Bold of a font without one is drawn only below 64 pixels, unless
`QT_NO_SYNTHESIZED_BOLD_LIMIT` is set, as Meltor does. Qt alone still knows no list in `font-family` and no `font:` shorthand in SVG files: only Meltor handles these.

## v0.3.1: the sound of cut sources is exact (2026-12-26, MLT `53662c5c`)

A source that melt reads itself and that is cut anywhere but at its first frame had its sound in the wrong place. Two causes, both older
than melty: FFmpeg drops the pre-skip of Opus again after a seek, and MLT didn't see it; and in a file without a picture, positions
counted from the first packet, which begins with samples that the decoder drops.

`validate/sound-cuts.sh` cuts noise at eight places and finds each cut in the original. The largest error:

| source | v0.3.0 | v0.3.1 |
|---|---|---|
| Opus with a picture (.mkv, .mp4) | 6.5 ms early | exact ¹ |
| .mp3 | 23 ms late | exact |
| .m4a (AAC) | 21 ms late | exact |
| .opus, .webm, .mka | 7 to 8 ms late, not at every cut | exact ¹ |
| .ogg (Vorbis) | 2.7 ms late | exact |
| .wav, .flac, .mov with PCM, .mp4 with AAC or MP3 | exact | exact |

¹ within 1 ms in .mkv, .mka and .webm, whose times are in whole milliseconds; the same for every codec, before and after.

Also: no more warning "Failed to open file (null)" in every render with movit.

| check | result |
|---|---|
| Meltor renders against v0.3.0: website film (SDR, 3000 frames), demo (HLG, 1440 frames), with sound | decoded frames and sound identical |
| six cuts with ASan and UBSan | clean, but for an older overflow in the numbers of a debug message (`find_first_pts`) |

Not fixed: a raw `.aac` file can't be searched, so a cut of it plays from its start, as before.

## Colour tables on the GPU and Rubber Band (2026-12-28, not released)

Tested in the container without an NVIDIA card: movit on Mesa's software renderer, ffv1 instead of NVENC. A run on a real card
is still to do.

`validate/lut3d.py PREFIX` renders test pictures with `movit.lut3d` and compares them with FFmpeg's `lut3d` (10 bits, so of 1023):

| | mean difference | largest |
|---|---|---|
| SDR, tables with 17, 33 and 65 points, and with a `DOMAIN` | 0.19 | 3 |
| HLG, the same tables (0.26 and 7 before the HLG curve below) | 0.19 | 3 |
| no table, SDR and HLG (movit's own rounding) | 0.03, 0.00 | 3 |
| the table on the whole video instead of its clip, SDR and HLG | 0.06 | 1 |
| clips that don't match the video: HLG in SDR, SDR in HLG, SD in HD | 0.29 | 3 |
| black, and a strength of 0 | 0 | 0 |

13 broken files (empty, cut off, a 1D table, a huge size, NaN, binary) each give an error in the log and leave the picture as it
is. A transparent layer with a table that changes nothing is identical to one without it.

| check | result |
|---|---|
| renders without a table (plain, fade, saturation; SDR, and HLG before the change below) against v0.3.1 | decoded frames identical |
| `validate/sound-cuts.sh` | the same as v0.3.1 |
| `validate/rbpitch.sh`: 1 to 16 channels at half and twice the speed | no crash; the pitch stays with up to 10 channels, and isn't corrected with more |
| Meltor's tests with this prefix | pass |
| libraries needed from the host (`scripts/check-prefix.sh`) | the same list |

**`rbpitch` isn't in time**: in a clip at half, 1.5 or 2 times the speed, the sound comes 126 to 143 ms late, and the first samples
are repeated. MLT doesn't take off the delay of Rubber Band. With the older engine it was 30 to 83 ms; the finer one is slower to start,
but it is the better one and the one MLT means to use (fork commit 723c58f2). Shotcut projects play with the right pitch now, but not
exactly in time. Meltor writes that sound with FFmpeg before the mix, so it isn't affected.

## HLG in linear light, and the colours of BT.2020 (2026-12-28, not released)

`validate/hlg.py PREFIX` renders HLG projects and compares them with the formulas of BT.2100 and BT.2020. Largest difference, in
steps of 10 bits (movit on Mesa's software renderer, ffv1):

| | v0.3.1 | now |
|---|---|---|
| a clip alone | 3 | 1 |
| a dark clip (0 to 8 % of the signal) | | 1 |
| a filter on the whole video, or on a project that is a clip | 270 ¹ | 1 |
| a clip over another one, half and 20 % transparent | 146, 228 | 1 |
| half faded to black | 146 | 1 |
| a clip over a plain colour or an SDR clip | 217 | 1 |
| a clip with a processor filter (8-bit RGBA: rounded corners, crop) | 51 | 4 |
| an SDR clip, an SDR image in an HLG video | 89, 29 | 1, 2 |
| SDR video: a clip | 1 | 1 |
| SDR video: an HLG clip, alone, over an SDR clip or a plain colour, or under an SDR clip | up to 240 ¹ | 3 |

¹ with other test pictures, by the review of the fork's PR

SDR renders (plain, fade, saturation, corners; Rec.709 and SD videos) are identical to v0.3.1, but for a filter on the whole video
over an SD clip: its primaries were lost there. Six things were wrong, all older than melty:

- movit's gamma effects registered the coefficients of the lower part of the HLG curve for the upper one too, and those were a fit of
  Rec.709. The unused ones for the upper part are 240 steps off, so they could not just be registered. `patches/movit/0002` has the
  exact formulas.
- `movit.convert` read and wrote BT.2020 with the matrix of Rec.709 (a missing `break`).
- `movit.convert` wrote the primaries of the lowest layer, not those of the video.
- `movit.convert` took every RGB picture as Rec.709.
- `avformat` said that a file that is RGB itself (`gbrp`) and has BT.2020 primaries has those of Rec.709.
- A frame that takes its picture from another one (a track, the whole video, a project as a clip) lost its primaries, so a filter there
  converted the colours twice.

Greys of an SDR picture keep their values in an HLG video, as before, so its white is the peak of HLG; colours are converted from
Rec.709 to BT.2020 primaries. The same the other way round, for an HLG clip in an SDR video, wherever it lies: before, that depended on
the layers below. Real conversion (tone mapping) is up to the program that writes the project.

The darkest steps of HLG are as small as the smallest half-float numbers of a graphics card. Mesa has them; so run `validate/hlg.py` on the
RTX 4070 before a release and look at "a dark clip" and the greys.

A file that is RGB itself (`gbrp`, QuickTime Animation, RGB H.264) became 8-bit Y'CbCr with the matrix of Rec.601 in `avformat`, which was
then read as Rec.709 (up to 84 steps off). It stays RGB now (next section but one).

**What Meltor has to change when it pins this**, measured with this prefix:

- Transparent clips in HLG videos: Meltor writes them through the inverse of the wrong curve (`MOVIT_ALPHA` in `media.ts`). Greys
  get better by themselves (18 to 4 steps), but the most saturated colours are up to 48 off. Without `MOVIT_ALPHA` and with
  `-color_primaries bt2020` they are right (4). `RECIPE` has to go up.
- `graphicsWhite()`: the gain for 75 % HLG is 0.265 now, not 0.587 (that gives 90 %).
- Other gains, lift and saturation in HLG projects look different, because they work on real light now.

The same is true for Shotcut projects: Shotcut itself still shows the old blends.

## Layers: strength, place and colours (2026-12-28, not released)

`validate/layers.py PREFIX` renders plain colours and small clips with movit's filters and compares them with the formulas, in steps
of 8 bits. It needs an X server (`xvfb-run -a` does), no graphics card. 28 of its 34 checks were wrong with the pinned MLT, all
with bugs older than melty. Now none is more than 2 steps off, or 4 where clips have other matrices:

- `movit.rect` ignored the opacity in the rectangle, took percentages as pixels, and showed the whole picture where the rectangle
  had size 0, so a layer that grows from nothing began with a flash.
- Clips of BT.601 and Rec. 709 after each other, with a filter on the track, all got the colours of the first one: movit's chain was
  used again, because its fingerprint had only the size and the format of its input.
- The colour of `movit.rounded_shadow` was read with the curve of SDR in HLG videos.
- movit filters crashed without OpenGL, also with `real_time` above 1 or below -1, whose threads have none. The picture
  was white afterwards, with exit code 0. Now `melt` stops with an error and exit code 1.
- The `avformat` consumer crashed when `real_time` above 0 left out the first frame of a video without sound, and an unknown
  `f`, `acodec` or `vcodec` gave another format or a file without that stream. The first shows the last picture again, the others are errors.

Projects of Shotcut that have an opacity in `movit.rect` look different, because it does something now. 62 projects without these
cases are bit-identical (Mesa's software renderer).

## Sound that starts late, picture times, RGB and names (2026-12-28, not released)

`validate/sound-start.py PREFIX` and `validate/pictures.py PREFIX` make their own media and need no graphics card. With the pinned MLT
about 70 and 93 of their lines are wrong, now none. What was wrong, all older than melty:

- Sound that starts after the picture (as in many MP4 and MKV files) began at once if the offset was small, and played too early to
  the end of the clip. Now it is silent until its time, to the sample where the timestamps are exact.
- Sound with another sample rate repeated a few samples at its start and after each cut.
- Files with a variable or a low frame rate (screen recordings, phones, GIF) showed the nearest picture of a constant rate, so
  pictures came up to a whole one early or late. Now it is the last one that has begun. Files that change their rate but declare
  a constant one (some Matroska files) are not recognised.
- Opaque RGB video was converted with the wrong matrix.
- Rotated clips with pixels that are not square had the wrong shape.
- Names with `%`, `?` or `=` were taken for patterns or parameters, even if a file had that very name. Some crashed melt.
- melt exited with 0 after it could not load a filter, a consumer or a profile, open an encoder or start.

**Constant frame rates above 23 fps still show the nearest picture**, up to half a source frame early, because a test of MLT itself wants
that for 24 fps in 30. Only exact ties changed: they go to the picture that has begun. So 1/6 of the frames differ for 25 in 30
fps and for 50 in 60, 1/12 for 25 in 60, and 1/2 for 30 in 60; other conversions give the same frames as before.

Everything else is identical, sound and picture: 468 ordinary cuts of MP4, MOV and MKV files with AAC, Opus, MP3 and PCM at 24 to 60 fps.
Not tried: decoding on a graphics card, and MLT's own tests, which need Qt's test module.

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# hdr10.sh PREFIX: can PREFIX's ffmpeg put HDR10 metadata in the video stream itself? Needs only the GPU, no project.
# libsvtav1 encodes a few PQ frames with mastering-display and MaxCLL/MaxFALL values; hevc_nvenc then re-encodes that
# file. Each result is read back as a raw stream (no container that could carry the values instead).
# av1_nvenc isn't tested: its stream gets no metadata, whatever the FFmpeg build (docs/build.md, HDR10).
# Exits 1 if an encoder is missing, fails or loses a value. Runs under the shared GPU lock if MELTY_WORK is set.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi
P=$(cd "${1:?usage: hdr10.sh PREFIX}" && pwd)
FF=$P/bin/ffmpeg FP=$P/bin/ffprobe
if [ -n "${MELTY_WORK:-}" ]; then exec 9> "$MELTY_WORK/.gpu.lock"; flock 9; fi
t=$(mktemp -d)
trap 'trash "$t"' EXIT
export SVT_LOG=1  # errors only
pq=(-color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc -color_range tv)
md='mastering-display=G(0.265,0.690)B(0.150,0.060)R(0.680,0.320)WP(0.3127,0.3290)L(1000,0.005):content-light=400,100'
bad=0

check() { # name raw-file
  local got
  got=$("$FP" -v error -read_intervals '%+#1' -show_frames -of default=nw=1 "$2" 2>&1 |
    awk -F= '/^(max|min)_luminance=/ {split($2, a, "/"); printf "%s=%g ", $1, a[1] / a[2]}
      /^red_x=/ {split($2, a, "/"); printf "red_x=%.3f ", a[1] / a[2]}
      /^max_(content|average)=/ {printf "%s=%s ", $1, $2}')
  case $got in
    *red_x=0.680*min_luminance=0.00*max_luminance=1000*max_content=400*max_average=100*) echo "OK    $1: $got" ;;
    *) echo "FAIL  $1: ${got:-no HDR metadata in the stream}"; bad=1 ;;
  esac
}

"$FF" -v error -f lavfi -i 'testsrc2=s=640x360:r=30,format=yuv420p10le' -frames:v 5 -c:v libsvtav1 -preset 10 \
  -svtav1-params "$md" "${pq[@]}" "$t/src.mp4" || { echo "FAIL  libsvtav1: no encode"; exit 1; }
"$FF" -v error -i "$t/src.mp4" -c copy "$t/libsvtav1.obu"
check libsvtav1 "$t/libsvtav1.obu"
if "$FF" -v error -i "$t/src.mp4" -vf format=p010le -c:v hevc_nvenc "${pq[@]}" "$t/out.hevc"; then
  check hevc_nvenc "$t/out.hevc"
else echo "FAIL  hevc_nvenc: no encode"; bad=1; fi
exit $bad

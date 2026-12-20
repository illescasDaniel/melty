#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Render the ccdv-f project (or a window of it) with pymlt-gpu, for docs/proposal.md §5.
#   validate/render.sh NAME appimage [FIRST:LAST]     the Shotcut AppImage + the patched Qt overlay (reference)
#   validate/render.sh NAME PREFIX   [FIRST:LAST]     a melty prefix (its melt, and its ffmpeg/ffprobe)
#   more arguments after FIRST:LAST (use "" for the whole project) go to `pymlt-gpu render`, e.g. --jobs 3: auto jobs
#   depends on free VRAM, and a different worker count moves the NVENC restarts, so renders compared bit for bit
#   need the same --jobs.
# Output in $MELTY_VAL/NAME (default $WORK/melty-val): out.mp4, work/ (audio.wav, pieces),
# render.log (with wall time), gpu.dmon. Runs under the shared GPU lock; refuses while a waymux session records.
set -euo pipefail
# Local paths (git-ignored validate/local.env): MELTY_WORK, the scratch folder with gpu-perf/ (pymlt-gpu venv),
# melty-val/ and .gpu.lock; MELTY_VAL_PROJECT, the .mlt project to render.
here=$(cd "$(dirname "$0")" && pwd)
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi
Y=${MELTY_WORK:?set MELTY_WORK (validate/local.env)}
V=${MELTY_VAL:-$Y/melty-val}
PROJ=${MELTY_VAL_PROJECT:?set MELTY_VAL_PROJECT (validate/local.env)}
PYMLT=${PYMLT_GPU_BIN:-$Y/gpu-perf/venv/bin/pymlt-gpu}
name=$1 rt=$2 frames=${3:-}; shift 2; [ $# -gt 0 ] && shift; extra=("$@")
out=$V/$name
[ -e "$out/out.mp4" ] && { echo "$out/out.mp4 exists" >&2; exit 1; }
pgrep -f waymux-session >/dev/null && { echo "a waymux session is running: no renders while it records" >&2; exit 1; }
mkdir -p "$out"
unset PYMLT_GPU_PREFIX PYMLT_GPU_DIR PYMLT_GPU_MLT_MODULES
if [ "$rt" = appimage ]; then
  export PYMLT_GPU_DIR=$Y/shotcut-appimage/squashfs-root PYMLT_GPU_MLT_MODULES=$Y/gpu-perf/overlay610/mlt-7
else
  PYMLT_GPU_PREFIX=$(cd "$rt" && pwd); export PYMLT_GPU_PREFIX
fi
cd "$out"
{ echo "runtime: $rt (PYMLT_GPU_PREFIX=${PYMLT_GPU_PREFIX:-} PYMLT_GPU_DIR=${PYMLT_GPU_DIR:-})"; echo "frames: ${frames:-all}; extra: ${extra[*]}"; } > render.log
"$PYMLT" versions >> render.log 2>&1 || true
flock "$Y/.gpu.lock" bash -c '
  nvidia-smi dmon -s um -d 2 > gpu.dmon & dm=$!
  t0=$(date +%s.%N)
  rc=0; "$0" render "$1" out.mp4 --work work ${2:+--frames "$2"} "${@:3}" >> render.log 2>&1 || rc=$?
  t1=$(date +%s.%N); kill $dm
  echo "wall $(awk -v a="$t0" -v b="$t1" "BEGIN{printf \"%.1f\", b-a}") s, rc $rc" >> render.log
  exit $rc' "$PYMLT" "$PROJ" "$frames" "${extra[@]}"
tail -4 render.log

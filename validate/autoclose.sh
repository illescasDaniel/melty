#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# autoclose.sh PREFIX: short clips and gaps on a playlist with `autoclose`, encoded slowly (ffv1), so that frames of a
# clip still wait for the encoder when the playlist closes it. melty v0.2.1 segfaults. Generated media, needs the GPU.
# Exits 1 if a render crashes or lacks frames. Runs under the shared GPU lock if MELTY_WORK is set.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi
P=$(cd "${1:?usage: autoclose.sh PREFIX}" && pwd)
if [ -n "${MELTY_WORK:-}" ]; then exec 9> "$MELTY_WORK/.gpu.lock"; flock 9; fi
t=$(mktemp -d)
trap 'trash "$t"' EXIT
unset MLT_REPOSITORY MLT_MOVIT_PATH QML2_IMPORT_PATH FREI0R_PATH LADSPA_PATH
export MLT_DATA=$P/share/mlt-7 MLT_PROFILES_PATH=$P/share/mlt-7/profiles QT_PLUGIN_PATH=$P/lib/qt6/plugins
export QT_QPA_PLATFORM=${QT_QPA_PLATFORM:-xcb}
clips=12 runs=5 bad=0
frames=$((clips * 8))

"$P/bin/ffmpeg" -v error -f lavfi -i testsrc2=s=3840x2160:r=60 -frames:v 20 -pix_fmt yuv420p -c:v ffv1 "$t/clip.mkv"
{
  echo '<mlt LC_NUMERIC="C"><profile width="3840" height="2160" progressive="1" sample_aspect_num="1" sample_aspect_den="1"'
  echo ' display_aspect_num="16" display_aspect_den="9" frame_rate_num="60" frame_rate_den="1" colorspace="709"/>'
  for i in $(seq $clips); do
    echo "<producer id=\"p$i\" in=\"0\" out=\"5\"><property name=\"resource\">$t/clip.mkv</property>"
    echo '<property name="mlt_service">avformat-novalidate</property><property name="length">20</property>'
    echo '<property name="audio_index">-1</property></producer>'
  done
  echo '<playlist id="v"><property name="autoclose">1</property>'
  for i in $(seq $clips); do echo "<entry producer=\"p$i\" in=\"0\" out=\"5\"/><blank length=\"2\"/>"; done
  echo "</playlist><tractor id=\"t\" in=\"0\" out=\"$((frames - 1))\"><track producer=\"v\"/></tractor></mlt>"
} > "$t/test.mlt"

for i in $(seq $runs); do
  c=0
  "$P/bin/melt" "$t/test.mlt" -consumer qglsl "0=avformat:$t/out.mkv" terminate_on_pause=1 real_time=-1 \
    0.mlt_image_format=yuv420p10 0.f=matroska 0.an=1 0.vcodec=ffv1 0.pix_fmt=yuv420p10le > "$t/melt.log" 2>&1 || c=$?
  n=$("$P/bin/ffprobe" -v error -count_packets -show_entries stream=nb_read_packets -of csv=p=0 "$t/out.mkv" 2>/dev/null || echo 0)
  if [ $c = 0 ] && [ "$n" = $frames ]; then echo "OK    run $i: $n frames"
  else echo "FAIL  run $i: exit $c, ${n:-0} of $frames frames"; bad=1; fi
done
exit $bad

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Sound at another speed with its pitch kept (MLT's rbpitch): validate/rbpitch.sh PREFIX [WORKDIR]
# Renders sources with 1 to 16 channels. None may crash melt; more than 10 did (fixed in the fork, 723c58f2). A tone of 440 Hz has to stay
# one with up to 10 channels. Takes a few seconds and needs no graphics card.
set -uo pipefail
P=$(realpath "$1"); W=${2:-$(dirname "$(realpath "$0")")/../build/rbpitch}
mkdir -p "$W" && cd "$W" || exit 1
export QT_QPA_PLATFORM=offscreen MLT_DATA=$P/share/mlt-7 MLT_PROFILES_PATH=$P/share/mlt-7/profiles
bad=0
for c in 1 2 6 8 10 12 16; do
  map=$(for ((i = 0; i < c; i++)); do printf '|c%d=c0' "$i"; done)
  "$P/bin/ffmpeg" -v error -nostdin -y -f lavfi -i sine=f=440:r=48000:d=3 -af "pan=${c}c$map" -c:a pcm_s16le "s$c.wav" || exit 1
  for speed in 0.5 2; do
    : > out.wav
    timeout 60 "$P/bin/melt" "timewarp:$speed:s$c.wav" warp_pitch=1 -consumer avformat:out.wav vn=1 acodec=pcm_s16le real_time=-1 > log.txt 2>&1
    status=$?
    # Upward zero crossings in half a second from the middle.
    hz=$("$P/bin/ffmpeg" -v error -nostdin -ss 0.7 -t 0.5 -i out.wav -ac 1 -ar 48000 -f s16le - 2> /dev/null | od -An -v -td2 -w2 | awk 'NR > 1 && a < 0 && $1 >= 0 {n++} {a = $1} END {print 2 * n}')
    verdict=ok
    if ((status > 128 || status == 124)) || { ((c <= 10)) && ((hz < 430 || hz > 450)); }; then verdict=WRONG bad=1; fi
    echo "$c channels at $speed: $hz Hz, status $status, $verdict"
  done
done
exit $bad

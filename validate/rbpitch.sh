#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Sound at another speed with its pitch kept (MLT's rbpitch): validate/rbpitch.sh PREFIX [WORKDIR]
# Renders sources with 1 to 16 channels, each with a tone of its own. None may crash melt; with more than 10 it wrote past the
# end of an array (fixed in the fork, 723c58f2). Up to 10 channels keep their tones; more play without the correction, so their
# tones change with the speed. Takes up to a minute and needs no graphics card.
set -uo pipefail
: "${1:?usage: rbpitch.sh PREFIX [WORKDIR]}"
P=$(realpath "$1"); W=${2:-$(dirname "$(realpath "$0")")/../build/rbpitch}
mkdir -p "$W" && cd "$W" || exit 1
export QT_QPA_PLATFORM=offscreen MLT_DATA=$P/share/mlt-7 MLT_PROFILES_PATH=$P/share/mlt-7/profiles
bad=0
for c in 1 2 6 8 10 12 16; do
  tones=$(for ((i = 0; i < c; i++)); do printf '%s0.3*sin(2*PI*%d*t)' "$( ((i)) && echo '|')" $((300 + 40 * i)); done)
  "$P/bin/ffmpeg" -v error -nostdin -y -f lavfi -i "aevalsrc=$tones:s=48000:d=3" -c:a pcm_s16le "s$c.wav" || exit 1
  for speed in 0.5 2; do
    : > out.wav
    timeout 60 "$P/bin/melt" "timewarp:$speed:s$c.wav" warp_pitch=1 -consumer avformat:out.wav vn=1 acodec=pcm_s16le channels="$c" real_time=-1 > log.txt 2>&1
    status=$?
    # Upward zero crossings of every channel in half a second from the middle.
    verdict=$("$P/bin/ffmpeg" -v error -nostdin -ss 0.7 -t 0.5 -i out.wav -ar 48000 -f s16le - 2> /dev/null | od -An -v -td2 -w$((2 * c)) |
      awk -v c="$c" -v speed="$speed" 'NF == c {for (i = 1; i <= c; i++) {if (NR > 1 && a[i] < 0 && $i >= 0) n[i]++; a[i] = $i}}
        END {for (i = 1; i <= c; i++) {want = (260 + 40 * i) * (c > 10 ? speed : 1); if (2 * n[i] < want - 12 || 2 * n[i] > want + 12) wrong = wrong " channel " i ": " 2 * n[i] " Hz, not " want}
          print wrong ? "WRONG," wrong : "ok"}')
    if ((status > 128 || status == 124)); then verdict="WRONG, melt crashed"; fi
    [ "$verdict" = ok ] || bad=1
    echo "$c channels at $speed: status $status, $verdict"
  done
done
exit $bad

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# reds.sh A.mp4 B.mp4 [STEP]: 10-bit chroma check (proposal §5.2 "10-bit reds"). Every STEP-th frame (default 120),
# signalstats' mean Cb (UAVG) and Cr (VAVG) in 10-bit code values, in both files. Reports the largest difference
# overall and on the 15 reddest sampled frames of A (highest mean Cr: the terracotta and red rows). Pass: <= 2.
set -euo pipefail
FF=${FFMPEG:-ffmpeg}
step=${3:-120}
stats() {
  "$FF" -v error -i "$1" -map 0:v -vf "select='not(mod(n\,$step))',signalstats,metadata=print:file=-" -f null - |
    awk -v step="$step" '/^frame:/ {split($1, a, ":"); n = a[2] * step}
      /UAVG=/ {split($0, u, "="); ua = u[2]}
      /VAVG=/ {split($0, v, "="); print n, ua, v[2]}'
}
sa=$(mktemp) sb=$(mktemp) both=$(mktemp)
stats "$1" > "$sa" & stats "$2" > "$sb" & wait
paste -d' ' "$sa" "$sb" > "$both"   # frame Cb_A Cr_A frame Cb_B Cr_B
awk 'function abs(x) {return x < 0 ? -x : x}
  {du = abs($2 - $5); dv = abs($3 - $6); if (du > mu) mu = du; if (dv > mv) mv = dv; c++}
  END {printf "sampled frames %d (%d vs %d): max |dCb| %.3f, max |dCr| %.3f (10-bit code values)\n", c, c, c, mu, mv}' "$both"
echo "15 reddest sampled frames of A (frame  Cb_A Cr_A  Cb_B Cr_B):"
sort -k3 -g -r "$both" | head -15 | awk 'function abs(x) {return x < 0 ? -x : x}
  {d = abs($3 - $6); e = abs($2 - $5); if (d > m) m = d; if (e > m) m = e
   printf "  %6d  %.2f %.2f  %.2f %.2f\n", $1, $2, $3, $5, $6}
  END {printf "max |diff| on these: %.3f -> %s\n", m, (m <= 2 ? "PASS" : "FAIL")}'
[ "$(wc -l < "$sa")" = "$(wc -l < "$sb")" ] || echo "WARNING: different sample counts $(wc -l < "$sa") vs $(wc -l < "$sb")"
trash "$sa" "$sb" "$both"

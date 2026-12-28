#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# reds.sh A.mp4 B.mp4 [STEP]: 10-bit chroma check (proposal §5.2 "10-bit reds"). Every STEP-th frame (default 120),
# signalstats' mean Cb (UAVG) and Cr (VAVG) in 10-bit code values, in both files. Reports the largest difference
# overall and on the 15 reddest sampled frames of A (highest mean Cr: the terracotta and red rows). Pass: <= 2.
# Exits 1 on FAIL, or if the two files give different numbers of samples.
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
stats "$1" > "$sa" &
pa=$!
stats "$2" > "$sb" &
pb=$!
wait "$pa" || { echo "reds.sh: cannot read $1" >&2; exit 1; }
wait "$pb" || { echo "reds.sh: cannot read $2" >&2; exit 1; }
na=$(wc -l < "$sa") nb=$(wc -l < "$sb")
paste -d' ' "$sa" "$sb" | awk 'NF == 6' > "$both"   # frame Cb_A Cr_A frame Cb_B Cr_B, where both have the sample
awk -v na="$na" -v nb="$nb" 'function abs(x) {return x < 0 ? -x : x}
  {du = abs($2 - $5); dv = abs($3 - $6); if (du > mu) mu = du; if (dv > mv) mv = dv; c++}
  END {printf "sampled frames %d (%d vs %d): max |dCb| %.3f, max |dCr| %.3f (10-bit code values)\n", c, na, nb, mu, mv}' "$both"
echo "15 reddest sampled frames of A (frame  Cb_A Cr_A  Cb_B Cr_B):"
failed=0
sort -k3 -g -r "$both" | awk 'function abs(x) {return x < 0 ? -x : x}
  NR <= 15 {d = abs($3 - $6); e = abs($2 - $5); if (d > m) m = d; if (e > m) m = e
   printf "  %6d  %.2f %.2f  %.2f %.2f\n", $1, $2, $3, $5, $6}
  END {printf "max |diff| on these: %.3f\n", m; exit !(NR > 0 && m <= 2)}' || failed=1
[ "$na" = "$nb" ] || { echo "different sample counts: $na vs $nb"; failed=1; }
[ "$failed" = 0 ] && echo PASS || echo FAIL
trash "$sa" "$sb" "$both"
exit $failed

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# compare.sh A B: two renders from validate/render.sh (dirs) or two mp4 files.
# Video: frame counts, identical decoded frames (framemd5), per-frame PSNR (Y and all planes): avg, min, lowest frames.
# Audio: md5 of the decoded audio.wav (dirs) and of the decoded final audio; packet counts; stream metadata.
# Uses the ffmpeg on PATH (or $FFMPEG). Writes the per-frame stats next to B (the new render; never next to A, which may be a reference export) as cmp-<A>.psnr.
set -euo pipefail
FF=${FFMPEG:-ffmpeg} FP=${FFPROBE:-ffprobe}
mp4() { [ -d "$1" ] && echo "$1/out.mp4" || echo "$1"; }
a=$(mp4 "$1") b=$(mp4 "$2")
stats=$(dirname "$b")/cmp-$(basename "$(dirname "$a")")-$(basename "$a" .mp4).psnr
meta() { "$FP" -v error -count_packets -show_entries \
  stream=codec_name,pix_fmt,color_range,color_space,color_primaries,color_transfer,r_frame_rate,nb_read_packets,sample_rate,channels \
  -of compact=nk=0 "$1"; }
echo "== metadata"; diff <(meta "$a") <(meta "$b") && echo "identical:" && meta "$a"
echo "== video"
fa=$(mktemp) fb=$(mktemp)
"$FF" -v error -i "$a" -map 0:v -f framemd5 - | grep -v '^#' | awk -F, '{print $NF}' > "$fa" &
"$FF" -v error -i "$b" -map 0:v -f framemd5 - | grep -v '^#' | awk -F, '{print $NF}' > "$fb" &
wait
same=$(paste "$fa" "$fb" | awk '$1==$2' | wc -l); total=$(wc -l < "$fa")
first=$(paste "$fa" "$fb" | awk '$1!=$2 && f==""{f=NR-1} END{print f}')
echo "frames $total vs $(wc -l < "$fb"); identical decoded frames $same ($(awk -v s="$same" -v t="$total" "BEGIN{printf \"%.1f\", 100*s/t}") %), first difference at ${first:-none}"
trash "$fa" "$fb"
"$FF" -v error -i "$a" -i "$b" -lavfi "[0:v][1:v]psnr=stats_file=$stats" -f null -
awk '{for(i=1;i<=NF;i++){split($i,k,":"); if(k[1]=="n")n=k[2]; if(k[1]=="psnr_avg")v=k[2]; if(k[1]=="psnr_y")y=k[2]}
  if(v=="inf")v=99; if(y=="inf")y=99; s+=v; sy+=y; c++
  if(min==""||v<min){min=v; mf=n-1}; if(miny==""||y<miny){miny=y; myf=n-1}; if(y<60)u60++; if(v<50)u50++}
  END{printf "PSNR all planes: avg %.2f, min %.2f dB (frame %d); Y: avg %.2f, min %.2f dB (frame %d); frames with Y<60: %d, all<50: %d\n", s/c, min, mf, sy/c, miny, myf, u60, u50}' "$stats"
awk '{for(i=1;i<=NF;i++){split($i,k,":"); if(k[1]=="n")n=k[2]; if(k[1]=="psnr_y")y=k[2]}; print y, n-1}' "$stats" \
  | sort -g | awk 'NR<=8' | tr '\n' ' ' | sed 's/^/lowest Y (dB frame): /'; echo
echo "== audio"
if [ -d "$1" ] && [ -d "$2" ]; then
  echo "audio.wav decoded md5: $("$FF" -v error -i "$1/work/audio.wav" -map 0:a -f md5 -) vs $("$FF" -v error -i "$2/work/audio.wav" -map 0:a -f md5 -)"
fi
echo "final audio decoded md5: $("$FF" -v error -i "$a" -map 0:a -f md5 -) vs $("$FF" -v error -i "$b" -map 0:a -f md5 -)"
for f in "$a" "$b"; do
  "$FF" -nostats -i "$f" -map 0:a:0 -af ebur128=peak=true -f null - 2>&1 | awk '/I:/{i=$2} /Peak:/{p=$2} END{printf "loudness %s LUFS, true peak %s dBFS  ", i, p}'
  echo "($f)"
done

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Is the sound of a cut source exact? Cuts noise in many formats at several frames and compares each cut with the original.
#
#   validate/sound-cuts.sh PREFIX [WORKDIR]
#
# Needs ffmpeg with the usual encoders and python3 with numpy (PYTHON=... chooses another). No graphics card, but an X server.
# Prints samples at 48 kHz: 0 is exact, more is early, less is late. Files whose times are in whole milliseconds (.mkv) can be
# off by one or two of them. Fails above 96.
set -euo pipefail
: "${1:?usage: sound-cuts.sh PREFIX [WORKDIR]}"
prefix=$(realpath "$1"); work=${2:-$(dirname "$0")/../build/sound-cuts}; mkdir -p "$work/out"; cd "$work"
ln -sfn "$prefix" prefix
ff() { ffmpeg -v error -y "$@"; }
ff -f lavfi -i anoisesrc=d=10:seed=6:r=48000:a=0.1 -ac 2 -c:a pcm_s24le noise.wav
ff -f lavfi -i testsrc2=s=320x192:r=60:d=10,format=yuv420p -c:v libx264 -bf 3 -preset ultrafast -g 120 picture.mkv
opus=(-c:a libopus -b:a 320k) aac=(-c:a aac -b:a 320k) mp3=(-c:a libmp3lame -b:a 320k)
for f in mkv mp4; do
  ff -i picture.mkv -i noise.wav -map 0:v -map 1:a -c:v copy "${opus[@]}" "opus-video.$f"
  ff -i picture.mkv -i noise.wav -map 0:v -map 1:a -c:v copy "${aac[@]}" "aac-video.$f"
  ff -i picture.mkv -i noise.wav -map 0:v -map 1:a -c:v copy "${mp3[@]}" "mp3-video.$f"
done
ff -i picture.mkv -i noise.wav -map 0:v -map 1:a -c:v copy -c:a pcm_s24le pcm-video.mov
for f in opus mka webm; do ff -i noise.wav "${opus[@]}" "sound.$f"; done
ff -i noise.wav "${aac[@]}" sound.m4a; ff -i noise.wav "${mp3[@]}" sound.mp3; ff -i noise.wav sound.flac
ff -i noise.wav -c:a libvorbis -q:a 9 sound.ogg; ff -i noise.wav -c:a pcm_s16le sound.wav
cat > one.sh <<'I'
#!/usr/bin/env bash
unset MLT_REPOSITORY; export MLT_DATA=$PWD/prefix/share/mlt-7 MLT_PROFILES_PATH=$PWD/prefix/share/mlt-7/profiles
exec ./prefix/bin/melt -profile atsc_720p_60 "$2" "in=$1" "out=$(($1 + 119))" -consumer "avformat:out/$2~$1.wav" \
  video_off=1 vn=1 acodec=pcm_s24le ar=48000 channels=2 > "out/$2~$1.log" 2>&1
I
for f in *-video.* sound.*; do for cut in 0 1 7 60 120 150 360 401; do echo "$cut $f"; done; done | xargs -P 6 -L 1 bash one.sh
cat > compare.py <<'I'
import glob, os, sys, wave
import numpy as np
def read(path):
    w = wave.open(path); n = w.getsampwidth()
    b = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, n * w.getnchannels())
    return b[:, n - 1].astype(np.int8).astype(float) * 256 + b[:, n - 2]
N = 1 << 20; whole = np.fft.rfft(read("noise.wav"), N); rows = {}; bad = 0
for f in glob.glob("out/*.wav"):
    source, cut = os.path.basename(f)[:-4].split("~"); cut = int(cut)
    at = int(np.argmax(np.fft.irfft(whole * np.conj(np.fft.rfft(read(f)[12000:84000], N)), N)))
    rows.setdefault(source, {})[cut] = at - 12000 - cut * 800
for source, cuts in sorted(rows.items()):
    wrong = len(cuts) < 8 or any(abs(o) > 96 for o in cuts.values()); bad += wrong
    print(f"{source:16}", " ".join(f"{c}:{o:+d}" for c, o in sorted(cuts.items())), "WRONG" if wrong else "")
sys.exit(bad > 0)
I
"${PYTHON:-python3}" compare.py

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# check-prefix.sh PREFIX: every ELF in PREFIX may only need libraries from PREFIX/lib or from the host list below
# (glibc, the GCC runtime, glvnd GL/EGL, X11/xcb/xkbcommon). Also: every dependency resolves (ldd), no RUNPATH is
# absolute, the programs, libmovit, MLT's modules and their data are there, and melt loads every module. Exits 1 on any
# violation. check-prefix.sh PREFIX [REPORT]: full ldd output to REPORT.
set -euo pipefail
[ $# -ge 1 ] || { echo "usage: check-prefix.sh PREFIX [REPORT]" >&2; exit 1; }
[ -d "$1" ] || { echo "check-prefix.sh: $1 is not a folder; give the prefix to check." >&2; exit 1; }
P=$(cd "$1" && pwd)
REPORT=${2:-$(dirname "$P")/ldd-report-$(basename "$P").txt}
HOST_RE='^(libc\.so\.6|libm\.so\.6|libdl\.so\.2|libpthread\.so\.0|librt\.so\.1|libresolv\.so\.2|libutil\.so\.1|libmvec\.so\.1|ld-linux-x86-64\.so\.2'
HOST_RE+='|libstdc\+\+\.so\.6|libgcc_s\.so\.1'
HOST_RE+='|libGL\.so\.1|libGLX\.so\.0|libOpenGL\.so\.0|libEGL\.so\.1|libGLdispatch\.so\.0'
HOST_RE+='|libX11\.so\.6|libX11-xcb\.so\.1|libXext\.so\.6|libxcb(-[a-z0-9-]+)?\.so\.[0-9]+|libxkbcommon(-x11)?\.so\.0)$'
# A sanitizer build (build.sh --sanitize) also takes GCC's sanitizer runtimes from the host.
[[ $(basename "$P") == prefix-sanitize* || -n ${MELTY_SANITIZE:-} ]] && HOST_RE="${HOST_RE%)\$}|libasan\.so\.8|libubsan\.so\.1|libtsan\.so\.2)\$"
is_elf() { [ -f "$1" ] && [ ! -L "$1" ] && [ "$(head -c4 "$1" | od -An -c | tr -d ' ')" = '177ELF' ]; }
bad=0 n=0
declare -A hostlibs=()
: > "$REPORT"
# What the renders need. The MLT modules are the ones CMakeLists.txt builds (-DMOD_...=ON, and core).
MODULES='avformat core movit normalize qt6 rnnoise rubberband xine xml'
need=(bin/melt bin/ffmpeg bin/ffprobe lib/libmovit.so)
for m in $MODULES; do need+=("lib/mlt-7/libmlt$m.so"); done
for f in "${need[@]}"; do
  [ -f "$P/$f" ] || { echo "MISSING $f"; bad=1; }
done
for d in profiles $MODULES; do
  [ -n "$(ls -A "$P/share/mlt-7/$d" 2>/dev/null)" ] || { echo "MISSING data in share/mlt-7/$d"; bad=1; }
done
compgen -G "$P/share/movit/*.frag" >/dev/null || { echo "MISSING shaders in share/movit"; bad=1; }
while IFS= read -r -d '' f; do
  is_elf "$f" || continue
  case $f in *.a|*.o) continue ;; esac
  r=${f#"$P"/}
  # Read all of readelf's output first: a reader that stops early would make it fail, and the file be skipped.
  header=$(readelf -h "$f" 2>/dev/null) || { echo "BROKEN $r: readelf cannot read it"; bad=1; continue; }
  [[ $header =~ Type:[[:space:]]+(DYN|EXEC) ]] || continue
  n=$((n+1))
  dyn=$(readelf -d "$f" 2>/dev/null) || { echo "BROKEN $r: readelf cannot read it"; bad=1; continue; }
  # shellcheck disable=SC2016 # $ORIGIN below is meant literally
  rp=$(sed -n 's/.*(RUNPATH).*\[\(.*\)\]/\1/p;s/.*(RPATH).*\[\(.*\)\]/RPATH:\1/p' <<<"$dyn")
  # shellcheck disable=SC2016 # $ORIGIN is meant literally
  case $rp in ''|'$ORIGIN'|'$ORIGIN/'*) ;; *) echo "BAD RUNPATH $r: $rp"; bad=1 ;; esac
  # shellcheck disable=SC2013 # library names have no spaces
  for lib in $(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"$dyn"); do
    if [ -e "$P/lib/$lib" ]; then :
    elif [[ $lib =~ $HOST_RE ]]; then hostlibs[$lib]=1
    else echo "STRAY $r needs $lib (not in the prefix, not a host-provided library)"; bad=1; fi
  done
  out=$(env -u LD_LIBRARY_PATH ldd "$f" 2>&1 || true)
  { echo "== $r"; echo "$out"; } >> "$REPORT"
  if grep -q 'not found' <<<"$out"; then echo "UNRESOLVED $r:"; grep 'not found' <<<"$out"; bad=1; fi
  # resolved inside the prefix or a host dir: flag a prefix lib that resolved to the host copy
  while IFS= read -r line; do
    so=${line%% => *} path=${line#* => }
    path=${path% (0x*}
    [ -e "$P/lib/$so" ] && [ -n "$path" ] && [[ $path != "$P"/* ]] && { echo "LEAK $r: $so resolved to $path"; bad=1; }
  done < <(grep '=>' <<<"$out" | sed 's/^\s*//')
done < <(find "$P/bin" "$P/lib" -type f -print0)
[ $n -gt 0 ] || { echo "MISSING: no ELF file in bin/ and lib/"; bad=1; }
# melt says which module it cannot load, but still exits 0.
if [ -f "$P/bin/melt" ]; then
  if ! log=$(env -u LD_LIBRARY_PATH -u MLT_REPOSITORY -u MLT_REPOSITORY_DENY -u MLT_DATA -u MLT_PROFILES_PATH \
    ASAN_OPTIONS=protect_shadow_gap=0:detect_leaks=0 TSAN_OPTIONS=exitcode=0 QT_QPA_PLATFORM=offscreen \
    timeout 120 "$P/bin/melt" -query filters 2>&1 >/dev/null); then
    echo "BROKEN bin/melt: -query filters failed:"; echo "$log"; bad=1
  elif [[ $log == *"mlt_repository_init: failed"* ]]; then
    echo "BROKEN MLT module:"; echo "$log"; bad=1
  fi
fi
echo "check: $n ELF files; host libraries needed directly: $(printf "%s\n" "${!hostlibs[@]}" | sort | tr "\n" " ")"
echo "check: full ldd output in $REPORT"
if [ $bad = 0 ]; then echo "check: OK"; else echo "check: FAILED"; exit 1; fi

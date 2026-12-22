#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# check-prefix.sh PREFIX: every ELF in PREFIX may only need libraries from PREFIX/lib or from the host list below
# (glibc, the GCC runtime, glvnd GL/EGL, X11/xcb/xkbcommon). Also: every dependency resolves (ldd), and no RUNPATH
# is absolute. Exits 1 on any violation. check-prefix.sh PREFIX [REPORT]: full ldd output to REPORT.
set -euo pipefail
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
while IFS= read -r -d '' f; do
  is_elf "$f" || continue
  case $f in *.a|*.o) continue ;; esac
  readelf -h "$f" 2>/dev/null | grep -qE 'Type:\s+(DYN|EXEC)' || continue
  n=$((n+1)); r=${f#"$P"/}
  rp=$(readelf -d "$f" | sed -n 's/.*(RUNPATH).*\[\(.*\)\]/\1/p;s/.*(RPATH).*\[\(.*\)\]/RPATH:\1/p')
  case $rp in ''|'$ORIGIN'|'$ORIGIN/'*) ;; *) echo "BAD RUNPATH $r: $rp"; bad=1 ;; esac
  for lib in $(readelf -d "$f" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p'); do
    if [ -e "$P/lib/$lib" ]; then :
    elif [[ $lib =~ $HOST_RE ]]; then hostlibs[$lib]=1
    else echo "STRAY $r needs $lib (not in the prefix, not a host-provided library)"; bad=1; fi
  done
  out=$(env -u LD_LIBRARY_PATH ldd "$f" 2>&1 || true)
  { echo "== $r"; echo "$out"; } >> "$REPORT"
  if grep -q 'not found' <<<"$out"; then echo "UNRESOLVED $r:"; grep 'not found' <<<"$out"; bad=1; fi
  # resolved inside the prefix or a host dir: flag a prefix lib that resolved to the host copy
  while read -r so _ path _; do
    [ -e "$P/lib/$so" ] && [ -n "$path" ] && [[ $path != "$P"/* ]] && { echo "LEAK $r: $so resolved to $path"; bad=1; }
  done < <(grep '=>' <<<"$out" | sed 's/^\s*//')
done < <(find "$P/bin" "$P/lib" -type f -print0)
echo "check: $n ELF files; host libraries needed directly: $(printf "%s\n" "${!hostlibs[@]}" | sort | tr "\n" " ")"
echo "check: full ldd output in $REPORT"
[ $bad = 0 ] && echo "check: OK" || { echo "check: FAILED"; exit 1; }

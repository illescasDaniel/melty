#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# fixup-prefix.sh PREFIX WORK: make PREFIX relocatable and self-describing.
#   - every ELF gets RUNPATH $ORIGIN/<relative path to PREFIX/lib> (no absolute build paths)
#   - bin/qt.conf, so Qt finds its plugins from the prefix wherever it is unpacked
#   - share/licenses/<component>/ with each component's licence files
#   - VERSION: melty's own version and the exact pin of every component
set -euo pipefail
P=$(cd "$1" && pwd) WORK=$2
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

is_elf() { [ -f "$1" ] && [ ! -L "$1" ] && [ "$(head -c4 "$1" | od -An -c | tr -d ' ')" = '177ELF' ]; }
n=0
while IFS= read -r -d '' f; do
  is_elf "$f" || continue
  case $f in *.a|*.o) continue ;; esac
  # Read all of readelf's output first: a reader that stops early would make it fail, and the file be skipped.
  header=$(readelf -h "$f") || { echo "fixup-prefix.sh: readelf cannot read $f; rebuild that component." >&2; exit 1; }
  [[ $header =~ Type:[[:space:]]+(DYN|EXEC) ]] || continue
  rel=$(realpath --relative-to="$(dirname "$f")" "$P/lib")
  # shellcheck disable=SC2016 # $ORIGIN is for the loader, not the shell
  rp='$ORIGIN'; [ "$rel" = . ] || rp="\$ORIGIN/$rel"
  patchelf --set-rpath "$rp" "$f"
  n=$((n+1))
done < <(find "$P/bin" "$P/lib" -type f -print0)
echo "fixup: RUNPATH set on $n ELF files"

printf '[Paths]\nPrefix = ..\nPlugins = lib/qt6/plugins\nLibraryExecutables = lib/qt6/libexec\n' > "$P/bin/qt.conf"

L=$P/share/licenses
mkdir -p "$L/melty"
cp "$ROOT/LICENSE" "$ROOT/THIRD_PARTY.md" "$L/melty/"
while read -r name _ _ key; do
  src=$WORK/src/$name-$key/src
  [ -d "$src" ] || continue
  mkdir -p "$L/$name"
  find "$src" -maxdepth 1 \( -iname 'COPYING*' -o -iname 'LICENSE*' -o -iname 'LICENCE*' -o -iname 'COPYRIGHT*' \
    -o -iname 'PATENTS*' -o -iname 'AUTHORS' \) -type f -exec cp {} "$L/$name/" \;
  [ -d "$src/LICENSES" ] && cp -R "$src/LICENSES" "$L/$name/"
  if [ "$name" = svt-av1 ]; then # third-party code compiled into the library
    for d in fastfeat safestringlib; do cp "$src/third_party/$d/LICENSE" "$L/$name/LICENSE.$d"; done
  fi
  # Qt's libpng is compiled into freetype too (scripts/freetype-png.sh).
  if [ "$name" = freetype ]; then cp "$ROOT/sources/qtbase/src/3rdparty/libpng/LICENSE" "$L/$name/LICENSE.libpng"; fi
  [ -z "$(ls -A "$L/$name")" ] && [ -f "$src/README" ] && cp "$src/README" "$L/$name/"
done < "$WORK/component-keys.txt"
# Components whose licence is only in their source headers.
grep -h -m1 -A22 'Copyright' "$WORK"/src/nv-codec-headers-*/src/include/ffnvcodec/dynlink_loader.h \
  > "$L/nv-codec-headers/LICENSE.from-dynlink_loader.h" 2>/dev/null || true
cp "$WORK"/src/mlt-*/src/src/modules/xine/gpl "$L/mlt/xine-COPYING" 2>/dev/null || true

# shellcheck disable=SC1091 # /etc/os-release is the build host's
{
  echo "melty ${MELTY_VERSION:-$(git -C "$ROOT" describe --tags --always --dirty 2>/dev/null || echo unknown)}"
  echo "built $(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%dT%H:%M:%SZ) on $(. /etc/os-release; echo "$PRETTY_NAME"), $(gcc --version | head -1)"
  echo
  printf '%-18s %-28s %s\n' component version pin
  grep -vE '^\s*(#|$)' "$ROOT/versions.lock" | awk '{printf "%-18s %-28s %s\n", $1, $3, $4}'
  echo
  echo "patches:"
  (cd "$ROOT" && find patches -name '*.patch' | sort | while read -r p; do echo "  $p $(sha256sum "$p" | cut -c1-16)"; done)
} > "$P/VERSION"
echo "fixup: wrote $P/VERSION"

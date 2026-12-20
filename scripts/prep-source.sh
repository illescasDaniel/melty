#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# prep-source.sh NAME DEST: make DEST a fresh, patched copy of component NAME's source.
#   git component:     sources/NAME (the pinned submodule, without .git)
#   tarball component: sources/_tarballs/<file> unpacked (top directory stripped)
#   then every patches/NAME/*.patch, in name order, with `patch -p1`.
# The submodules are never modified, so `git status` stays clean.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
name=$1 dest=$2
read -r _ kind version pin url _ < <(grep -vE '^\s*(#|$)' "$ROOT/versions.lock" | awk -v n="$name" '$1==n')
[ -n "${kind:-}" ] || { echo "prep-source: $name not in versions.lock" >&2; exit 1; }
rm -rf "$dest"; mkdir -p "$dest"
case $kind in
  git)
    [ -e "$ROOT/sources/$name/.git" ] || { echo "prep-source: sources/$name missing (scripts/pins.sh sync)" >&2; exit 1; }
    (cd "$ROOT/sources/$name" && tar --exclude=.git -cf - .) | tar -xf - -C "$dest" ;;
  tarball)
    tar -xf "$ROOT/sources/_tarballs/$(basename "$url")" -C "$dest" --strip-components=1 ;;
esac
# Component extras that the upstream build would otherwise download.
case $name in
  rnnoise)
    read -r _ _ _ msha murl _ < <(grep -vE '^\s*(#|$)' "$ROOT/versions.lock" | awk '$1=="rnnoise-model"')
    [ "$(cat "$dest/model_version")" = "$msha" ] || { echo "prep-source: rnnoise model_version != rnnoise-model pin" >&2; exit 1; }
    cp "$ROOT/sources/_tarballs/$(basename "$murl")" "$dest/" ;;
  opus)
    # No .git in the copy: give the CMake/autotools version logic the release number.
    echo "PACKAGE_VERSION=\"${version#v}\"" > "$dest/package_version" ;;
esac
shopt -s nullglob
for p in "$ROOT/patches/$name"/*.patch; do
  echo "prep-source: $name: applying $(basename "$p")"
  patch -d "$dest" -p1 --forward --batch --quiet < "$p"
done
printf '%s %s %s\n' "$name" "$version" "$pin" > "$dest/.melty-source"

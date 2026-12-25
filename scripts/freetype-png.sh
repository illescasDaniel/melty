#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# FreeType needs libpng for fonts with pictures (colour emoji). We have no libpng of our own, and Qt brings one: this makes
# a static library of it, with hidden symbols, and runs FreeType's configure command, which finds it with pkg-config.
#
#   scripts/freetype-png.sh OUTPUT_FOLDER ZLIB_PREFIX CFLAGS KEY COMMAND...     KEY is not used: it is there for the build's key
set -euo pipefail
src=$(cd "$(dirname "${BASH_SOURCE[0]}")/../sources/qtbase/src/3rdparty/libpng" && pwd) out=$1 prefix=$2 cflags=$3
shift 4
mkdir -p "$out"
cd "$out"
# shellcheck disable=SC2086
for f in "$src"/*.c; do
  cc $cflags "-ffile-prefix-map=$src=/usr/src/melty/libpng" -DNDEBUG -DPNG_ARM_NEON_OPT=0 -DPNG_INTEL_SSE_OPT=0 -fPIC -fvisibility=hidden -I"$src" -I"$prefix/include" -c "$f"
done
ar rcsD libpng16.a ./*.o
version=$(sed -n 's/^#define PNG_LIBPNG_VER_STRING "\(.*\)"/\1/p' "$src/png.h")
printf 'Name: libpng\nDescription: libpng from Qt\nVersion: %s\nRequires: zlib\nLibs: -L%s -lpng16 -lm\nCflags: -I%s\n' "$version" "$out" "$src" > libpng.pc
PKG_CONFIG_PATH=$out:${PKG_CONFIG_PATH:-} exec "$@"

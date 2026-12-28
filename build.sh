#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the melty prefix from source.
#
#   ./build.sh                 in the pinned podman container (Debian 13), into out/prefix, then dist/ tarballs
#   ./build.sh --native        on this host instead, into out/prefix-native (quick iteration; no tarballs)
#   ./build.sh --sanitize      test build in out/prefix-sanitize: MLT with ASan and UBSan (--sanitize-thread: with TSan, in
#                              out/prefix-sanitize-thread), the rest copied from the last container build (docs/build.md);
#                              no tarballs
#   options:
#     --target NAME            build only component NAME (and what it needs), e.g. --target mlt
#     --clean                  wipe the work tree and the prefix first (a release build should start clean)
#     --rebuild-image          rebuild the container image even if it exists
#     --no-dist                skip the dist/ tarballs
#     --jobs N                 parallel jobs (default: all CPUs)
#
# The container runs with --network=none: everything must come from sources/ (scripts/pins.sh sync fetches it first).
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$ROOT"
native=0 sanitize="" target="" clean=0 rebuild_image=0 dist=1 jobs=""
die() { echo "build.sh: $*" >&2; exit 1; }
while [ $# -gt 0 ]; do
  case $1 in
    --target|--jobs) [ -n "${2:-}" ] && [[ $2 != --* ]] || die "$1 needs a value" ;;
  esac
  case $1 in
    --native) native=1; dist=0 ;;
    --sanitize) sanitize=address,undefined; dist=0 ;;
    --sanitize-thread) sanitize=thread; dist=0 ;;
    --target) target=$2; shift ;;
    --clean) clean=1 ;;
    --rebuild-image) rebuild_image=1 ;;
    --no-dist) dist=0 ;;
    --jobs) jobs=$2; shift ;;
    -h|--help) sed -n '3,17p' "$0"; exit 0 ;;
    *) echo "build.sh: unknown option $1" >&2; exit 1 ;;
  esac
  shift
done
if [ -n "$sanitize" ] && [ $native = 1 ]; then die "--sanitize is a container build"; fi
[ -z "$jobs" ] || [[ $jobs =~ ^[1-9][0-9]*$ ]] || die "--jobs needs a positive whole number, not '$jobs'"
if [ -n "$target" ]; then
  targets=$(sed -n 's/^melty_component(\([a-z0-9-]*\).*/\1/p' CMakeLists.txt; printf 'fixup\ncheck\n')
  grep -qxF -- "$target" <<<"$targets" || die "unknown --target '$target'; use one of: ${targets//$'\n'/ }"
  [ $clean = 0 ] || die "--clean wipes the whole prefix, so don't use it with --target"
fi

log() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

log "sources: sync submodules and tarballs with versions.lock"
scripts/pins.sh sync >/dev/null
scripts/pins.sh check

export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct)}
MELTY_VERSION=$(git describe --tags --always --dirty 2>/dev/null || echo 0.0.0)
export MELTY_VERSION
cmake_args=(-G Ninja ${jobs:+-DMELTY_JOBS=$jobs})
build_args=(${target:+--target "$target"})

if [ $native = 1 ]; then
  WORK=$ROOT/build/native PREFIX=$ROOT/out/prefix-native
  missing=()
  for t in cmake ninja meson nasm autoconf automake libtoolize aclocal pkg-config patchelf make gcc g++ perl python3; do
    command -v "$t" >/dev/null || missing+=("$t")
  done
  [ ${#missing[@]} = 0 ] || { echo "build.sh --native: missing tools: ${missing[*]} (or use the container: ./build.sh)" >&2; exit 1; }
  if [ $clean = 1 ]; then for d in "$WORK" "$PREFIX"; do if [ -e "$d" ]; then trash "$d"; fi; done; fi
  mkdir -p "$WORK" "$PREFIX"
  log "native superbuild -> $PREFIX"
  cmake -S "$ROOT" -B "$WORK/work" "${cmake_args[@]}" -DMELTY_PREFIX="$PREFIX"
  cmake --build "$WORK/work" "${build_args[@]}"
else
  WORK=$ROOT/build/container PREFIX=$ROOT/out/prefix
  base_work=$WORK base_prefix=$PREFIX
  if [ -n "$sanitize" ]; then
    s="sanitize"; [ "$sanitize" != thread ] || s="sanitize-thread"
    WORK=$ROOT/build/$s PREFIX=$ROOT/out/prefix-$s
    cmake_args+=("-DMELTY_SANITIZE=$sanitize")
  fi
  IMAGE=melty-build:$(sha256sum container/Containerfile | cut -c1-12)
  if [ $rebuild_image = 1 ] || ! podman image exists "$IMAGE"; then
    log "container image $IMAGE"
    podman build -t "$IMAGE" -f container/Containerfile container
  fi
  if [ $clean = 1 ]; then for d in "$WORK" "$PREFIX"; do if [ -e "$d" ]; then trash "$d"; fi; done; fi
  if [ -n "$sanitize" ] && [ ! -e "$WORK" ]; then
    # Work tree and prefix are copied together: the stamps in one say what is installed in the other.
    [ -e "$base_work/work" ] && [ -x "$base_prefix/bin/melt" ] \
      || { echo "build.sh --sanitize: run ./build.sh first (it starts from that build)" >&2; exit 1; }
    if [ -e "$PREFIX" ]; then trash "$PREFIX"; fi
    log "copy the container build -> $WORK, $PREFIX"
    cp -a --reflink=auto "$base_prefix" "$PREFIX"
    cp -a --reflink=auto "$base_work" "$WORK"
  fi
  mkdir -p "$WORK" "$PREFIX"
  log "container superbuild ($IMAGE, --network=none) -> $PREFIX"
  podman run --rm --network=none --userns=keep-id \
    -e SOURCE_DATE_EPOCH -e MELTY_VERSION \
    -v "$ROOT:/src:ro" -v "$WORK:/build" -v "$PREFIX:/prefix" -w /build "$IMAGE" \
    bash -c "cmake -S /src -B /build/work ${cmake_args[*]} -DMELTY_PREFIX=/prefix && cmake --build /build/work ${build_args[*]}"
  podman image inspect "$IMAGE" --format '{{.Id}}' > "$WORK/image-id.txt"
fi

[ -n "$target" ] && { log "built target $target"; exit 0; }

log "check on this host: libraries of every binary (ldd)"
scripts/check-prefix.sh "$PREFIX" "$WORK/ldd-report-host.txt"

if [ $dist = 1 ]; then
  log "dist tarballs"
  mkdir -p dist
  name=melty-$MELTY_VERSION-linux-x86_64
  # The runtime prefix: no headers, static libs, pkg-config/CMake files, Qt build tools or mkspecs.
  tar -C "$(dirname "$PREFIX")" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$SOURCE_DATE_EPOCH" \
    --transform "s|^$(basename "$PREFIX")|$name|" \
    --exclude='*/include' --exclude='*.a' --exclude='*.la' --exclude='*/lib/pkgconfig' --exclude='*/lib/cmake' \
    --exclude='*/share/pkgconfig' --exclude='*/lib/qt6/mkspecs' --exclude='*/lib/qt6/metatypes' \
    --exclude='*/lib/qt6/modules' --exclude='*/lib/qt6/sbom' --exclude='*/share/doc' --exclude='*/share/man' \
    --exclude='*/share/aclocal' --exclude='*/share/eigen3' --exclude='*/lib/qt6/libexec' \
    -cf - "$(basename "$PREFIX")" | zstd -T0 -19 -q -o "dist/$name.tar.zst" -f
  # Corresponding source (GPL-3 §6): this repo at this commit, every pinned source and tarball, the patches.
  src=melty-$MELTY_VERSION-source
  # A submodule that is not checked out is listed as a folder, without its files.
  while IFS= read -r -d '' f; do
    [ ! -d "$f" ] || [ -L "$f" ] || die "$f is not checked out: run scripts/pins.sh sync"
  done < <(git ls-files -z --recurse-submodules)
  { git ls-files -z --recurse-submodules
    (cd sources/_tarballs && find . -mindepth 1 -maxdepth 1 ! -name '.*' -printf 'sources/_tarballs/%P\0'); } \
    | sort -zu \
    | tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$SOURCE_DATE_EPOCH" \
        --transform "s|^|$src/|" --null -T - -cf - | zstd -T0 -10 -q -o "dist/$src.tar.zst" -f
  ls -la dist/
fi
log "done: $PREFIX ($(cat "$PREFIX/VERSION" | head -1))"

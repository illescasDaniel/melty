#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# test.sh: tests of pins.sh, check-prefix.sh, build.sh and the validation scripts, in temporary clones of the working
# tree. Offline, nothing is built. The tests of a copy of a built prefix need out/prefix (or MELTY_TEST_PREFIX=...).
# The checks are single-quoted strings that ok() evaluates, so shellcheck sees neither their variables nor their calls.
# shellcheck disable=SC2016,SC2034,SC2329
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
PREFIX=${MELTY_TEST_PREFIX:-$ROOT/out/prefix}
t=$(mktemp -d)
trap 'trash "$t" 2>/dev/null || echo "test.sh: left $t behind (no trash command)"' EXIT
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@test.invalid GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@test.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
failed=0

ok() { # description command: the command has to succeed
  if eval "$2" >/dev/null 2>&1; then echo "ok    $1"; else echo "FAIL  $1"; failed=1; fi
}
run() { out=$("$@" 2>&1); status=$?; }
has() { [[ $out == *"$1"* ]]; }

# A repository with the working tree's scripts and no submodules.
clone() {
  local d
  d=$(mktemp -d "$t/melty.XXXXXX")
  (cd "$ROOT" && cp -R build.sh CMakeLists.txt versions.lock scripts validate container "$d")
  git -C "$d" init -q && git -C "$d" add -A && git -C "$d" commit -qm test
  echo "$d"
}

# A component's own repository, with tags v1 and v9.
comp=$t/comp
git init -q "$comp"
echo 1 > "$comp/file"; git -C "$comp" add file; git -C "$comp" commit -qm one; git -C "$comp" tag v1
echo 9 > "$comp/file"; git -C "$comp" commit -qam nine; git -C "$comp" tag v9
v1=$(git -C "$comp" rev-parse 'v1^{commit}') v9=$(git -C "$comp" rev-parse 'v9^{commit}')

lock() { printf 'zlib  git  v1  %s  file://%s\n' "$v1" "$comp" > "$1/versions.lock"; }

echo "== pins.sh"
m=$(clone); lock "$m"; mkdir -p "$m/sources/zlib"; git -C "$m" remote add origin file:///melty
head=$(git -C "$m" rev-parse HEAD)
run "$m/scripts/pins.sh" set zlib v9
ok "set without the submodule stops and says so" '[ $status != 0 ] && has "not checked out"'
ok "... and leaves the repository alone" '[ "$(git -C "$m" remote get-url origin)" = file:///melty ] && [ "$(git -C "$m" rev-parse HEAD)" = "$head" ]'

git clone -q "file://$comp" "$m/sources/zlib"; git -C "$m/sources/zlib" checkout -q "$v1"
cp "$m/versions.lock" "$t/lock.before"
run "$m/scripts/pins.sh" set zlib no-such-ref --url "file://$t/other"
ok "a failed set names the component" '[ $status != 0 ] && has "pins.sh: zlib:"'
ok "... and keeps the origin, checkout and lock" '[ "$(git -C "$m/sources/zlib" remote get-url origin)" = "file://$comp" ] && [ "$(git -C "$m/sources/zlib" rev-parse HEAD)" = "$v1" ] && cmp "$t/lock.before" "$m/versions.lock"'
run "$m/scripts/pins.sh" set zlib v9 --url
ok "an option without a value is an error" '[ $status != 0 ] && has "--url needs a value"'
chmod 644 "$m/versions.lock"
run env GIT_ALLOW_PROTOCOL=file "$m/scripts/pins.sh" set zlib v9 --url "file://$comp"
ok "set without a version label uses the ref" '[ $status = 0 ] && grep -qE "^zlib +git +v9 +$v9 " "$m/versions.lock"'
ok "set keeps the lock's mode" '[ "$(stat -c %a "$m/versions.lock")" = 644 ]'

m=$(clone); : > "$m/versions.lock"
run "$m/scripts/pins.sh" check
ok "an empty lock is an error" '[ $status != 0 ] && has "no components"'
printf '# x\nzlib git v1 %s\n' "$v1" > "$m/versions.lock"
run "$m/scripts/pins.sh" sync
ok "a short line is an error that names it" '[ $status != 0 ] && has "line 2 (zlib)"'
printf '# x\r\n' > "$m/versions.lock"
run "$m/scripts/pins.sh" check
ok "CRLF is an error that names the line" '[ $status != 0 ] && has "line 1" && has CRLF'

echo "== check-prefix.sh"
mkdir -p "$t/empty"
run "$ROOT/scripts/check-prefix.sh" "$t/empty" "$t/r.txt"
ok "an empty prefix fails" '[ $status = 1 ] && has "no ELF file" && has "MISSING bin/melt"'
run "$ROOT/scripts/check-prefix.sh"
ok "no argument gives the usage" '[ $status = 1 ] && has usage:'

# A small made-up prefix, so that these run without a build.
fake=$t/fake; mkdir -p "$fake/bin" "$fake/lib/mlt-7" "$fake/share/movit" "$t/stub"
for f in ffmpeg ffprobe; do printf '#!/bin/sh\n' > "$fake/bin/$f"; done
printf '#!/bin/sh\n' > "$fake/bin/melt"; chmod +x "$fake"/bin/*
cp "$(type -P true)" "$fake/bin/elf"
touch "$fake/lib/libmovit.so" "$fake/share/movit/a.frag"
for m in avformat core movit normalize qt6 rnnoise rubberband xine xml; do
  touch "$fake/lib/mlt-7/libmlt$m.so"; mkdir -p "$fake/share/mlt-7/$m"; touch "$fake/share/mlt-7/$m/x"
done
mkdir -p "$fake/share/mlt-7/profiles"; touch "$fake/share/mlt-7/profiles/x"
# The programs of the host stand in for the prefix's: its libraries are not in the fake prefix, so ignore STRAY lines.
run "$ROOT/scripts/check-prefix.sh" "$fake" "$t/r.txt"
ok "a complete prefix has nothing missing or broken" '! has MISSING && ! has BROKEN'
printf '#!/bin/sh\necho "mlt_repository_init: failed to dlopen x" >&2\n' > "$fake/bin/melt"
run "$ROOT/scripts/check-prefix.sh" "$fake" "$t/r.txt"
ok "a module melt cannot load fails" '[ $status = 1 ] && has "BROKEN MLT module"'
printf '#!/bin/sh\nexit 1\n' > "$t/stub/readelf"; chmod +x "$t/stub/readelf"
run env PATH="$t/stub:$PATH" "$ROOT/scripts/check-prefix.sh" "$fake" "$t/r.txt"
ok "a failing readelf fails" '[ $status = 1 ] && has "readelf cannot read"'
# readelf that writes its output slowly: a reader that stops at the Type line would make it fail.
cat > "$t/stub/readelf" <<STUB
#!/usr/bin/env bash
$(command -v readelf) "\$@" | while IFS= read -r line; do echo "\$line" || exit 1; [[ \$line != *Type:* ]] || sleep 0.3; done
STUB
run env PATH="$t/stub:$PATH" "$ROOT/scripts/check-prefix.sh" "$fake" "$t/r.txt"
ok "a slow readelf skips no file" 'has "check: 1 ELF files"'

if [ -x "$PREFIX/bin/melt" ]; then
  cp -a "$PREFIX" "$t/pre fix"
  run "$ROOT/scripts/check-prefix.sh" "$t/pre fix" "$t/r.txt"
  ok "a built prefix at a path with a space passes" '[ $status = 0 ]'
  echo junk > "$t/pre fix/lib/mlt-7/libmltmovit.so"
  run "$ROOT/scripts/check-prefix.sh" "$t/pre fix" "$t/r.txt"
  ok "a broken module in it fails" '[ $status = 1 ] && has "libmltmovit.so"'
else
  echo "skip  no built prefix at $PREFIX: the tests of a real prefix"
fi

echo "== build.sh"
# The pins, the container and the prefix check are stubs: nothing is fetched or built.
m=$(clone)
printf '#!/bin/sh\necho "$@" >> "%s/pins.log"\n' "$t" > "$m/scripts/pins.sh"
printf '#!/bin/sh\n' > "$m/scripts/check-prefix.sh"
cat > "$t/stub/podman" <<STUB
#!/bin/sh
case \$1 in run) echo "melty test" > "$m/out/prefix/VERSION" ;; esac
STUB
chmod +x "$t/stub/podman"
build() { run env PATH="$t/stub:$PATH" "$m/build.sh" "$@"; }
refused() { # description message arguments...
  local what=$1 msg=$2; shift 2
  : > "$t/pins.log"; build "$@"
  ok "$what" "[ \$status = 1 ] && has $(printf %q "$msg") && [ ! -s $t/pins.log ]"
}
refused "--target without a value" "--target needs a value" --target
refused "--jobs without a value" "--jobs needs a value" --jobs
refused "--jobs abc" "positive whole number" --jobs abc
refused "--jobs 0" "positive whole number" --jobs 0
refused "an unknown target" "unknown --target" --target nosuch
refused "two targets in one" "unknown --target" --target "mlt qtbase"
refused "--clean with --target" "--clean wipes" --clean --target mlt
build --target mlt --jobs 2
ok "a known target builds" '[ $status = 0 ] && has "built target mlt"'

if command -v zstd >/dev/null; then
  mkdir -p "$m/sources/_tarballs"; echo x > "$m/sources/_tarballs/a b.tar"; echo y > "$m/é ünï.txt"
  git -C "$m" add -- 'é ünï.txt' && git -C "$m" commit -qm name
  build
  list=$(zstd -dc "$m"/dist/*-source.tar.zst | tar -t --quoting-style=literal)
  ok "the source tarball takes any file name" '[ $status = 0 ] && [[ $list == *"é ünï.txt"* && $list == *"_tarballs/a b.tar"* ]]'
  mkdir -p "$m/sources/gone"; git -C "$m" update-index --add --cacheinfo "160000,$v1,sources/gone"
  build
  ok "a submodule that is not checked out stops the source tarball" '[ $status = 1 ] && has "sources/gone is not checked out"'
else
  echo "skip  no zstd: the tests of the source tarball"
fi

echo "== validation scripts"
for s in rbpitch.sh sound-cuts.sh autoclose.sh; do
  run bash "$ROOT/validate/$s"
  ok "$s without arguments gives the usage" '[ $status != 0 ] && has usage: && ! has unbound'
done
if python3 -c 'import numpy' 2>/dev/null; then
  for s in hlg.py layers.py lut3d.py pictures.py sound-start.py; do
    run python3 "$ROOT/validate/$s"
    ok "$s without arguments gives the usage" '[ $status = 1 ] && has usage: && ! has Traceback'
  done
else
  echo "skip  no numpy: the validation scripts in Python"
fi
ff=$PREFIX/bin/ffmpeg fp=$PREFIX/bin/ffprobe
[ -x "$ff" ] || { ff=$(command -v ffmpeg) fp=$(command -v ffprobe); }
if [ -n "$ff" ] && [ -n "$fp" ]; then
  src=(-f lavfi -i 'color=c=0xc83c3c:s=320x180:r=30:d=1,format=yuv420p10le')
  "$ff" -v error "${src[@]}" -f lavfi -i sine=d=1 -c:v ffv1 -c:a pcm_s16le "$t/a.mkv"
  "$ff" -v error -i "$t/a.mkv" -c copy -an "$t/mute.mkv"
  "$ff" -v error -i "$t/a.mkv" -vf "geq=lum='p(X,Y)':cb='p(X,Y)':cr='p(X,Y)+10'" -c:v ffv1 -c:a copy "$t/red.mkv"
  "$ff" -v error -i "$t/a.mkv" -frames:v 10 -c:v ffv1 -c:a copy "$t/short.mkv"
  export FFMPEG=$ff FFPROBE=$fp
  cmpr() { run "$ROOT/validate/compare.sh" "$t/a.mkv" "$t/$1.mkv"; }
  cmpr a; ok "compare.sh: the same file is 0" '[ $status = 0 ]'
  cmpr red; ok "compare.sh: changed frames are 1" '[ $status = 1 ] && has DIFFERENT'
  cmpr short; ok "compare.sh: a shorter file is 1" '[ $status = 1 ]'
  cmpr mute; ok "compare.sh: no sound is said and is 1" '[ $status = 1 ] && has "no audio track" && ! has "Invalid argument"'
  reds() { run "$ROOT/validate/reds.sh" "$t/a.mkv" "$t/$1.mkv" "${2:-1}"; }
  reds a; ok "reds.sh: PASS is 0" '[ $status = 0 ] && has PASS'
  reds red; ok "reds.sh: FAIL is 1" '[ $status = 1 ] && has FAIL'
  reds short 5; ok "reds.sh: different lengths are 1 and counted" '[ $status = 1 ] && has "(6 vs 2)" && ! has PASS'
else
  echo "skip  no ffmpeg: compare.sh and reds.sh"
fi

[ $failed = 0 ] && echo "all tests passed" || echo "some tests FAILED"
exit $failed

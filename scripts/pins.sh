#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Keep the submodules in sources/ and the tarballs in sources/_tarballs/ in step with versions.lock.
#
#   scripts/pins.sh sync              add missing submodules, move every submodule to its pinned commit (shallow),
#                                     download and sha256-check every tarball
#   scripts/pins.sh check             fail if a submodule (checkout or gitlink) or a tarball differs from the lock
#   scripts/pins.sh set NAME REF [VERSION] [--url URL] [--branch BRANCH]
#                                     move NAME to REF (tag, branch, or full commit) and rewrite its lock line;
#                                     VERSION defaults to REF (or `git describe`). For a tarball, REF is the URL and
#                                     the sha256 is computed from the download.
#   scripts/pins.sh report            one line per component: name version pin (for VERSION / the build report)
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
LOCK=$ROOT/versions.lock
TARDIR=$ROOT/sources/_tarballs
cd "$ROOT"

rows() { grep -vE '^\s*(#|$)' "$LOCK"; }
row() { rows | awk -v n="$1" '$1==n' ; }
die() { echo "pins.sh: $*" >&2; exit 1; }

check_lock() {
  local err
  [ -f "$LOCK" ] || die "versions.lock is missing"
  err=$(awk '
    /\r/ {e = "line " NR " has Windows (CRLF) line endings; save versions.lock with LF endings"; exit}
    /^[ \t]*(#|$)/ {next}
    NF < 5 || NF > 6 {e = "line " NR " (" $1 ") has " NF " columns; want name kind version pin url [branch]"; exit}
    {n++}
    END {if (e == "" && !n) e = "it lists no components"; print e}' "$LOCK")
  [ -z "$err" ] || die "versions.lock: $err"
}

sync_git() { # name pin url branch
  local name=$1 pin=$2 url=$3 branch=${4:-} path=sources/$1
  if ! git config -f .gitmodules --get "submodule.$path.url" >/dev/null 2>&1; then
    echo "== add $name ($url)"
    git submodule add --depth 1 --name "$path" "$url" "$path"
    git config -f .gitmodules "submodule.$path.shallow" true
  fi
  git config -f .gitmodules "submodule.$path.url" "$url"
  if [ -n "$branch" ]; then git config -f .gitmodules "submodule.$path.branch" "$branch"
  else git config -f .gitmodules --unset "submodule.$path.branch" 2>/dev/null || true; fi
  git submodule sync -q -- "$path"
  [ -e "$path/.git" ] || git submodule update --init --depth 1 -- "$path" 2>/dev/null || true
  [ -e "$path/.git" ] || die "$path: cannot initialise"
  if [ "$(git -C "$path" rev-parse HEAD 2>/dev/null)" != "$pin" ]; then
    echo "== $name -> $pin"
    git -C "$path" cat-file -e "$pin^{commit}" 2>/dev/null || git -C "$path" fetch -q --depth 1 origin "$pin"
    git -C "$path" -c advice.detachedHead=false checkout -q --detach "$pin"
  fi
  # Nested submodules (e.g. zimg's googletest): at the commits the pinned commit records, shallow.
  if [ -f "$path/.gitmodules" ]; then
    git -C "$path" submodule update --init --recursive --depth 1 -q 2>/dev/null \
      || git -C "$path" submodule update --init --recursive -q
  fi
  git add .gitmodules "$path"
}

sync_tarball() { # name sha url
  local name=$1 sha=$2 url=$3 f
  f=$TARDIR/$(basename "$url")
  mkdir -p "$TARDIR"
  if [ ! -f "$f" ] || [ "$(sha256sum "$f" | cut -d' ' -f1)" != "$sha" ]; then
    echo "== fetch $name ($url)"
    curl -fL --retry 3 -o "$f.part" "$url"
    mv "$f.part" "$f"
  fi
  [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$sha" ] || die "$name: sha256 mismatch for $f (want $sha)"
}

cmd_sync() {
  while read -r name kind version pin url branch; do
    case $kind in
      git) sync_git "$name" "$pin" "$url" "$branch" ;;
      tarball) sync_tarball "$name" "$pin" "$url" ;;
      *) die "$name: unknown kind $kind" ;;
    esac
  done < <(rows)
  cmd_check
}

cmd_check() {
  local bad=0 head link f
  while read -r name kind version pin url branch; do
    if [ "$kind" = git ]; then
      head=$(git -C "sources/$name" rev-parse HEAD 2>/dev/null || echo missing)
      link=$(git ls-files -s "sources/$name" | awk '{print $2}')
      [ "$head" = "$pin" ] || { echo "MISMATCH $name: checkout $head, lock $pin" >&2; bad=1; }
      [ "$link" = "$pin" ] || { echo "MISMATCH $name: gitlink ${link:-none}, lock $pin (git add sources/$name)" >&2; bad=1; }
    else
      f=$TARDIR/$(basename "$url")
      [ -f "$f" ] && [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$pin" ] || { echo "MISMATCH $name: $f missing or wrong sha256" >&2; bad=1; }
    fi
  done < <(rows)
  [ $bad = 0 ] && echo "pins: all $(rows | wc -l) components match versions.lock"
  return $bad
}

cmd_report() { rows | awk '{printf "%-18s %-26s %s\n", $1, $3, $4}'; }

rewrite() { # name kind version pin url branch
  local tmp; tmp=$(mktemp)
  awk -v n="$1" -v line="$(printf '%-18s %-8s %-20s %s  %s%s' "$1" "$2" "$3" "$4" "$5" "${6:+  $6}")" \
    '($1==n && $0 !~ /^\s*#/) {print line; next} {print}' "$LOCK" > "$tmp"
  chmod --reference="$LOCK" "$tmp"
  mv "$tmp" "$LOCK"
}

# A failed `set` puts the submodule's origin and checkout (and .gitmodules) back.
undo_set() {
  if [ -n "$synced" ]; then (sync_git "$name" "$oldpin" "$ourl" "$obranch") >/dev/null 2>&1 || true; fi
  git -C "$path" remote set-url origin "$oldorigin" || true
  git -C "$path" -c advice.detachedHead=false checkout -q --detach "$oldhead" || true
}

cmd_set() {
  # Not local: undo_set reads them when the script exits.
  name=$1 ref=$2
  local version="" url="" branch="" kind pin old
  shift 2
  [[ $name != --* && $ref != --* ]] || die "usage: set NAME REF [VERSION] [--url URL] [--branch B]"
  if [ $# -gt 0 ] && [[ $1 != --* ]]; then version=$1; shift; fi
  while [ $# -gt 0 ]; do
    case $1 in
      --url|--branch) [ -n "${2:-}" ] && [[ $2 != --* ]] || die "$1 needs a value" ;;
      *) die "bad arg $1" ;;
    esac
    if [ "$1" = --url ]; then url=$2; else branch=$2; fi
    shift 2
  done
  old=$(row "$name"); [ -n "$old" ] || die "$name is not in versions.lock (add a line first)"
  read -r _ kind _ oldpin ourl obranch <<<"$old"
  url=${url:-$ourl}; branch=${branch:-$obranch}
  if [ "$kind" = tarball ]; then
    url=$ref; mkdir -p "$TARDIR"
    curl -fL --retry 3 -o "$TARDIR/$(basename "$url")" "$url" || die "$name: cannot download $url"
    pin=$(sha256sum "$TARDIR/$(basename "$url")" | cut -d' ' -f1)
    rewrite "$name" tarball "${version:-$(basename "$url")}" "$pin" "$url"
  else
    path=sources/$name
    # In a folder that is not checked out, git would act on melty's own repository.
    [ -e "$path/.git" ] && [ "$(git -C "$path" rev-parse --show-toplevel)" = "$(cd "$path" && pwd -P)" ] \
      || die "$name: $path is not checked out; run scripts/pins.sh sync first"
    oldorigin=$(git -C "$path" remote get-url origin) oldhead=$(git -C "$path" rev-parse HEAD) synced=""
    trap undo_set EXIT
    git -C "$path" remote set-url origin "$url"
    if [[ $ref =~ ^[0-9a-f]{40}$ ]]; then
      git -C "$path" fetch -q --depth 1 origin "$ref" || die "$name: cannot fetch $ref from $url"
      pin=$ref
    else
      git -C "$path" fetch -q --depth 1 origin "+refs/tags/$ref:refs/tags/$ref" 2>/dev/null \
        || git -C "$path" fetch -q --depth 1 origin "$ref" || die "$name: cannot fetch $ref from $url"
      pin=$(git -C "$path" rev-parse "FETCH_HEAD^{commit}")
    fi
    git -C "$path" -c advice.detachedHead=false checkout -q --detach "$pin" || die "$name: cannot check out $pin in $path"
    version=${version:-$ref}; [[ $version =~ ^[0-9a-f]{40}$ ]] && version=${version:0:10}
    # The lock is written last, so a failure before that leaves it as it was.
    synced=1
    sync_git "$name" "$pin" "$url" "$branch"
    rewrite "$name" git "$version" "$pin" "$url" "$branch"
    trap - EXIT
  fi
  echo "$name -> $(row "$name")"
  echo "now: git commit versions.lock .gitmodules sources/$name"
}

case ${1:-} in sync|check|report|set) check_lock ;; esac
case ${1:-} in
  sync) cmd_sync ;;
  check) cmd_check ;;
  report) cmd_report ;;
  set) shift; [ $# -ge 2 ] || die "usage: set NAME REF [VERSION] [--url URL] [--branch B]"; cmd_set "$@" ;;
  *) sed -n '3,14p' "$0"; exit 1 ;;
esac

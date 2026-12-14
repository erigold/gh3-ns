#!/bin/sh
# Launch the portable Game Builder with its pinned Python on macOS ARM64.
set -eu

if [ "$(/usr/bin/uname -s)-$(/usr/bin/uname -m)" != Darwin-arm64 ]; then
    printf '%s\n' 'The bootstrap launcher currently supports macOS ARM64.' >&2
    exit 1
fi

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
catalog="$script_dir/../config/game-builder-dependencies.json"
field() {
    /usr/bin/plutil -extract "profiles.darwin-arm64.archives.python.$1" raw -o - "$catalog"
}

builder_home=${GH3_BUILDER_HOME:-"$HOME/Library/Caches/GH3GameBuilder"}
digest=$(field sha256)
bytes=$(field size)
url=$(field url)
archive="$builder_home/archives/$digest"
/bin/mkdir -p "$builder_home/archives"
temporary_root=${TMPDIR:-/tmp}
stage=$(/usr/bin/mktemp -d "${temporary_root%/}/gh3-bootstrap.XXXXXXXX")
partial=''
cleanup() {
    status=$?
    trap - EXIT
    if [ -n "$partial" ]; then
        /bin/rm -f "$partial" || printf 'Temporary download retained at %s\n' "$partial" >&2
    fi
    /bin/rm -rf "$stage" || printf 'Temporary Python retained at %s\n' "$stage" >&2
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
verified() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(/usr/bin/stat -f '%z' "$1")" = "$bytes" ] &&
        [ "$(/usr/bin/shasum -a 256 < "$1")" = "$digest  -" ]
}

if ! verified "$archive"; then
    for arg in "$@"; do
        if [ "$arg" = '--offline' ]; then
            printf '%s\n' 'The pinned Python archive is missing or corrupt in the offline cache.' >&2
            exit 1
        fi
        [ "$arg" != '--' ] || break
    done
    partial=$(/usr/bin/mktemp "$builder_home/archives/.bootstrap-download.XXXXXXXX")
    /usr/bin/curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --max-time 180 --retry 2 --output "$partial" "$url"
    if ! verified "$partial"; then
        printf '%s\n' 'Pinned Python archive failed the size or SHA-256 check.' >&2
        exit 1
    fi
    /bin/mv -f "$partial" "$archive"
    partial=''
fi

/usr/bin/tar -xf "$archive" -C "$stage"
unset PYTHONPATH PYTHONHOME
PYTHONDONTWRITEBYTECODE=1 GH3_BUILDER_HOME="$builder_home" \
    "$stage/$(field executable)" "$script_dir/game_builder_env.py" "$@"

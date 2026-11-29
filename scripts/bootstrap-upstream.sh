#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
work="$root/work"
mkdir -p "$work"

clone_or_update() {
  local url="$1"
  local target="$2"
  if [[ -d "$target/.git" ]]; then
    git -C "$target" fetch --depth=1 origin
    git -C "$target" reset --hard FETCH_HEAD
    git -C "$target" submodule update --init --recursive
  else
    git clone --depth=1 --recurse-submodules "$url" "$target"
  fi
}

clone_or_update https://github.com/rime/librime.git "$work/librime"
clone_or_update https://github.com/rime/weasel.git "$work/weasel"
clone_or_update https://github.com/rime/squirrel.git "$work/squirrel"

git -C "$work/weasel" apply "$root/platform/patches/weasel.patch"
git -C "$work/squirrel" apply "$root/platform/patches/squirrel.patch"
echo "Upstream sources bootstrapped and SKT-IME platform patches applied."

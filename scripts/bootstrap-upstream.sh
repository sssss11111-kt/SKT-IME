#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
work="$root/work"
mkdir -p "$work"


# Keep the Windows patch set on a reproducible upstream pair. Existing macOS
# callers still use the three-platform bootstrap below.
checkout_pin() {
  local url="$1" target="$2" revision="$3"
  if [[ ! -d "$target/.git" ]]; then
    git init "$target"
    git -C "$target" remote add origin "$url"
  fi
  if ! git -C "$target" cat-file -e "$revision^{commit}" 2>/dev/null; then
    git -C "$target" fetch --depth=1 origin "$revision"
  fi
  if [[ "$(git -C "$target" rev-parse --verify HEAD 2>/dev/null || true)" != "$revision" ]]; then
    git -C "$target" checkout --detach "$revision"
  fi
  git -C "$target" submodule update --init --recursive
}

if [[ "${1:-}" == "--windows" ]]; then
  checkout_pin https://github.com/rime/librime.git "$work/librime" ecc42fd551a640ec4c82d0eb2d7ec60d542a87d6
  checkout_pin https://github.com/rime/weasel.git "$work/weasel" 78ca35b4d2bacd8066ac4379b8ba5b2182b5ada7
  weasel_patch="$root/platform/patches/weasel.patch"
  if ! git -C "$work/weasel" apply --reverse --check "$weasel_patch" 2>/dev/null; then
    if git -C "$work/weasel" apply --check "$weasel_patch" 2>/dev/null; then
      git -C "$work/weasel" apply "$weasel_patch"
    else
      # Migrate the exact audited patch only. Keep other Weasel edits intact.
      local_old_patch=$(mktemp)
      trap 'rm -f "$local_old_patch"' EXIT
      old_revision=a770c0ae0fad13d9f79c166c6902593798de67e5
      if ! git -C "$root" show "$old_revision:platform/patches/weasel.patch" >"$local_old_patch" 2>/dev/null ||
         ! git -C "$work/weasel" apply --reverse --check "$local_old_patch" 2>/dev/null; then
        echo "Weasel contains local changes. Move the checkout aside or reconcile them before applying the Windows patch." >&2
        exit 1
      fi
      git -C "$work/weasel" apply --reverse "$local_old_patch"
      if ! git -C "$work/weasel" apply "$weasel_patch"; then
        git -C "$work/weasel" apply "$local_old_patch"
        exit 1
      fi
    fi
  fi
  echo "Windows upstream sources and Weasel patch ready."
  exit 0
fi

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

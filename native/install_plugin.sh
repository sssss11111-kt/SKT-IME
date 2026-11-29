#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
librime_root="${1:?usage: install_plugin.sh <librime-root> [plugin-dir]}"
plugin_dir="${2:-$librime_root/build/lib/rime-plugins}"

mkdir -p "$plugin_dir"
clang++ -std=c++17 -dynamiclib -fPIC \
  -I "$root/native" \
  -I "$librime_root/build/src" \
  -I "$librime_root/src" \
  -I "$librime_root/include" \
  -I /opt/homebrew/include \
  "$root/native/skt_personal_filter.cc" \
  -L "$librime_root/build/lib" \
  -Wl,-rpath,@loader_path/.. \
  -lrime \
  -o "$plugin_dir/librime-skt_ime.dylib"

echo "installed $plugin_dir/librime-skt_ime.dylib"

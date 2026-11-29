#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
librime="$root/work/librime"

command -v cmake >/dev/null || { echo "cmake is required" >&2; exit 1; }
test -d "$librime" || { echo "librime checkout is missing" >&2; exit 1; }

if [[ ! -f "$librime/deps/yaml-cpp/CMakeLists.txt" ]]; then
  git -C "$librime" submodule update --init --recursive
fi

make -C "$librime" deps
cmake "$librime" -B "$librime/build" \
  -DCMAKE_INSTALL_PREFIX="$librime/dist" \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_MERGED_PLUGINS=OFF \
  -DENABLE_EXTERNAL_PLUGINS=ON \
  -DBoost_ROOT="${BOOST_ROOT:-/opt/homebrew/opt/boost}"
cmake --build "$librime/build"
ctest --test-dir "$librime/build" --output-on-failure
"$root/native/install_plugin.sh" "$librime"

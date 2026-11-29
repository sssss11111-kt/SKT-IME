#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

python3 -m unittest discover -s tests -v
python3.11 -m py_compile skt_ime/*.py apps/control_center/main.py

if [[ -d work/librime/build && -f work/librime/build/lib/librime.dylib ]]; then
  native_build="$(mktemp -d /tmp/skt-native-verify.XXXXXX)"
  cmake -S native -B "$native_build" \
    -DLIBRIME_SOURCE_DIR="$root/work/librime" \
    -DLIBRIME_BUILD_DIR="$root/work/librime/build" \
    -DCMAKE_BUILD_TYPE=Release
  cmake --build "$native_build" --config Release
  clang++ -std=c++17 native/tests/filter_smoke.cc \
    -I work/librime/build/src -I work/librime/src \
    -I work/librime/include -I /opt/homebrew/include \
    -L work/librime/build/lib \
    -Wl,-rpath,"$root/work/librime/build/lib" -lrime \
    -o "$native_build/filter_smoke"
  "$native_build/filter_smoke" >/dev/null
  ./scripts/schema-smoke-macos.sh >/dev/null
fi

if command -v swiftc >/dev/null && [[ -f work/squirrel/Squirrel.xcodeproj/project.pbxproj ]]; then
  swiftc -parse work/squirrel/sources/SKTCommitEventBridge.swift \
    work/squirrel/sources/SquirrelInputController.swift
  plutil -lint work/squirrel/Squirrel.xcodeproj/project.pbxproj
fi

echo "SKT-IME local verification passed"

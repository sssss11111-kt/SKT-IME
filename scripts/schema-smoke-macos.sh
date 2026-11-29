#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
data_dir="$(mktemp -d /tmp/skt-schema-data.XXXXXX)"
user_dir="$(mktemp -d /tmp/skt-schema-user.XXXXXX)"
binary="$(mktemp /tmp/skt-schema-smoke.XXXXXX)"
cp "$root"/work/librime/data/minimal/* "$data_dir/"
python3 - "$data_dir/luna_pinyin.schema.yaml" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
path.write_text(text.replace("    - uniquifier\n", "    - uniquifier\n    - skt_personal_filter\n"), encoding="utf-8")
PY
clang++ -std=c++17 "$root/native/tests/schema_smoke.cc" \
  -I "$root/work/librime/src" -I "$root/work/librime/build/src" \
  -I "$root/work/librime/include" -I /opt/homebrew/include \
  -L "$root/work/librime/build/lib" \
  -Wl,-rpath,"$root/work/librime/build/lib" -lrime \
  -o "$binary"
printf '哪里\t哪里\t10\n' >/tmp/skt-prefs.tsv
SKT_IME_PREFS_SNAPSHOT=/tmp/skt-prefs.tsv "$binary" "$data_dir" "$user_dir" \
  "$root/work/librime/build/lib/rime-plugins/librime-skt_ime.dylib"

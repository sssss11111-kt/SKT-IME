# librime native integration boundary

`skt_personal_filter.h` defines the Phase 1 C++ boundary for candidate ranking.
The filter receives a librime `Translation` and a read-only score provider.
The provider is intentionally abstract so the Windows and macOS frontends can
share the same scoring contract while the local Python service owns SQLite.

This file is not enabled in an upstream schema yet. It must be compiled against
the pinned librime headers and tested with a mock Translation before activation.

## Local syntax check

The check requires the generated librime `build_config.h` and Boost headers.
After initializing librime submodules and installing Homebrew CMake and Boost,
the direct syntax check passes on macOS.

When dependencies are present, the intended check is:

```bash
clang++ -std=c++17 -fsyntax-only \
  -I native -I <librime>/build/src -I <librime>/src \
  native/skt_personal_filter.cc
```

The current macOS spike builds a loadable plugin with:

```bash
clang++ -std=c++17 -dynamiclib -fPIC \
  -I native -I <librime>/build/src -I <librime>/src \
  -I <librime>/include -I /opt/homebrew/include \
  native/skt_personal_filter.cc -L <librime>/build/lib \
  -Wl,-rpath,@loader_path -lrime \
  -o <librime>/build/lib/librime-skt_ime.dylib
```

The resulting dylib loads successfully with macOS `ctypes`. The score provider
is currently a quality-preserving default provider. SQLite-backed provider
state and schema activation remain separate integration tasks.

The native target can also be built with CMake. Pass the librime source and
build directories through `LIBRIME_SOURCE_DIR` and `LIBRIME_BUILD_DIR`. The
Windows build script uses this target and copies the resulting plugin into
`rime-plugins` after the librime build.

The native smoke test also verifies a real candidate reorder. With a snapshot
containing a high count for `哪里` after the context `哪里`, the first result
changes from the baseline `那里` to `哪里`.

Build and run it from the project root with:

```bash
clang++ -std=c++17 native/tests/filter_smoke.cc \
  -I work/librime/build/src -I work/librime/src -I work/librime/include \
  -I /opt/homebrew/include -L work/librime/build/lib \
  -Wl,-rpath,"$PWD/work/librime/build/lib" -lrime -o /tmp/skt_filter_smoke
/tmp/skt_filter_smoke
```

The schema session smoke test uses the minimal `luna_pinyin` data, injects the
SKT-IME filter into the schema and runs a real Rime API session:

```bash
./scripts/schema-smoke-macos.sh
```

## Schema activation

Copy `skt_ime.schema.yaml` into the user schema patch directory and deploy the
selected Rime schema after installing the plugin. The patch adds
`skt_personal_filter` to `engine/filters`. The plugin file must be placed in the
`rime-plugins` directory visible to the librime runtime.

The patch also forces ASCII `[` and `]` in both shape modes and binds the
Windows `Alt` key to the Rime `full_shape` option. Windows acceptance testing
must confirm that no shell shortcut consumes the key event first.

# librime native integration boundary

`skt_personal_filter.h` defines the Phase 1 C++ boundary for candidate ranking.
The filter receives a librime `Translation` and a read-only score provider.
The provider is intentionally abstract so the Windows and macOS frontends can
share the same scoring contract while the local Python service owns SQLite.

Compile it against the pinned librime headers. The module registers the
`skt_personal_filter` and `skt_ime_keys` schema components.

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

The native filter reads the preference snapshot exported by the local service.
By default it looks for `skt_ime_preferences.tsv` in the active Rime user data
directory. Set `SKT_IME_PREFS_SNAPSHOT` to use a different path. An updated
snapshot applies to new candidate lists without restarting the input method.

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

For Luna Pinyin, install `skt_ime.schema.yaml` as
`luna_pinyin.custom.yaml` in the Rime user data directory. If the user already
has that file, merge the patch entries into it. Copy
`skt_ime_luna_pinyin.dict.yaml` into the same directory and let SKT-IME export
`skt_ime_personal.dict.yaml` there before deploying the schema. Redeploy after
the personal dictionary changes to compile the updated terms.

Install the plugin in the librime runtime's `rime-plugins` directory. The
patch makes both brackets ASCII in every input mode and toggles half/full
width when Alt is pressed and released by itself. Alt shortcuts continue
through the usual key processing path.

The Windows regression probe in `tests/windows_schema_smoke.cc` uses the real
engine and plugin loader. It takes the shared and user data directories. The
user fixture needs the Luna Pinyin patch, both dictionary files, and the
synthetic personal phrase `測試私詞藍鯨` with code `ni hao`. Use a fresh user
directory so the probe can create and remove its own preference snapshot.

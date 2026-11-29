# Platform build status

## macOS

The shared librime core, dependencies, official tests and SKT-IME plugin have
been built on macOS arm64. The Squirrel source integration parses successfully,
but a complete `.app` and `.pkg` build still requires full Xcode rather than
Command Line Tools.

Use `scripts/build-macos-core.sh` for the reproducible core build.

## Windows

The Weasel source integration is present in the working checkout and uses the
same C ABI commit event function. A Windows build requires Windows 11, Visual
Studio 2022 or LLVM, Windows SDK, CMake and Boost. It must be run on Windows
before the Windows installer is called verified.

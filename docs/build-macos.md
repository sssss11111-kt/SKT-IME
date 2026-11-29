# macOS 构建说明

## 环境

- macOS 14 或更高版本
- Xcode、Command Line Tools
- Homebrew CMake 和 Boost
- Python 3.11、PySide6、keyring

## 构建共享核心

```bash
brew install cmake boost
git submodule update --init --recursive
./scripts/build-macos-core.sh
```

脚本会构建 librime、运行官方测试、编译 `librime-skt_ime.dylib` 并放入
`work/librime/build/lib/rime-plugins`。

## 验证 native Filter

```bash
clang++ -std=c++17 native/tests/filter_smoke.cc \
  -I work/librime/build/src -I work/librime/src \
  -I work/librime/include -I /opt/homebrew/include \
  -L work/librime/build/lib \
  -Wl,-rpath,"$PWD/work/librime/build/lib" -lrime \
  -o /tmp/skt_filter_smoke
/tmp/skt_filter_smoke
```

## 构建 Squirrel

在完整 Xcode 环境中打开 `work/squirrel/Squirrel.xcodeproj`，确认
`SKTCommitEventBridge.swift` 和 `librime-skt_ime.dylib` 已加入目标，构建
Squirrel.app 后再执行签名、安装和 Input Method 测试。

## 运行本地服务

```bash
python3 -m skt_ime.service --db "$HOME/Library/Application Support/SKT-IME/skt-ime.db" \
  --sync "$HOME/Documents/personal-ime-sync" \
  --rime-dict "$HOME/Library/Rime/skt_ime_personal.dict.yaml" \
  --prefs-snapshot "$HOME/Library/Rime/skt_ime_preferences.tsv"
```

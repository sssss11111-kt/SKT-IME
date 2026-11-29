# Windows 构建说明

## 环境

- Windows 11
- Visual Studio 2022 C++ 桌面开发，或 LLVM/Clang
- Windows SDK、CMake、Boost
- Python 3.11、PySide6、keyring

## 构建共享核心和插件

在 PowerShell 中执行：

```powershell
git submodule update --init --recursive
pwsh -File scripts/build-windows-core.ps1
```

脚本会构建 librime、运行官方测试、构建 `native` CMake 目标，并将
`librime-skt_ime.dll` 复制到 librime 的 `rime-plugins` 目录。

## 构建 Weasel

打开 `work/weasel/weasel.sln`，选择 `Release` 和目标架构，构建 WeaselTSF
及其安装项目。确认 `SKTCommitEventHttp.cpp` 已编译并链接 `winhttp.lib`。
安装后验证 TSF 注册、候选选择、翻页、提交事件和本地学习服务连接。

## 运行本地服务

```powershell
python -m skt_ime.service `
  --db "$env:LOCALAPPDATA\SKT-IME\skt-ime.db" `
  --sync "$env:USERPROFILE\Documents\personal-ime-sync" `
  --rime-dict "$env:APPDATA\Rime\skt_ime_personal.dict.yaml" `
  --prefs-snapshot "$env:APPDATA\Rime\skt_ime_preferences.tsv"
```

# Windows 构建说明

## 环境

- Windows 11、Visual Studio 2022 C++ 桌面开发和 Windows SDK。
- CMake 3.25 或更新、Git for Windows、Boost 1.83 或更新的源码分发包。
- Python 3.11、PySide6、keyring。
- 构建安装包还需要 NSIS，并用 Boost.Build 预编译 Win32 和 x64 的 Serialization 与 Thread 静态库。

## 构建 librime 和插件

在 Git Bash 中执行：

```bash
./scripts/bootstrap-upstream.sh --windows
```

然后在 PowerShell 中执行：

```powershell
$boost = 'C:\Build\boost-1.92.0'
./scripts/build-windows-core.ps1 -BoostRoot $boost -Architecture x64
./scripts/build-windows-core.ps1 -BoostRoot $boost -Architecture Win32
```

脚本从固定的 librime 检出提取源码，补齐依赖和 OpenCC 词典，运行官方测试，并将 SKT-IME DLL 写入
`rime.dll` 旁的 `rime-plugins` 目录。默认构建目录位于 `%LOCALAPPDATA%\SKT-IME`。
如果该路径含非 ASCII 字符，使用 `-BuildRoot` 指定纯 ASCII 路径。

## 构建 Weasel 安装包

在 x64 Developer PowerShell 中，从 Boost 源码目录执行：

```powershell
cmd /c bootstrap.bat
foreach ($bits in 32, 64) {
    ./b2.exe --with-serialization --with-thread toolset=msvc-14.3 address-model=$bits variant=release threading=multi link=static runtime-link=static --layout=versioned stage
}
```

在仓库根目录的 Git Bash 中准备 Rime 方案数据：

```bash
mkdir -p work/weasel-data
plum_dir="$PWD/work/weasel/plum" rime_dir="$PWD/work/weasel-data" bash work/weasel/plum/rime-install :preset
```

将两次核心构建输出的 `librime source/build root` 路径传给打包脚本：

```powershell
./scripts/build-windows-installer.ps1 -BoostRoot $boost -RimeX64 $rimeX64 -RimeWin32 $rimeWin32 -RimeData ./work/weasel-data
```

安装包输出到 `work/weasel/output/archives`。打包包括两种架构的 TSF 组件和匹配的 librime 插件，
以及朙月拼音方案补丁、简体中文默认补丁、横向候选栏补丁、合并词典和空个人词典。已有用户级 `luna_pinyin.custom.yaml` 优先，
可以将随包的补丁条目合并进去。重新部署后默认使用简体中文，候选窗使用横向选择栏，新词条进入候选。

## 运行本地服务

```powershell
python -m skt_ime.service `
  --db "$env:LOCALAPPDATA\SKT-IME\skt-ime.db" `
  --sync "$env:USERPROFILE\Documents\personal-ime-sync" `
  --rime-dict "$env:APPDATA\Rime\skt_ime_personal.dict.yaml" `
  --prefs-snapshot "$env:APPDATA\Rime\skt_ime_preferences.tsv"
```

如果 8765 已被占用，使用服务的 `--port` 参数，并给运行 TSF 的宿主应用设置相同的
`SKT_IME_LEARNING_PORT`。已启动的应用需要重新启动以读取新环境变量。

# SKT-IME 平台验收交接

## 当前 macOS 环境

已验证：

- librime 依赖、主库和官方测试。
- SKT-IME native plugin CMake 构建和动态加载。
- Filter 候选排序 smoke test。
- `luna_pinyin` 真实 schema 会话 smoke test。
- Squirrel Swift 语法和 Xcode 工程文件校验。

当前只有 Command Line Tools。完整 Squirrel.app 构建、签名、安装和输入法实测需要完整 Xcode。

## Windows 验收步骤

在 Windows 11 PowerShell 中执行：

```powershell
git submodule update --init --recursive
pwsh -File scripts/build-windows-core.ps1
```

随后打开 `work/weasel/weasel.sln`，构建 `Release` 目标，确认 WeaselTSF 包含
`SKTCommitEventHttp.cpp` 并链接 `winhttp.lib`。安装后验证 TSF 注册、中文全拼、候选选择、翻页、提交事件、本地服务转发，以及按下 Windows `Alt` 在全角/半角标点间切换。

## 真实 API 验收

在控制中心配置系统凭据后，分别测试 OpenAI 和 Qwen Responses-compatible Base URL。
确认 `/responses`、自定义 Endpoint、`/models`、`web_search` 能力配置和错误提示。

## 双设备验收

1. 在设备 A 配置同步目录并新增词条。
2. 在设备 B 合并事件，确认词条、标签、来源、学习统计和标点规则出现。
3. 在两端同时修改同一词条，确认冲突记录和本地/远端解决按钮。
4. 删除一端词条，确认另一端应用 tombstone。
5. 检查同步目录没有 API Key 或原始输入历史。

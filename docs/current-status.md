# SKT-IME 当前阶段状态

更新时间：2026-11-28

## 已验证

- SQLite 个人语料库、导入预览、重复检测、更新和删除 tombstone。
- Markdown、JSON、JSONL、CSV、TSV、TXT、基础 YAML 导入。
- Rime `dict.yaml` 生成和原子替换。
- unigram、bigram、trigram 统计和上下文评分。
- 标点映射规则。
- 同步事件追加、去重、合并、冲突记录和设备 ID 持久化。
- OpenAI Responses 请求体、异步调用、`web_search` 和 citation 解析。
- Qwen Responses endpoint 认证层可达性。
- PySide6 控制中心启动和主要页面。
- librime 依赖、主库、官方测试和 SKT-IME Filter 插件构建。
- Squirrel 提交桥 Swift 语法和 Xcode 工程文件校验。
- 同步事件携带词条版本与更新时间，较新版本可合并，同时修改会记录冲突。
- 控制中心已支持供应商 Endpoint、默认供应商、删除和本地配置测试，且会保存同步目录。
- 正式服务路径只接受 keyring 或 macOS Keychain，缺少系统凭据后端时会安全失败，测试通过显式临时存储注入凭据。
- 同步冲突查询、保留本地版本和采用远端版本的接口与控制中心入口已完成。
- 个人语料库页面已支持按词条、拼音和分类搜索，删除操作会生成同步删除事件。
- 个人语料库页面已支持编辑拼音、分类和权重，编辑结果会生成同步更新事件。
- 学习统计增量、标点规则和 AI/学习开关设置已接入同步事件，跨数据库合并测试通过。
- 控制中心支持每分钟自动同步开关和手动立即同步。
- native 插件已提供独立 CMake 目标，Windows x64、Win32 均完成插件构建及加载；macOS 构建此前已通过。
- 本地服务支持配置 Rime 个人词典和 native 偏好快照路径，导入、删除、学习提交和同步合并后会自动原子刷新。
- AI 供应商页面已支持最大输出、温度、自定义 Headers，配置测试通过异步 Responses 请求执行。
- 控制中心支持学习数据导出和标点规则 JSON 导入/导出。
- AI 采集结果只有在 Responses citation 中出现对应 URL 时才标记为网络验证，模型自行生成的 URL 会保留来源字段但保持未验证状态。
- AI 本地服务支持异步任务状态查询和取消。控制中心支持子领域、采集数量和每次请求的网页检索开关。取消后丢弃结果，已发出的请求可能继续运行。
- `/learning/commit` 支持从已确认提交文本生成学习单元，只持久化聚合统计，不持久化原文。
- Squirrel 使用 URLSession 转发已确认文本。Weasel 的 WinHTTP 队列在 Windows 实机验证了 TSF 提交、学习统计、控制字符 JSON 编码和停服时行为。
- Windows/macOS 构建说明已分别整理到 `docs/build-windows.md` 和 `docs/build-macos.md`。
- 控制中心可配置 Rime 词典和 native 偏好快照路径，并在数据变化后自动刷新。
- 本地服务新增 `/corpus` 词条查询接口，支持关键词、分类和标签筛选。
- 语料库支持保留完整字段的 JSON 批量导出，控制中心已提供导出按钮。
- 控制中心 AI 领域采集改为异步请求，完成后才展示候选预览和确认对话框。
- AI 候选预览显示来源 URL 和网络验证状态，用户确认前可检查来源。
- AI 领域采集请求期间提供取消按钮，取消后不会进入候选预览或语料库。
- AI 供应商 capabilities 配置现在控制 `web_search`、`temperature` 和 `max_output_tokens` 是否进入请求体。
- 供应商管理支持异步读取可选 `/models` 列表，列表不可用时仍可手动输入模型 ID。
- 标点规则支持停用、删除和同步 tombstone。
- 学习统计清除会写入 reset 事件并同步到其他设备。
- 同步合并后会在 `snapshots/` 生成不含 API Key 的恢复快照。
- 同步目录初始化会创建 `manifest.json`、`schema/version.json` 和 `snapshots/`，并记录设备最近出现时间。
- 新增 `scripts/verify-local.sh`，已实测通过 Python、native CMake、librime Filter smoke 和 Squirrel 工程检查。
- macOS CI 已加入真实 `luna_pinyin` schema 会话 smoke test。
- 平台验收步骤和当前环境证据已整理到 `docs/platform-handoff.md`。

## 部分验证

- `PersonalFilter` 已编译、加载并注册到 librime Registry，真实 `luna_pinyin` schema 会话和候选排序 smoke test 均已验证。
- Squirrel 源码已接入提交桥，但完整 `.app`、签名和 `.pkg` 需要完整 Xcode。
- Windows 11 上使用 Visual Studio 2022 完成 x64、Win32 构建与打包，两种架构各通过 194 项 librime 官方测试和 schema 冒烟测试。安装后已验证 TSF 配置注册、专用 Windows 编辑窗口全拼选词、Alt 全半角切换、ASCII 中括号、中文句号及异步学习转发。
- AI 供应商请求已通过本地 mock 服务验证。真实 OpenAI/Qwen 有效 API Key 调用仍需用户凭据。

## 未完成

- Windows 的跨应用输入、界面候选翻页、状态栏状态以及升级和卸载。
- macOS 安装包、日常输入及提交事件的端到端验收。
- 完整的 PySide6 视觉细化。
- 发布、签名、升级和卸载流程。

## 回归命令

```bash
python3 -m unittest discover -s tests -v
python3.11 -m py_compile apps/control_center/main.py
clang++ -std=c++17 -fsyntax-only \
  -I native -I work/librime/build/src -I work/librime/src \
  -I work/librime/include -I /opt/homebrew/include \
  native/skt_personal_filter.cc
```

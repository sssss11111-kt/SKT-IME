# SKT-IME Phase 0 可行性报告

**日期**：2026-11-27  
**结论**：架构方向可行，Phase 0 的源码和协议验证完成。双端编译和真实账号调用仍需在对应平台上补测。

## 1. 验证范围和证据

本次使用 shallow checkout 的上游仓库作为源码证据。

| 组件 | 本地源码 | 检查结果 | 状态 |
|---|---|---|---|
| librime | `work/librime`，HEAD `66a98ce` | `Filter::Apply`、`Menu::AddFilter`、`Context` notifier、`RimeApi` 候选和提交 API 存在 | 已验证 |
| Weasel | `work/weasel`，HEAD `f96ed24` | TSF 接收按键，经 IPC 交给 Rime，`EditSession` 从服务响应取 commit 并插入应用 | 已验证 |
| Squirrel | `work/squirrel`，HEAD `b7970a9` | InputMethodKit 接收按键，调用 `processKey`、`get_context`、`get_commit`、候选选择 API | 已验证 |
| Rime 个人词库 | `librime` `memory.cc`、`user_dictionary.cc` | 提交 notifier 更新 user dictionary，词库支持用户计数和删除标记 | 已验证 |
| Rime 上下文排序 | `contextual_translation.cc`、`grammar.h`、`poet.cc` | 已有 Grammar/ContextualTranslation 权重路径，可作为共享模型接入点 | 已验证 |
| macOS 构建 | `librime/README-mac.md`、Squirrel Makefile | 依赖 CMake、Boost、子模块和完整 Xcode | 流程已验证，主机未满足 |
| Windows 构建 | `librime/README-windows.md`、Weasel `build.bat` | 依赖 VS 2022 或 LLVM、CMake、Boost、Windows SDK 和 MSBuild | 流程已验证，主机无法执行 |

## 2. 本机工具链结果

本机是 macOS arm64。可用 `clang++`、Swift 6.3.3、SQLite 3.51.0 和 Command Line Tools。缺少 `cmake`、`ninja`、Python 3.11+、httpx、PySide6。`xcodebuild` 命令存在，但当前 developer directory 是 Command Line Tools，不能加载 Xcode 项目。

实测命令及结果。

```text
(cd work/librime && make test)
make: cmake: No such file or directory

(cd work/squirrel && make)
make[2]: *** No rule to make target `deps'.  Stop.

xcodebuild -project work/squirrel/Squirrel.xcodeproj -list
xcode-select: error: tool 'xcodebuild' requires Xcode
```

这证明构建说明和依赖门槛真实存在，也证明本机不能把构建成功写入验收结论。没有安装依赖是本阶段的环境限制，不是源码失败。

## 3. librime 动态排序验证

源码调用链为：

```text
ConcreteEngine::TranslateSegments
  -> Menu::AddTranslation
  -> Menu::AddFilter
  -> Filter::Apply
  -> Menu::Prepare / CreatePage
```

Filter 通过 schema 的 `engine/filters` 列表创建，组件由 ticket 关联 engine 和 namespace。Filter 可以包装 Translation 并在候选预取窗口排序。`Candidate` 暴露 text、type、range 和 quality。候选顺序由质量和 Translation 的迭代顺序共同决定。

提交调用链为：

```text
Context::Commit
  -> Context::commit_notifier
  -> Memory::OnCommit
  -> Engine::CommitText / Session::OnCommit
  -> RimeApi::get_commit
  -> Weasel EditSession 或 Squirrel rimeConsumeCommittedText
```

用户确认文本可以在前端通过 `get_commit` 捕获，也可以在 librime 扩展内通过 `commit_notifier` 捕获。上下文包含 composition、选中 candidate、raw input 和有限 `CommitHistory`。未找到一个能让 Python 进程直接修改 librime 内存候选列表的官方接口，因此 Python 服务只负责持久化快照，C++ 扩展负责实时排序。

## 4. Responses API 验证

### 4.1 OpenAI

使用无效探测 key 对 `POST https://api.openai.com/v1/responses` 发送最小 JSON，服务返回 HTTP 401 和 `invalid_api_key`。这验证了 endpoint 可达、路径和认证层生效，没有消耗有效账户额度。

OpenAI 官方文档显示请求使用 `model`、`input` 和 `tools`。新 web search 工具为 `{ "type": "web_search" }`，响应包含 `web_search_call` 和 URL annotations。`web_search_preview` 是兼容旧集成的路径，新实现使用 `web_search`。

### 4.2 QwenCloud

使用无效探测 key 对 `POST https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1/responses` 发送最小 JSON，服务返回 HTTP 401 和 `InvalidApiKey`。这验证了兼容 Responses endpoint 可达。

Qwen 官方文档确认 base URL、Responses endpoint、`output_text` 和 `tools: [{"type":"web_search"}]`。Qwen 的模型和区域能力不同，部分 OpenAI 参数会被忽略。Qwen 文档明确说明 Responses API 不使用 `search_strategy`，因此 SKT-IME 不应把该字段写入统一请求。

### 4.3 未完成的真实调用

没有使用用户 API Key，也没有把测试 key 写入项目。因此以下项目仍是待实测。

- OpenAI 有效模型普通文本请求。
- OpenAI web_search 真实调用和 citation 解析。
- Qwen 有效模型普通文本请求。
- Qwen web_search 真实调用、模型能力矩阵和流式事件。
- 供应商对 temperature、max_output_tokens、structured output 的差异。

## 5. 可运行离线验证项目

`work/phase0_probe.py` 使用 Python 标准库运行，不上传用户文本，已实测通过。

```text
{
  "status": "ok",
  "checks": [
    "sqlite_schema",
    "event_idempotency",
    "personal_score",
    "responses_parse",
    "rime_dict_export"
  ]
}
```

它验证 SQLite 表合同、event_id 去重、三元组排序公式、Responses 输出和 citation 解析、Rime 三列词典导出形状。它不替代 librime、Weasel 或 Squirrel 的平台集成测试。

## 6. 风险矩阵

| 风险 | 影响 | 处理 |
|---|---|---|
| Filter 预取窗口不足以全局重排 | 候选排序不稳定 | Phase 1 写 C++ Filter 测试，限制预取窗口并保留原始顺序回退 |
| 不同 schema 的 candidate type 和 quality 不一致 | 个人权重效果差异 | 按 type、schema_id 建立兼容测试，不修改基础候选语义 |
| Rime 部署刷新时机依赖前端 | 新词条延迟生效 | 统一 local service 刷新协议，端上验证会话重载 |
| userdb 与独立语料库同时学习 | 权重互相放大 | 明确主数据为 SQLite，Rime userdb 仅作为输入引擎缓存，导入词条走专用 dict |
| Qwen 可选参数静默忽略 | 结果与设置不一致 | 能力探测和响应警告，配置页显示生效参数 |
| 同步目录并发和损坏 | 数据丢失或重复 | 不可变事件、原子写入、event_id 去重、冲突表和隔离坏文件 |
| API Key 泄露 | 高 | Keychain/Credential Manager，导出和同步禁止 key 字段 |
| 主机缺少 Windows/Xcode 工具链 | 无法完成双端编译验收 | 在 Windows 11 和完整 Xcode 环境建立 CI 或专用构建机 |

## 7. Phase 0 结论

可以进入 Phase 1 的最小基础输入法验证。进入前必须接受以下边界。

1. 当前双端构建没有在本机成功完成。
2. 真实 Responses API 调用没有使用有效凭据，协议层已验证，服务能力仍需账号测试。
3. 动态排序的扩展点已确认，最终排序效果必须由 C++ Filter/Grammar 实测证明。
4. 离线探针是验证项目，不是可安装输入法。

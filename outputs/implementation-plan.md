# SKT-IME 实施计划

**状态**：Phase 0 已完成，当前暂停等待用户确认。  
**开发原则**：每个阶段独立可运行、独立测试，不重写 Weasel、Squirrel 或 librime。

## 1. Phase 0 交付

- [x] 拉取并阅读 librime、Weasel、Squirrel 上游源码。
- [x] 确认 Filter、Grammar、commit notifier、C API 候选和提交路径。
- [x] 核对 Windows 和 macOS 官方构建脚本与依赖。
- [x] 设计 SQLite Schema、词典生成和同步事件格式。
- [x] 验证 OpenAI 和 Qwen Responses endpoint 的认证层可达性。
- [x] 核对 OpenAI 和 Qwen web_search 请求形状及响应来源字段。
- [x] 建立 `work/phase0_probe.py` 并通过离线自动验证。
- [x] 产出架构、可行性和实施文档。

## 2. Phase 1 具体实施任务

Phase 1 只做“普通中文输入稳定运行”和 Rime 扩展技术验证，不接 AI，不做跨设备同步。

### 2.1 构建基线

1. 在 macOS 安装完整 Xcode、CMake、Boost 和 librime 子模块。
2. 在 Windows 11 安装 Visual Studio 2022 或 LLVM、CMake、Boost、Windows SDK。
3. 固定上游 commit、编译器版本、架构和最低系统版本。
4. 为 librime、Weasel、Squirrel 分别记录可复现构建命令和产物哈希。
5. 建立 CI 的源码检查和最小单元测试，不在 CI 写入用户凭据。

### 2.2 Rime 扩展验证

1. 写 `skt_personal_filter` C++ 组件，使用固定 mock Translation 测试候选重排。
2. 在一个全拼 schema 注册 Filter，验证候选质量、分页和翻页不破坏。
3. 通过 `Context::commit_notifier` 记录提交摘要到内存测试替身。
4. 通过 `RimeApi::get_commit` 在 Weasel 和 Squirrel 前端确认提交文本读取时机。
5. 实测 context、candidate range、selected candidate 和 commit history 的可用范围。
6. 对比 Filter 与 Grammar 两种接入路径，保留可测试性更好的路径。
7. 验证本地词典更新后只刷新 Rime，不重装输入法。

### 2.3 最小验收

- 两端能输入全拼并选择候选。
- Space、数字选词、翻页、退格、回车、中英文切换通过自动化回归。
- mock 统计使候选 A 在足够上下文计数后高于候选 B，单次样本不能跳过平滑阈值。
- 前端捕获的提交文本与 librime context notifier 事件一致。
- 未启动本地服务时，普通输入仍能工作。

## 3. 后续阶段顺序

### Phase 2 个人语料库

先实现 SQLite repository 和 schema migration，再实现 Markdown、JSON、JSONL、CSV、TSV、TXT、YAML importer。导入必须产生预览对象，确认后写库。随后生成 Rime 个人词典并验证新词条参与候选。

### Phase 3 Responses API

实现 provider repository、keyring adapter、统一 Responses client、超时和取消。先用 mock server 测试请求和错误，再用用户自行配置的 OpenAI 和 Qwen 账号做连通性测试。API 测试结果只保存状态和错误摘要。

### Phase 4 AI 专业词汇采集

实现领域表单、搜索能力探测、web_search 请求、结构化解析、citation 保存、候选预览和批量确认。模型未检索时显示未验证状态，禁止自动写入语料库。

### Phase 5 个人习惯学习

实现提交文本分词、unigram/bigram/trigram 聚合、指数衰减、候选排序、导出清除和关闭开关。每个模型先离线测试，再接 C++ Filter。

### Phase 6 标点系统

实现中英文、全半角、成对符号和映射表。规则导入导出使用与同步相同的版本结构。

### Phase 7 双端同步

实现设备 ID、事件目录、去重、计数合并、tombstone、字段冲突、坏文件隔离和断网恢复。同步后自动重建词典并刷新 Rime。

### Phase 8 产品化

最后处理安装包、开机启动、备份、日志、卸载、升级和故障恢复。安装包验收必须在 Windows 11 和 macOS 上分别完成。

## 4. Phase 1 后需要用户确认的设置

以下内容不阻塞 Phase 0，但会影响 Phase 1 和后续配置模型。

- 首选全拼 schema，以及是否需要双拼或其他方案。
- 最低 Windows 版本和 macOS 版本。
- 是否接受独立 `skt-rime-extension` 动态库随两端安装包发布。
- 个人词典默认语言和拼音生成策略。
- 首选同步目录载体。任务书指定用户选择目录，因此第一版不引入账号服务器。

## 5. 完成定义

每个阶段必须有源码、自动化测试、人工操作步骤和失败证据。只有在目标平台真实运行并完成对应验收项后，阶段才标记完成。未实测的供应商能力、构建结果和平台行为必须继续保留为“待验证”。

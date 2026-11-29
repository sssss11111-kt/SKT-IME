# SKT-IME 技术架构

**阶段**：Phase 0 完成，等待确认后进入 Phase 1  
**日期**：2026-11-27  
**定位**：个人自用、Windows 与 macOS 双端、个人语料驱动、默认本地处理

## 1. 设计结论

SKT-IME 采用 librime 作为唯一输入引擎。Windows 复用 Weasel 的 TSF 接入和候选窗口，macOS 复用 Squirrel 的 InputMethodKit 接入和候选窗口。两端只新增同一套 SKT-IME C++ 扩展和一个跨平台本地服务，不重新实现操作系统输入法接口。

librime 当前源码已经提供三条关键扩展路径。

- `Filter::Apply(an<Translation>, CandidateList*)` 可在候选翻译结果进入菜单前改写排序。
- `Context::commit_notifier()` 可监听确认提交，`Context::commit_history()` 提供有限提交记录。
- `RimeApi` 提供候选列表、选中候选、上下文、提交文本和提交预览的 C API。

因此，个人排序必须进入 librime Filter 或 Grammar 组件。普通 Python 服务不能直接改变已经生成的 Rime 候选顺序，这一点需要在 Phase 1 的最小 C++ 扩展中实测确认。

## 2. 总体结构

```mermaid
flowchart LR
  Win[Windows Weasel TSF] --> C[Rime C API]
  Mac[macOS Squirrel InputMethodKit] --> C
  C --> L[librime]
  L --> F[SKT Personal Filter]
  L --> G[SKT Personal Grammar]
  L --> U[SKT personal dictionary]
  F --> D[(Local SQLite)]
  G --> D
  U --> D
  CC[PySide6 Control Center] --> S[FastAPI Local Service]
  S --> D
  S --> AI[Responses API adapter]
  S --> SY[Sync event store]
  SY --> DIR[User selected sync folder]
  DIR --> SY2[Other device event store]
```

### 2.1 进程边界

| 进程 | 技术 | 责任 | 不能做的事 |
|---|---|---|---|
| Weasel | 上游 C++ | TSF、按键、候选窗口、提交桥接 | 不直接保存 API Key |
| Squirrel | 上游 Swift/C++ | InputMethodKit、按键、候选窗口、提交桥接 | 不直接保存 API Key |
| librime | 上游 C++ | 拼音、分词、候选、词典、Filter/Grammar | 不发网络请求 |
| skt-rime-extension | C++ | 读取本地快照、个人候选重排、提交信号桥 | 不阻塞按键线程 |
| skt-local-service | Python 3.11+ | SQLite、导入、AI、同步、词典生成 | 不接收完整原始输入历史 |
| control-center | PySide6 | 配置、预览、确认、冲突处理 | 不把 API Key 写入同步目录 |

### 2.2 依赖关系

```mermaid
graph TD
  A[Weasel] --> R[librime]
  B[Squirrel] --> R
  R --> X[skt-rime-extension]
  X --> Q[read-only local snapshot]
  P[PySide6] --> F[FastAPI]
  F --> Q
  F --> DB[SQLite]
  F --> H[httpx Responses client]
  F --> K[keyring]
  F --> E[event store]
  E --> Y[sync directory]
```

## 3. 数据库 Schema

本地运行数据库位于系统应用数据目录。同步目录只保存不可变事件、快照和公开配置，不保存 SQLite 文件。

```sql
CREATE TABLE corpus_entries (
  id TEXT PRIMARY KEY,
  term TEXT NOT NULL,
  pinyin TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  weight REAL NOT NULL DEFAULT 100,
  description TEXT NOT NULL DEFAULT '',
  source_type TEXT NOT NULL,
  source_name TEXT,
  source_url TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 0,
  device_id TEXT NOT NULL
);

CREATE UNIQUE INDEX corpus_entries_term_active
  ON corpus_entries(term) WHERE status = 'active';

CREATE TABLE corpus_aliases (
  entry_id TEXT NOT NULL,
  alias TEXT NOT NULL,
  PRIMARY KEY(entry_id, alias),
  FOREIGN KEY(entry_id) REFERENCES corpus_entries(id)
);

CREATE TABLE corpus_tags (
  entry_id TEXT NOT NULL,
  tag TEXT NOT NULL,
  PRIMARY KEY(entry_id, tag),
  FOREIGN KEY(entry_id) REFERENCES corpus_entries(id)
);

CREATE TABLE unigram_counts (
  term TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  last_used_at TEXT
);

CREATE TABLE ngram_counts (
  gram_size INTEGER NOT NULL,
  gram_key TEXT NOT NULL,
  count INTEGER NOT NULL,
  last_used_at TEXT,
  PRIMARY KEY(gram_size, gram_key)
);

CREATE TABLE punctuation_rules (
  rule_id TEXT PRIMARY KEY,
  key TEXT NOT NULL,
  mode TEXT NOT NULL,
  output TEXT NOT NULL,
  paired INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sync_events (
  event_id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  sequence INTEGER NOT NULL,
  entity_type TEXT NOT NULL,
  operation TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  schema_version INTEGER NOT NULL
);

CREATE TABLE applied_events (
  event_id TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE sync_conflicts (
  conflict_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  local_json TEXT NOT NULL,
  remote_json TEXT NOT NULL,
  resolution TEXT,
  created_at TEXT NOT NULL
);
```

字段约束如下。

- `term` 是必填主显示文本。`pinyin` 允许为空并可人工修正。
- aliases 和 tags 使用独立表，避免同步时覆盖其他设备新增的标签。
- 删除使用 `status = 'deleted'` 的 tombstone，保留 `revision` 和 `updated_at`。
- 统计数据只保存聚合计数和时间，不保存完整输入字符串历史。
- `ngram_counts.gram_size` 只接受 1、2、3。`gram_key` 使用规范化词序列编码。

## 4. Rime 词典生成

个人语料库是主数据源。服务将 active 词条编译为 UTF-8 的 `skt_ime_personal.dict.yaml`，使用 `text`、`code`、`weight` 三列。中文词条的 `code` 由 pinyin 服务生成或人工修正，英文和中英文混合词条可使用别名或显式触发码。

生成采用临时文件、校验、原子替换。随后调用 Rime deployer 或对应前端的刷新入口，最后重新加载会话。正在使用的 SQLite 不放入同步目录，也不由 Rime 直接写入。

Rime 官方自定义短语格式确认了文字、编码、权重三列。大规模词条应使用编译词典，不能依赖低性能的纯文本自定义短语机制。来源见 [Rime UserGuide](https://github.com/rime/home/wiki/UserGuide)。

## 5. 个人偏好学习

### 5.1 数据来源

只在用户实际确认候选或直接提交文本后更新统计。候选展示、预选和未确认的候选不产生学习事件。前端通过 librime 的提交 API 取得提交文本，Filter 通过上下文和当前候选读取只读偏好快照。

### 5.2 初始模型

```text
FinalScore = BaseScore
           + Alpha * log(1 + ContextCount)
           + Beta  * RecencyScore
           + Gamma * PersonalFrequency
```

`BaseScore` 来自 Rime candidate quality。`ContextCount` 优先使用 trigram，再回退到 bigram，最后回退到 unigram。计数采用加一平滑和最小支持阈值。`RecencyScore` 使用指数衰减，避免一次输入造成大幅跳变。Alpha、Beta、Gamma、衰减半衰期和最小支持阈值放入配置并同步。

### 5.3 接入策略

第一选择是自定义 C++ Filter，对当前 Translation 做有限窗口预取，读取个人快照后按新分数排序。不能在 Python 中尝试修改候选列表。若实际源码验证显示 Filter 无法覆盖目标 translator，则使用自定义 Grammar 接入 `ContextualTranslation` 或 `Poet` 的既有上下文打分路径。

```text
PersonalPreferenceEngine
  ├── WordFrequencyModel
  ├── BigramModel
  ├── TrigramModel
  ├── PhrasePreferenceModel
  ├── PunctuationPreferenceModel
  └── CustomRuleEngine
```

自定义规则包含 id、匹配范围、权重、启用状态、创建和更新时间。规则由设置中心增删改，不能写死具体词语搭配。

## 6. Responses API 适配器

供应商配置保存在本机数据库，API Key 只进入 Windows Credential Manager 或 macOS Keychain。同步事件、日志和导出配置只保存 `provider_id`，不保存 key。

```json
{
  "id": "openai-default",
  "name": "OpenAI",
  "base_url": "https://api.openai.com/v1",
  "endpoint": "/responses",
  "model": "user-selected-model",
  "timeout_seconds": 60,
  "max_output_tokens": 2048,
  "temperature": null,
  "headers": {},
  "capabilities": {
    "structured_output": "unknown",
    "web_search": "unknown",
    "streaming": "unknown"
  },
  "keyring_ref": "skt-ime/provider/openai-default"
}
```

请求统一为 `POST {base_url}{endpoint}`，默认 endpoint 为 `/responses`。普通 AI 文本请求使用 `model`、`input`、可选 `temperature`、`max_output_tokens`。领域采集在用户明确操作后才附加 `tools: [{"type":"web_search"}]`。服务必须保留响应中的 `output`、`output_text` 和 URL citation，供预览确认和来源记录使用。

适配器能力探测通过最小请求或供应商明确错误判断。可选参数不支持时降级，不切换到 Chat Completions 或供应商专有协议。请求使用异步 HTTP、超时、取消和脱敏错误信息。普通输入路径不得调用适配器。

OpenAI 当前 Responses 文档将 web search 定义为 `tools` 中的 `{ "type": "web_search" }`，响应含 `web_search_call` 和带 URL annotation 的 message。QwenCloud Responses 文档也使用相同的 `tools` 形状，但参数支持范围、模型和地区不同。Qwen 文档明确表示 Responses API 不使用 `search_strategy`，该字段在 Responses 请求中会被忽略。来源见 [OpenAI Responses](https://developers.openai.com/api/reference/responses/overview)、[OpenAI web search](https://developers.openai.com/api/docs/guides/tools-web-search) 和 [Qwen Responses](https://docs.qwencloud.com/api-reference/chat/openai-responses)。

## 7. 文件导入和 AI 采集

导入器统一返回标准化候选记录和诊断信息。Markdown 解析标题、列表、表格和键值对。JSON、JSONL、CSV、TSV、TXT、YAML 分别走独立解析器。导入过程是读取、解析、标准化、重复检测、预览、用户确认、写入、词典更新。重复和无效记录进入预览统计，不使整个批次失败。

AI 提取必须先生成候选预览。候选记录携带 `source_type = ai_collection`、采集时间、模型、来源 URL、来源标题和验证状态。模型未调用搜索或搜索能力未知时标记为“未经网络检索验证”，不能伪造真实来源。

## 8. 双端同步

每台设备生成稳定的 `device_id`，只向自己的事件目录追加不可变 JSON 文件。

```json
{
  "event_id": "uuid",
  "device_id": "windows-device",
  "sequence": 42,
  "entity_type": "corpus_entry",
  "operation": "upsert",
  "payload": {},
  "created_at": "2026-11-27T00:00:00Z",
  "schema_version": 1
}
```

目录结构如下。

```text
personal-ime-sync/
├── manifest.json
├── devices/<device-id>/events/*.json
├── snapshots/*.json
└── schema/version.json
```

同步器扫描所有设备目录，先按 event_id 去重，再按实体类型合并。词频和 ngram 使用增量计数，重复事件不会重复累加。词条删除生成 tombstone。普通字段采用 revision、updated_at、device_id 的确定性排序。并发修改无法无损自动合并时写入 `sync_conflicts`，设置中心显示本地和远端值供用户选择。文件通过临时文件和原子重命名写入，损坏事件隔离并报告。

同步成功后依次合并本地数据库、重建词典、刷新 Rime、更新状态。API Key、本机日志和原始输入历史永不进入同步目录。

## 9. 隐私和凭据

- API Key 使用系统凭据存储，数据库只保存 keyring 引用。
- 供应商配置允许导出，但导出结果脱敏且不包含密钥。
- 普通拼音输入和提交统计不发云端。
- AI 采集只发送用户主动提供的领域和必要上下文。
- 日志记录请求 id、供应商、耗时和错误类别，不记录完整请求正文。
- AI 和个人学习都有独立开关，清除学习数据是本地可逆前的显式操作。

## 10. 已验证和未验证边界

已验证内容详见 [feasibility-report.md](feasibility-report.md)。当前确认了源码扩展点、提交路径、API endpoint 结构和离线数据合同。尚未验证内容包括完整 Windows 构建、完整 macOS 安装包、真实有效 API Key 下的模型调用、供应商实际流式差异、Filter 对每个输入方案的最终排序效果和 Rime 刷新无需重装的端到端行为。

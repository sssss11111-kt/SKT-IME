# SKT-IME 发布前验收清单

## 公共核心

- [x] SQLite 语料库和迁移。
- [x] 多格式文件导入和预览确认。
- [x] Rime 词典生成。
- [x] unigram、bigram、trigram 统计。
- [x] 标点规则。
- [x] 同步事件、设备 ID、删除 tombstone。
- [x] Responses API 请求和 web_search 请求体。
- [x] API Key 不进入 SQLite 和同步目录。
- [x] PySide6 控制中心启动。

## librime 原生层

- [x] librime 依赖构建。
- [x] librime 官方测试。
- [x] SKT-IME Filter 编译。
- [x] 插件动态加载。
- [x] Registry 组件注册。
- [x] 快照驱动候选排序 smoke test。
- [x] 在真实拼音 schema 中启用 Filter 并完成 macOS 会话级验收。

## macOS

- [x] Squirrel 提交桥源码接入。
- [x] Swift 语法检查。
- [x] Xcode 工程包含提交桥文件。
- [x] Xcode 工程复制 SKT-IME plugin。
- [ ] 完整 Xcode 构建 Squirrel.app。
- [ ] 签名和安装到 Input Methods。
- [ ] 普通输入、候选选择、翻页和提交事件实测。

## Windows

- [x] Weasel 提交桥源码接入。
- [x] Windows 构建脚本。
- [x] Windows 11 + Visual Studio 2022 的 x64 和 Win32 构建。
- [x] Windows 安装包生成、安装及 TSF 注册。
- [x] 专用 Windows 编辑窗口全拼选词、Alt 切换和提交事件。
- [ ] 跨应用候选界面、翻页和状态栏实测。

## 双端同步

- [x] 事件追加和幂等合并。
- [x] 词条更新和删除标记。
- [x] 设备 ID 持久化。
- [ ] 两台真实设备双向同步验收。
- [ ] 并发修改和冲突 UI 验收。

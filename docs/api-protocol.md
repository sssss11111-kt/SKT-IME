# SKT-IME 本地 API 协议

本地服务默认监听 `127.0.0.1:8765`。普通拼音输入不调用这些接口。

## AI

- `GET /ai/providers` 返回不包含 API Key 的供应商配置。
- `POST /ai/providers` 保存供应商配置。
- `POST /ai/test` 检查供应商配置和凭据状态。
- `POST /ai/models` 可选读取供应商 `/models` 列表，失败时仍可手动填写模型 ID。
- `POST /ai/request` 执行一次 Responses API 请求。
- `POST /ai/request` 携带 `async: true` 时返回 `202` 和 `job_id`。
- `GET /ai/jobs/{job_id}` 查询异步请求状态。
- `POST /ai/jobs/{job_id}/cancel` 取消排队中的异步任务，或停止接收运行中任务的结果。取消后查询和重复取消均返回 `cancelled`。已发出的供应商请求可能继续执行，取消已经完成的任务会返回 `completed`。
- `POST /ai/collect/preview` 只解析候选词条并要求用户确认，不能直接写入语料库。

## 语料库

- `GET /corpus?q=&category=&tag=` 查询启用词条。
- `POST /corpus/preview` 解析文件并返回导入预览。
- `POST /corpus/import` 用户确认后写入词条。
- `POST /corpus/delete` 写入删除 tombstone。
- `POST /corpus/export-rime` 原子生成 Rime 词典。
- `POST /corpus/export` 原子导出包含完整字段的 JSON 语料库。

## 学习与标点

- `POST /learning/commit` 只接受用户确认的词语，也可提交已确认的 `text`，服务会立即分词后只保存聚合统计。
- `GET /learning/export` 导出聚合统计。
- `POST /learning/clear` 清除聚合统计并写入同步 reset 事件。
- `GET /punctuation` 获取启用规则。
- `POST /punctuation/set` 新增或修改规则。
- `POST /punctuation/import` 批量导入规则。
- `POST /punctuation/delete` 停用规则并写入删除事件。

## 同步

- `POST /sync/append` 写入不可变事件。
- `POST /sync/merge` 合并其他设备事件。
- `GET /sync/conflicts` 获取未解决冲突。
- `POST /sync/conflicts/resolve` 使用 `local` 或 `remote` 解决冲突。

API Key 由系统凭据后端保存，永远不会写入同步事件或 API 返回体。

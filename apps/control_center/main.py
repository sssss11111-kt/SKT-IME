from __future__ import annotations

import sys
from concurrent.futures import Future
from pathlib import Path

from PySide6.QtCore import QTimer
import json

from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QPlainTextEdit, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QLineEdit, QVBoxLayout, QInputDialog,
    QWidget, QComboBox, QCheckBox,
)

from skt_ime.core import CorpusDB, ResponsesClient, SyncStore, extract_vocabulary_candidates, parse_file
from skt_ime.secrets import system_secret_store


class ControlCenter(QMainWindow):
    def __init__(self, db_path: str = "skt-ime.db"):
        super().__init__()
        self.db = CorpusDB(db_path)
        self.setWindowTitle("SKT-IME 控制中心")
        self.resize(980, 640)
        self.navigation = QListWidget()
        self.navigation.addItems(["首页", "AI 服务", "个人语料库", "个性化学习", "标点与符号", "双端同步"])
        self.navigation.setFixedWidth(160)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._home_page())
        self.pages.addWidget(self._ai_page())
        self.pages.addWidget(self._corpus_page())
        self.pages.addWidget(self._learning_page())
        self.pages.addWidget(self._punctuation_page())
        self.pages.addWidget(self._sync_page())
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.navigation.setCurrentRow(0)
        self.collect_ai_future: Future | None = None
        self.collect_ai_timer = QTimer(self)
        self.collect_ai_timer.setInterval(50)
        self.collect_ai_timer.timeout.connect(self._poll_ai_collection)
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(60_000)
        self.sync_timer.timeout.connect(self._sync_now)
        if self.db.get_setting("sync_auto", False):
            self.sync_timer.start()
        root = QWidget(); layout = QHBoxLayout(root); layout.addWidget(self.navigation); layout.addWidget(self.pages, 1); self.setCentralWidget(root)

    def closeEvent(self, event):
        if self.collect_ai_future is not None:
            self.collect_ai_future.cancel()
            self._reset_ai_collection()
        self.db.close()
        super().closeEvent(event)

    def _home_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page)
        layout.addWidget(QLabel("SKT-IME")); layout.addWidget(QLabel("个人语料驱动的跨平台智能输入法"))
        self.home_count = QLabel(); self.home_ai = QLabel(); self.home_sync = QLabel(); layout.addWidget(self.home_count); layout.addWidget(self.home_ai); layout.addWidget(self.home_sync); self._refresh_home()
        return page

    def _refresh_home(self) -> None:
        count = self.db.db.execute("SELECT COUNT(*) FROM corpus_entries WHERE status='active'").fetchone()[0]
        self.home_count.setText(f"个人语料库词条：{count}")
        self.home_ai.setText(f"AI 服务：{'已启用' if self.db.get_setting('ai_enabled', True) else '已停用'}，供应商 {len(self.db.list_providers())} 个")
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        self.home_sync.setText(f"双端同步：{'已配置' if sync_path else '未配置'}")

    def _ai_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel("AI 服务供应商")); self.ai_enabled = QCheckBox("启用 AI 功能"); self.ai_enabled.setChecked(bool(self.db.get_setting("ai_enabled", True))); self.ai_enabled.toggled.connect(lambda value: self._set_synced_setting("ai_enabled", value)); layout.addWidget(self.ai_enabled)
        self.provider_table = QTableWidget(0, 4); self.provider_table.setHorizontalHeaderLabels(["名称", "Base URL", "模型", "默认"]); layout.addWidget(self.provider_table)
        form = QFormLayout(); self.provider_id = QLineEdit(); self.provider_name = QLineEdit(); self.provider_url = QLineEdit("https://api.openai.com/v1"); self.provider_endpoint = QLineEdit("/responses"); self.provider_model = QLineEdit(); self.provider_key = QLineEdit(); self.provider_key.setEchoMode(QLineEdit.EchoMode.Password); self.provider_timeout = QSpinBox(); self.provider_timeout.setRange(1, 600); self.provider_timeout.setValue(60); self.provider_max_tokens = QSpinBox(); self.provider_max_tokens.setRange(0, 1_000_000); self.provider_temperature = QLineEdit(); self.provider_temperature.setPlaceholderText("留空表示不发送"); self.provider_headers = QPlainTextEdit(); self.provider_headers.setPlaceholderText('{"X-Header": "value"}'); self.provider_headers.setMaximumHeight(60); self.provider_capabilities = QPlainTextEdit(); self.provider_capabilities.setPlaceholderText('{"web_search": false}'); self.provider_capabilities.setMaximumHeight(60); self.provider_default = QCheckBox("设为默认供应商")
        for label, widget in [("ID", self.provider_id), ("名称", self.provider_name), ("Base URL", self.provider_url), ("Endpoint", self.provider_endpoint), ("Model", self.provider_model), ("API Key", self.provider_key), ("Timeout", self.provider_timeout), ("Max tokens", self.provider_max_tokens), ("Temperature", self.provider_temperature), ("Headers JSON", self.provider_headers), ("Capabilities JSON", self.provider_capabilities)]: form.addRow(label, widget)
        form.addRow("默认", self.provider_default); layout.addLayout(form)
        buttons = QHBoxLayout(); save = QPushButton("保存供应商"); save.clicked.connect(self._save_provider); set_default = QPushButton("设为默认"); set_default.clicked.connect(self._set_default_provider); delete = QPushButton("删除供应商"); delete.clicked.connect(self._delete_provider); test = QPushButton("测试配置"); test.clicked.connect(self._test_provider); models = QPushButton("获取模型列表"); models.clicked.connect(self._list_models); buttons.addWidget(save); buttons.addWidget(set_default); buttons.addWidget(delete); buttons.addWidget(test); buttons.addWidget(models); layout.addLayout(buttons); self.provider_table.itemSelectionChanged.connect(self._select_provider); self._refresh_providers(); return page

    def _refresh_providers(self) -> None:
        if not hasattr(self, "provider_table"): return
        providers = self.db.list_providers(); self.provider_table.setRowCount(len(providers))
        for row, provider in enumerate(providers):
            for col, value in enumerate([provider["name"], provider["base_url"], provider["model"], "是" if provider["is_default"] else ""]): self.provider_table.setItem(row, col, QTableWidgetItem(str(value)))

    def _select_provider(self) -> None:
        row = self.provider_table.currentRow()
        providers = self.db.list_providers()
        if row < 0 or row >= len(providers):
            return
        provider = providers[row]
        self.provider_id.setText(provider["provider_id"])
        self.provider_name.setText(provider["name"])
        self.provider_url.setText(provider["base_url"])
        self.provider_endpoint.setText(provider["endpoint"])
        self.provider_model.setText(provider["model"])
        self.provider_timeout.setValue(int(provider["timeout_seconds"]))
        self.provider_max_tokens.setValue(int(provider["max_output_tokens"] or 0))
        self.provider_temperature.setText("" if provider["temperature"] is None else str(provider["temperature"]))
        self.provider_headers.setPlainText(json.dumps(provider["headers"], ensure_ascii=False))
        self.provider_capabilities.setPlainText(json.dumps(provider["capabilities"], ensure_ascii=False))
        self.provider_default.setChecked(bool(provider["is_default"]))

    def _save_provider(self) -> None:
        try:
            provider_id = self.provider_id.text().strip()
            headers = json.loads(self.provider_headers.toPlainText() or "{}")
            if not isinstance(headers, dict):
                raise ValueError("Headers JSON 必须是对象")
            capabilities = json.loads(self.provider_capabilities.toPlainText() or "{}")
            if not isinstance(capabilities, dict):
                raise ValueError("Capabilities JSON 必须是对象")
            temperature = self.provider_temperature.text().strip()
            self.db.save_provider({"provider_id": provider_id, "name": self.provider_name.text().strip(), "base_url": self.provider_url.text().strip(), "endpoint": self.provider_endpoint.text().strip() or "/responses", "model": self.provider_model.text().strip(), "timeout_seconds": self.provider_timeout.value(), "max_output_tokens": self.provider_max_tokens.value() or None, "temperature": float(temperature) if temperature else None, "headers": headers, "capabilities": capabilities, "is_default": self.provider_default.isChecked()})
            if self.provider_key.text():
                system_secret_store().set(provider_id, self.provider_key.text())
                self.provider_key.clear()
        except ValueError as exc:
            QMessageBox.warning(self, "配置无效", str(exc)); return
        self._refresh_providers(); self._refresh_home()

    def _set_default_provider(self) -> None:
        provider_id = self.provider_id.text().strip()
        if not provider_id or not self.db.set_default_provider(provider_id):
            QMessageBox.warning(self, "设置失败", "请选择一个已保存的供应商")
            return
        self._refresh_providers()

    def _delete_provider(self) -> None:
        provider_id = self.provider_id.text().strip()
        if provider_id and self.db.delete_provider(provider_id):
            try:
                system_secret_store().delete(provider_id)
            except RuntimeError:
                pass
            self._refresh_providers()
            self.provider_id.clear()
        else:
            QMessageBox.warning(self, "删除失败", "请选择一个已保存的供应商")

    def _test_provider(self) -> None:
        provider_id = self.provider_id.text().strip()
        provider = next((item for item in self.db.list_providers() if item["provider_id"] == provider_id), None)
        if not provider:
            QMessageBox.warning(self, "测试失败", "请选择一个已保存的供应商")
            return
        if not provider["base_url"].startswith(("http://", "https://")):
            QMessageBox.warning(self, "测试失败", "Base URL 必须以 http:// 或 https:// 开头")
            return
        try:
            api_key = system_secret_store().get(provider_id)
            if not api_key:
                QMessageBox.warning(self, "测试失败", "系统凭据中没有找到 API Key")
                return
            client = ResponsesClient(provider["base_url"], api_key, provider["model"], provider["endpoint"], provider["timeout_seconds"], provider["headers"])
            self.provider_test_future = client.create_async("ping", max_output_tokens=1, temperature=provider["temperature"])
            self.provider_test_label = provider["name"]
            self._poll_provider_test()
        except Exception as exc:
            QMessageBox.critical(self, "测试失败", str(exc))

    def _poll_provider_test(self) -> None:
        future = self.provider_test_future
        if not future.done():
            QTimer.singleShot(50, self._poll_provider_test)
            return
        try:
            future.result()
            QMessageBox.information(self, "测试成功", f"{self.provider_test_label} Responses API 请求成功")
        except Exception as exc:
            QMessageBox.critical(self, "测试失败", str(exc)[:300])

    def _list_models(self) -> None:
        provider_id = self.provider_id.text().strip()
        provider = next((item for item in self.db.list_providers() if item["provider_id"] == provider_id), None)
        if not provider:
            QMessageBox.warning(self, "获取失败", "请选择一个已保存的供应商")
            return
        try:
            api_key = system_secret_store().get(provider_id)
            if not api_key:
                QMessageBox.warning(self, "获取失败", "系统凭据中没有找到 API Key")
                return
            client = ResponsesClient(provider["base_url"], api_key, provider["model"], provider["endpoint"], provider["timeout_seconds"], provider["headers"])
            self.models_future = client.list_models_async()
            self._poll_models()
        except Exception as exc:
            QMessageBox.critical(self, "获取失败", str(exc)[:300])

    def _poll_models(self) -> None:
        if not self.models_future.done():
            QTimer.singleShot(50, self._poll_models)
            return
        try:
            models = self.models_future.result()
            ids = [str(item.get("id", "")) for item in models if item.get("id")]
            if ids:
                selected, accepted = QInputDialog.getItem(self, "选择模型", "Model", ids, 0, False)
                if accepted:
                    self.provider_model.setText(selected)
            else:
                QMessageBox.information(self, "模型列表", "供应商没有返回可用模型")
        except Exception as exc:
            QMessageBox.critical(self, "获取失败", str(exc)[:300])

    def _corpus_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel("个人语料库")); self.corpus_search = QLineEdit(); self.corpus_search.setPlaceholderText("搜索词条、拼音或分类"); self.corpus_search.textChanged.connect(self._refresh_corpus); layout.addWidget(self.corpus_search); self.corpus_table = QTableWidget(0, 7); self.corpus_table.setHorizontalHeaderLabels(["词条", "拼音", "分类", "权重", "来源", "来源链接", "标签"]); layout.addWidget(self.corpus_table)
        buttons = QHBoxLayout(); import_button = QPushButton("导入文件"); import_button.clicked.connect(self._import_file); export_button = QPushButton("导出 JSON"); export_button.clicked.connect(self._export_corpus); self.ai_collect_button = QPushButton("AI 采集"); self.ai_collect_button.clicked.connect(self._collect_ai); self.ai_cancel_button = QPushButton("取消 AI 请求"); self.ai_cancel_button.setEnabled(False); self.ai_cancel_button.clicked.connect(self._cancel_ai_collection); edit_button = QPushButton("编辑选中"); edit_button.clicked.connect(self._edit_selected_corpus); delete_button = QPushButton("删除选中"); delete_button.clicked.connect(self._delete_selected_corpus); refresh = QPushButton("刷新"); refresh.clicked.connect(self._refresh_corpus); buttons.addWidget(import_button); buttons.addWidget(export_button); buttons.addWidget(self.ai_collect_button); buttons.addWidget(self.ai_cancel_button); buttons.addWidget(edit_button); buttons.addWidget(delete_button); buttons.addWidget(refresh); layout.addLayout(buttons); self._refresh_corpus(); return page

    def _refresh_corpus(self) -> None:
        query = self.corpus_search.text().strip() if hasattr(self, "corpus_search") else ""
        pattern = f"%{query}%"
        rows = self.db.db.execute("SELECT id,term,pinyin,category,weight,source_name,source_url FROM corpus_entries WHERE status='active' AND (term LIKE ? OR pinyin LIKE ? OR category LIKE ?) ORDER BY term", (pattern, pattern, pattern)).fetchall(); self.corpus_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            tags = ", ".join(tag[0] for tag in self.db.db.execute("SELECT tag FROM corpus_tags WHERE entry_id=? ORDER BY tag", (item["id"],)))
            values = [item["term"], item["pinyin"], item["category"], item["weight"], item["source_name"] or "", item["source_url"] or "", tags]
            for col, value in enumerate(values): self.corpus_table.setItem(row, col, QTableWidgetItem(str(value)))

    def _delete_selected_corpus(self) -> None:
        row = self.corpus_table.currentRow()
        if row < 0:
            return
        term = self.corpus_table.item(row, 0).text()
        entry = self.db.db.execute("SELECT id FROM corpus_entries WHERE term=? AND status='active'", (term,)).fetchone()
        if not entry or QMessageBox.question(self, "删除词条", f"确认删除“{term}”？") != QMessageBox.StandardButton.Yes:
            return
        if not self.db.delete_entry(entry[0]):
            return
        self._refresh_native_artifacts()
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if sync_path:
            payload = self.db.entry_payload(entry[0]) or {"id": entry[0], "status": "deleted"}
            SyncStore(sync_path, self.db.device_id).append("corpus_entry", "delete", {"id": entry[0], "status": "deleted", "revision": payload.get("revision", 0), "updated_at": payload.get("updated_at", "")})
        self._refresh_corpus(); self._refresh_home()

    def _edit_selected_corpus(self) -> None:
        row = self.corpus_table.currentRow()
        if row < 0:
            return
        term = self.corpus_table.item(row, 0).text()
        entry = self.db.db.execute("SELECT id,pinyin,category,weight FROM corpus_entries WHERE term=? AND status='active'", (term,)).fetchone()
        if not entry:
            return
        pinyin, accepted = QInputDialog.getText(self, "编辑词条", "拼音", text=entry["pinyin"])
        if not accepted:
            return
        category, accepted = QInputDialog.getText(self, "编辑词条", "分类", text=entry["category"])
        if not accepted:
            return
        weight, accepted = QInputDialog.getDouble(self, "编辑词条", "权重", float(entry["weight"]), -100000, 100000, 2)
        if not accepted or not self.db.update_entry(entry["id"], pinyin=pinyin, category=category, weight=weight):
            return
        self._refresh_native_artifacts()
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if sync_path:
            payload = self.db.entry_payload(entry["id"])
            if payload:
                payload.pop("device_id", None)
                SyncStore(sync_path, self.db.device_id).append("corpus_entry", "upsert", payload)
        self._refresh_corpus(); self._refresh_home()

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择语料文件", "", "词条文件 (*.md *.json *.jsonl *.csv *.tsv *.txt *.yaml *.yml)")
        if not path: return
        try:
            source = Path(path); preview = self.db.preview(parse_file(source), "file_import", source.name)
            answer = QMessageBox.question(self, "导入预览", f"有效 {len(preview.valid)} 条，更新 {len(preview.updates)} 条，重复 {len(preview.duplicates)} 条，无效 {len(preview.invalid)} 条。确认导入？")
            if answer == QMessageBox.StandardButton.Yes: self._commit_preview(preview); self._refresh_corpus(); self._refresh_home()
        except Exception as exc:
            QMessageBox.critical(self, "导入失败", str(exc))

    def _export_corpus(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出语料库", "skt-ime-corpus.json", "JSON (*.json)")
        if path:
            self.db.export_entries(path)

    def _collect_ai(self) -> None:
        if self.collect_ai_future is not None:
            return
        if not self.db.get_setting("ai_enabled", True):
            QMessageBox.information(self, "AI 已停用", "请先在 AI 服务页面启用 AI 功能")
            return
        providers = self.db.list_providers()
        if not providers:
            QMessageBox.warning(self, "缺少供应商", "请先在 AI 服务页面配置供应商")
            return
        provider = next((item for item in providers if item["is_default"]), providers[0])
        capabilities = provider["capabilities"]
        search_supported = bool(capabilities.get("web_search", True))
        options = self._collection_options(search_supported)
        if options is None:
            return
        domain, subdomain, count, web_search = options

        try:
            api_key = system_secret_store().get(provider["provider_id"])
            if not api_key:
                QMessageBox.warning(self, "缺少 API Key", "请先在系统凭据存储中配置 API Key")
                return
            client = ResponsesClient(provider["base_url"], api_key, provider["model"], provider["endpoint"], provider["timeout_seconds"], provider["headers"])
            scope = f"{domain} / {subdomain}" if subdomain else domain
            self.collect_ai_limit = count
            prompt = (
                f"请为专业领域“{scope}”整理至多 {self.collect_ai_limit} 个常用术语、缩写和技术表达。"
                "返回 JSON 数组，每项包含 term、pinyin、category、description；如有来源可附 source_url。"
            )
            self.collect_ai_future = client.create_async(
                prompt,
                web_search=web_search,
                max_output_tokens=provider["max_output_tokens"] if capabilities.get("max_output_tokens", True) else None,
                temperature=provider["temperature"] if capabilities.get("temperature", True) else None,
            )
            self.collect_ai_provider = provider["name"]
            self.ai_collect_button.setEnabled(False)
            self.ai_cancel_button.setEnabled(True)
            self.collect_ai_timer.start()
        except Exception as exc:
            QMessageBox.critical(self, "AI 采集失败", str(exc))

    def _collection_options(self, search_supported: bool) -> tuple[str, str, int, bool] | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("AI 采集")
        form = QFormLayout(dialog)
        domain = QLineEdit(dialog)
        subdomain = QLineEdit(dialog)
        count = QSpinBox(dialog)
        count.setRange(1, 30)
        count.setValue(20)
        web_search = QCheckBox(dialog)
        web_search.setEnabled(search_supported)
        web_search.setChecked(search_supported)
        if not search_supported:
            web_search.setText("当前供应商已停用网页检索")
        form.addRow("专业领域", domain)
        form.addRow("子领域（可选）", subdomain)
        form.addRow("采集数量", count)
        form.addRow("网页检索", web_search)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=dialog)
        start = buttons.button(QDialogButtonBox.StandardButton.Ok)
        start.setText("采集")
        start.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        domain.textChanged.connect(lambda value: start.setEnabled(bool(value.strip())))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            return domain.text().strip(), subdomain.text().strip(), count.value(), web_search.isChecked()
        finally:
            dialog.deleteLater()

    def _reset_ai_collection(self) -> None:
        self.collect_ai_future = None
        self.collect_ai_timer.stop()
        self.ai_collect_button.setEnabled(True)
        self.ai_cancel_button.setEnabled(False)

    def _poll_ai_collection(self) -> None:
        future = self.collect_ai_future
        if future is None or not future.done():
            return
        self._reset_ai_collection()
        if future.cancelled():
            return
        try:
            candidates = extract_vocabulary_candidates(future.result())[:self.collect_ai_limit]
            if not candidates:
                QMessageBox.information(self, "没有候选词条", "模型没有返回可解析的 JSON 词条")
                return
            preview = "\n".join(f"{item['term']}  {item.get('category', '')}  {'已验证' if item.get('verified_by_search') else '未验证'}  {item.get('source_url') or ''}" for item in candidates)
            answer = QMessageBox.question(self, "AI 采集预览", preview + "\n\n确认导入这些词条吗？")
            if answer == QMessageBox.StandardButton.Yes:
                self._commit_preview(self.db.preview(candidates, "ai_collection", self.collect_ai_provider))
                self._refresh_corpus()
                self._refresh_home()
        except Exception as exc:
            QMessageBox.critical(self, "AI 采集失败", str(exc))

    def _cancel_ai_collection(self) -> None:
        future = self.collect_ai_future
        if future is None:
            return
        future.cancel()
        self._reset_ai_collection()
        QMessageBox.information(self, "已取消", "采集结果已丢弃。已发给供应商的请求可能仍在执行。")

    def _commit_preview(self, preview) -> None:
        self.db.import_confirmed(preview)
        self._refresh_native_artifacts()
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if not sync_path:
            return
        store = SyncStore(sync_path, self.db.device_id)
        for item in preview.valid + preview.updates:
            payload = self.db.entry_payload(item["id"])
            if payload:
                payload.pop("device_id", None)
                store.append("corpus_entry", "upsert", payload)

    def _status_page(self, title: str, description: str) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel(title)); layout.addWidget(QLabel(description)); layout.addStretch(); return page

    def _learning_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel("个性化学习")); layout.addWidget(QLabel("学习只使用用户确认的提交文本，并保留聚合统计。"))
        self.learning_enabled = QCheckBox("启用个人用语学习"); self.learning_enabled.setChecked(bool(self.db.get_setting("learning_enabled", True))); self.learning_enabled.toggled.connect(lambda value: self._set_synced_setting("learning_enabled", value)); layout.addWidget(self.learning_enabled)
        buttons = QHBoxLayout(); clear = QPushButton("清除学习统计"); clear.clicked.connect(self._clear_learning); export = QPushButton("导出学习数据"); export.clicked.connect(self._export_learning); buttons.addWidget(clear); buttons.addWidget(export); layout.addLayout(buttons); layout.addStretch(); return page

    def _clear_learning(self) -> None:
        self.db.clear_learning(); self._refresh_native_artifacts()
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if sync_path:
            SyncStore(sync_path, self.db.device_id).append("learning", "reset", {})
        QMessageBox.information(self, "已清除", "个人学习统计已清除")

    def _export_learning(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出学习数据", "skt-ime-learning.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(self.db.export_learning(), ensure_ascii=False, indent=2), encoding="utf-8")

    def _punctuation_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel("标点与符号"))
        self.punctuation_table = QTableWidget(0, 4); self.punctuation_table.setHorizontalHeaderLabels(["按键", "模式", "输出", "成对"]); layout.addWidget(self.punctuation_table)
        form = QFormLayout(); self.punctuation_key = QLineEdit(); self.punctuation_mode = QComboBox(); self.punctuation_mode.addItems(["chinese", "english", "fullwidth", "halfwidth"]); self.punctuation_output = QLineEdit(); self.punctuation_pair = QComboBox(); self.punctuation_pair.addItems(["否", "是"])
        form.addRow("按键", self.punctuation_key); form.addRow("模式", self.punctuation_mode); form.addRow("输出", self.punctuation_output); form.addRow("成对", self.punctuation_pair); layout.addLayout(form)
        buttons = QHBoxLayout(); save = QPushButton("保存规则"); save.clicked.connect(self._save_punctuation); delete = QPushButton("删除选中"); delete.clicked.connect(self._delete_punctuation); export = QPushButton("导出规则"); export.clicked.connect(self._export_punctuation); import_button = QPushButton("导入规则"); import_button.clicked.connect(self._import_punctuation); buttons.addWidget(save); buttons.addWidget(delete); buttons.addWidget(export); buttons.addWidget(import_button); layout.addLayout(buttons); self._refresh_punctuation(); return page

    def _refresh_punctuation(self) -> None:
        rows = self.db.db.execute("SELECT key,mode,output,paired FROM punctuation_rules ORDER BY key,mode").fetchall(); self.punctuation_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            for col, value in enumerate(item): self.punctuation_table.setItem(row, col, QTableWidgetItem(str(value)))

    def _save_punctuation(self) -> None:
        if not self.punctuation_key.text() or not self.punctuation_output.text(): return
        key = self.punctuation_key.text(); mode = self.punctuation_mode.currentText(); output = self.punctuation_output.text(); paired = self.punctuation_pair.currentIndex() == 1
        rule_id = self.db.set_punctuation_rule(key, mode, output, paired)
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if sync_path:
            SyncStore(sync_path, self.db.device_id).append("punctuation_rule", "upsert", {"rule_id": rule_id, "key": key, "mode": mode, "output": output, "paired": paired})
        self._refresh_punctuation()

    def _delete_punctuation(self) -> None:
        row = self.punctuation_table.currentRow()
        if row < 0:
            return
        key = self.punctuation_table.item(row, 0).text(); mode = self.punctuation_table.item(row, 1).text()
        rule = self.db.db.execute("SELECT rule_id FROM punctuation_rules WHERE key=? AND mode=? AND enabled=1 ORDER BY revision DESC LIMIT 1", (key, mode)).fetchone()
        if not rule or QMessageBox.question(self, "删除规则", f"确认删除“{key} / {mode}”？") != QMessageBox.StandardButton.Yes:
            return
        if self.db.delete_punctuation_rule(rule[0]):
            sync_path = str(self.db.get_setting("sync_path", "")).strip()
            if sync_path:
                SyncStore(sync_path, self.db.device_id).append("punctuation_rule", "delete", {"rule_id": rule[0]})
            self._refresh_punctuation()

    def _set_synced_setting(self, key: str, value: bool) -> None:
        self.db.set_setting(key, value)
        sync_path = str(self.db.get_setting("sync_path", "")).strip()
        if sync_path:
            SyncStore(sync_path, self.db.device_id).append("setting", "set", {"key": key, "value": bool(value)})

    def _export_punctuation(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出标点规则", "skt-ime-punctuation.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps({"punctuation_rules": self.db.export_punctuation()}, ensure_ascii=False, indent=2), encoding="utf-8")

    def _import_punctuation(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入标点规则", "", "JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            rules = data.get("punctuation_rules", data) if isinstance(data, dict) else data
            for rule in rules:
                if isinstance(rule, dict) and rule.get("key") and rule.get("output"):
                    self.db.set_punctuation_rule(str(rule["key"]), str(rule.get("mode", "chinese")), str(rule["output"]), bool(rule.get("paired", False)), str(rule.get("rule_id", "")) or None)
            self._refresh_punctuation()
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.critical(self, "导入失败", str(exc))

    def _sync_page(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page); layout.addWidget(QLabel("双端同步")); self.sync_path = QLineEdit(str(self.db.get_setting("sync_path", ""))); layout.addWidget(self.sync_path)
        self.rime_dict_path = QLineEdit(str(self.db.get_setting("rime_dict_path", ""))); self.rime_dict_path.setPlaceholderText("可选：Rime 个人词典路径"); self.prefs_snapshot_path = QLineEdit(str(self.db.get_setting("prefs_snapshot_path", ""))); self.prefs_snapshot_path.setPlaceholderText("可选：native 偏好快照路径"); layout.addWidget(self.rime_dict_path); layout.addWidget(self.prefs_snapshot_path)
        choose = QPushButton("选择同步目录"); choose.clicked.connect(self._choose_sync); save_paths = QPushButton("保存数据路径"); save_paths.clicked.connect(self._save_artifact_paths); sync = QPushButton("立即同步"); sync.clicked.connect(self._sync_now); conflicts = QPushButton("查看冲突"); conflicts.clicked.connect(self._show_conflicts); self.sync_auto = QCheckBox("开启自动同步（每分钟检查）"); self.sync_auto.setChecked(bool(self.db.get_setting("sync_auto", False))); self.sync_auto.toggled.connect(self._set_auto_sync); self.sync_status = QLabel("未配置同步目录"); layout.addWidget(choose); layout.addWidget(save_paths); layout.addWidget(sync); layout.addWidget(conflicts); layout.addWidget(self.sync_auto); layout.addWidget(self.sync_status); layout.addStretch(); return page

    def _choose_sync(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择同步目录")
        if path: self.sync_path.setText(path)

    def _sync_now(self) -> None:
        path = self.sync_path.text().strip()
        if not path:
            self.sync_status.setText("请先选择同步目录"); return
        self.db.set_setting("sync_path", path)
        store = SyncStore(path, self.db.device_id)
        result = store.merge_into(self.db)
        self._refresh_native_artifacts()
        self.sync_status.setText(f"同步完成，应用 {result['applied']} 个事件，冲突 {result['conflicts']} 个")
        self._refresh_home(); self._refresh_corpus()

    def _refresh_native_artifacts(self) -> None:
        dict_path = str(self.db.get_setting("rime_dict_path", "")).strip()
        snapshot_path = str(self.db.get_setting("prefs_snapshot_path", "")).strip()
        if dict_path:
            self.db.export_rime_dict(dict_path)
        if snapshot_path:
            self.db.export_preference_snapshot(snapshot_path)

    def _save_artifact_paths(self) -> None:
        self.db.set_setting("rime_dict_path", self.rime_dict_path.text().strip())
        self.db.set_setting("prefs_snapshot_path", self.prefs_snapshot_path.text().strip())
        self._refresh_native_artifacts()

    def _set_auto_sync(self, enabled: bool) -> None:
        self.db.set_setting("sync_auto", bool(enabled))
        if enabled:
            self.sync_timer.start()
        else:
            self.sync_timer.stop()

    def _show_conflicts(self) -> None:
        conflicts = self.db.list_conflicts()
        if not conflicts:
            QMessageBox.information(self, "同步冲突", "当前没有未解决冲突")
            return
        conflict = conflicts[0]
        detail = f"词条 ID：{conflict['entity_id']}\n本地：{conflict['local'].get('term', '')} / {conflict['local'].get('description', '')}\n远端：{conflict['remote'].get('term', '')} / {conflict['remote'].get('description', '')}\n\n选择保留哪个版本"
        box = QMessageBox(self); box.setWindowTitle("同步冲突"); box.setText(detail); local = box.addButton("保留本地", QMessageBox.ButtonRole.AcceptRole); remote = box.addButton("采用远端", QMessageBox.ButtonRole.DestructiveRole); box.addButton("稍后处理", QMessageBox.ButtonRole.RejectRole); box.exec()
        clicked = box.clickedButton()
        if clicked is local:
            self.db.resolve_conflict(conflict["conflict_id"], "local")
        elif clicked is remote:
            self.db.resolve_conflict(conflict["conflict_id"], "remote")
        self.sync_status.setText(f"未解决冲突：{len(self.db.list_conflicts())}")


def main() -> None:
    app = QApplication(sys.argv); window = ControlCenter(sys.argv[1] if len(sys.argv) > 1 else "skt-ime.db"); window.show(); sys.exit(app.exec())


if __name__ == "__main__":
    main()

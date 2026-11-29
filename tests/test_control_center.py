import importlib.util
import json
import os
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 is required for control center tests")
class ControlCenterTests(unittest.TestCase):
    def test_cancel_running_collection_discards_response(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QMessageBox
        from apps.control_center.main import ControlCenter

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            window = ControlCenter(str(Path(td) / "local.db"))
            try:
                future = Future()
                self.assertTrue(future.set_running_or_notify_cancel())
                window.collect_ai_future = future
                window.ai_cancel_button.setEnabled(True)
                with patch.object(QMessageBox, "information"):
                    window._cancel_ai_collection()
                self.assertFalse(window.ai_cancel_button.isEnabled())
                future.set_result({"output_text": '[{"term": "cancelled result"}]'})
                with patch.object(QMessageBox, "question") as preview:
                    window._poll_ai_collection()
                preview.assert_not_called()
                self.assertEqual(window.db.list_entries(), [])
            finally:
                window.close()
        app.processEvents()

    def test_collection_applies_requested_scope_count_and_search(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QLineEdit, QMessageBox, QSpinBox
        from apps.control_center.main import ControlCenter, ResponsesClient

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            window = ControlCenter(str(Path(td) / "local.db"))
            try:
                window.db.save_provider({
                    "provider_id": "mock", "name": "Mock",
                    "base_url": "http://127.0.0.1", "model": "demo",
                })
                future = Future()

                def accept_options(dialog):
                    domain, subdomain = [child for child in dialog.children() if isinstance(child, QLineEdit)]
                    domain.setText("Signal processing")
                    subdomain.setText("Adaptive filters")
                    dialog.findChild(QSpinBox).setValue(2)
                    dialog.findChild(QCheckBox).setChecked(False)
                    return QDialog.DialogCode.Accepted

                with patch.object(QDialog, "exec", accept_options), \
                     patch("apps.control_center.main.system_secret_store") as secret_store, \
                     patch.object(ResponsesClient, "create_async", return_value=future) as create:
                    secret_store.return_value.get.return_value = "test-key"
                    window._collect_ai()

                self.assertFalse(window.ai_collect_button.isEnabled())
                self.assertIn("Signal processing / Adaptive filters", create.call_args.args[0])
                self.assertIn(" 2 ", create.call_args.args[0])
                self.assertFalse(create.call_args.kwargs["web_search"])
                future.set_result({"output_text": json.dumps([
                    {"term": "Wiener filter"},
                    {"term": "Kalman filter"},
                    {"term": "Least mean squares"},
                ])})
                self.assertEqual(window.db.list_entries(), [])
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as prompt:
                    window._poll_ai_collection()
                self.assertIn("Wiener filter", prompt.call_args.args[2])
                self.assertNotIn("Least mean squares", prompt.call_args.args[2])
                self.assertEqual({entry["term"] for entry in window.db.list_entries()}, {"Wiener filter", "Kalman filter"})
            finally:
                window.close()
        app.processEvents()

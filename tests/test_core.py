import json
import tempfile
import unittest
from concurrent.futures import Future
from contextlib import ExitStack, closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from pathlib import Path
from unittest.mock import patch

from skt_ime.core import CorpusDB, ResponsesClient, SyncStore, extract_vocabulary_candidates, parse_file, segment_confirmed_text
from skt_ime.service import LocalService
from skt_ime.secrets import EnvironmentSecretStore


class CoreTests(unittest.TestCase):
    def test_import_preview_and_rime_export(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            db = stack.enter_context(closing(CorpusDB(Path(td) / "skt.db")))
            src = Path(td) / "terms.md"
            src.write_text("# 电磁仿真\n- FDFD\n- FDTD\n", encoding="utf-8")
            preview = db.preview(parse_file(src), "file_import", src.name)
            self.assertEqual((preview.total, len(preview.valid)), (2, 2))
            self.assertEqual(db.import_confirmed(preview), 2)
            self.assertEqual(db.list_entries("FDFD")[0]["term"], "FDFD")
            invalid = db.preview([{"term": "坏权重", "weight": "abc"}], "file_import", "bad.json")
            self.assertEqual(len(invalid.invalid), 1)
            entry_id = db.db.execute("SELECT id FROM corpus_entries WHERE term='FDFD'").fetchone()[0]
            self.assertTrue(db.update_entry(entry_id, pinyin="f d f d", weight=120))
            self.assertEqual(db.entry_payload(entry_id)["weight"], 120.0)
            duplicate = db.preview(parse_file(src), "file_import", src.name)
            self.assertEqual(len(duplicate.updates), 2)
            self.assertEqual(db.import_confirmed(duplicate), 2)
            out = Path(td) / "skt.dict.yaml"; db.export_rime_dict(out)
            self.assertIn("FDFD", out.read_text(encoding="utf-8"))
            exported = Path(td) / "corpus.json"; db.export_entries(exported)
            self.assertEqual(json.loads(exported.read_text(encoding="utf-8"))["entries"][0]["term"], "FDFD")

    def test_sync_events_are_readable(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            store = SyncStore(td, "device-a")
            event = store.append("corpus_entry", "upsert", {"term": "FDFD"})
            self.assertEqual(store.read_all(), [event])
            manifest = json.loads((Path(td) / "manifest.json").read_text(encoding="utf-8"))
            self.assertIn("device-a", manifest["devices"])
            self.assertTrue((Path(td) / "schema" / "version.json").exists())
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db", "device-a")))
            snapshot = store.write_snapshot(db)
            self.assertIn("corpus", json.loads(snapshot.read_text(encoding="utf-8")))

    def test_learning_and_idempotent_merge(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            source = SyncStore(Path(td) / "sync", "device-a")
            source.append("corpus_entry", "upsert", {"id": "x", "term": "CUDA"})
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db")))
            self.assertEqual(source.merge_into(db)["applied"], 1)
            self.assertEqual(source.merge_into(db)["applied"], 0)
            db.record_commit(["哪里", "哪里", "常用"])
            self.assertGreater(db.personal_score("常用", ["哪里", "哪里"], 0), db.personal_score("那里", ["哪里", "哪里"], 0))

    def test_sync_updates_and_conflicts_are_retained(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            root = Path(td) / "sync"
            source = SyncStore(root, "device-a")
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db", "device-b")))
            source.append("corpus_entry", "upsert", {"id": "x", "term": "CUDA", "pinyin": "", "category": "GPU", "aliases": [], "tags": [], "weight": 100, "description": "old", "source_type": "sync", "revision": 0, "updated_at": "2026-01-01T00:00:00+00:00"})
            self.assertEqual(source.merge_into(db)["applied"], 1)
            source.append("corpus_entry", "upsert", {"id": "x", "term": "CUDA", "pinyin": "", "category": "GPU", "aliases": ["cuda"], "tags": [], "weight": 110, "description": "new", "source_type": "sync", "revision": 1, "updated_at": "2026-01-02T00:00:00+00:00"})
            self.assertEqual(source.merge_into(db)["conflicts"], 0)
            row = db.entry_payload("x")
            self.assertEqual((row["weight"], row["description"], row["aliases"]), (110.0, "new", ["cuda"]))
            source.append("corpus_entry", "upsert", {"id": "x", "term": "CUDA", "pinyin": "", "category": "GPU", "aliases": [], "tags": [], "weight": 120, "description": "concurrent", "source_type": "sync", "revision": 1, "updated_at": "2026-01-02T00:00:00+00:00"})
            self.assertEqual(source.merge_into(db)["conflicts"], 1)
            conflicts = db.list_conflicts()
            self.assertEqual(len(conflicts), 1)
            self.assertTrue(db.resolve_conflict(conflicts[0]["conflict_id"], "remote"))
            self.assertEqual(db.entry_payload("x")["description"], "concurrent")
            self.assertEqual(db.list_conflicts(), [])

    def test_punctuation_mapping(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db")))
            db.set_punctuation_rule(",", "chinese", "，")
            self.assertEqual(db.punctuation(",", "chinese"), "，")
            self.assertEqual(db.export_punctuation()[0]["output"], "，")
            rule_id = db.export_punctuation()[0]["rule_id"]
            self.assertTrue(db.delete_punctuation_rule(rule_id))
            self.assertIsNone(db.punctuation(",", "chinese"))

    def test_sync_learning_punctuation_and_settings(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            source = stack.enter_context(closing(LocalService(Path(td) / "source.db", Path(td) / "sync", "source", secret_store=EnvironmentSecretStore())))
            source.dispatch("POST", "/settings", {"learning_enabled": False})
            source.dispatch("POST", "/learning/commit", {"terms": ["不会记录"]})
            source.dispatch("POST", "/settings", {"learning_enabled": True})
            source.dispatch("POST", "/learning/commit", {"terms": ["CUDA", "加速"]})
            source.dispatch("POST", "/punctuation/set", {"key": ",", "mode": "chinese", "output": "，"})
            target = stack.enter_context(closing(CorpusDB(Path(td) / "target.db", "target")))
            result = source.sync.merge_into(target)
            self.assertGreaterEqual(result["applied"], 4)
            self.assertEqual(target.punctuation(",", "chinese"), "，")
            self.assertEqual(target.export_learning()["unigrams"][0]["count"], 1)
            self.assertTrue(target.get_setting("learning_enabled"))

    def test_provider_config_excludes_api_key(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db")))
            db.save_provider({"provider_id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "model", "is_default": True})
            providers = db.list_providers()
            self.assertEqual(providers[0]["provider_id"], "openai")
            self.assertNotIn("api_key", providers[0])

    def test_preference_snapshot(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            db = stack.enter_context(closing(CorpusDB(Path(td) / "local.db")))
            db.record_commit(["哪里", "哪里"])
            path = Path(td) / "prefs.tsv"
            db.export_preference_snapshot(path)
            self.assertIn("\t哪里\t2", path.read_text(encoding="utf-8"))

    def test_device_identity_persists(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            path = Path(td) / "local.db"
            with closing(CorpusDB(path)) as first:
                first_id = first.device_id
            second = stack.enter_context(closing(CorpusDB(path)))
            self.assertEqual(first_id, second.device_id)

    def test_local_service_dispatch(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            service = stack.enter_context(closing(LocalService(Path(td) / "local.db", Path(td) / "sync", "device-a", secret_store=EnvironmentSecretStore())))
            self.assertEqual(service.dispatch("GET", "/health", {})[0], 200)
            self.assertTrue(service.dispatch("GET", "/settings", {})[1]["settings"]["learning_enabled"])
            self.assertFalse(service.dispatch("POST", "/settings", {"learning_enabled": False})[1]["settings"]["learning_enabled"])
            status, result = service.dispatch("POST", "/corpus/import", {"entries": [{"term": "CUDA"}]})
            self.assertEqual((status, result["imported"]), (200, 1))
            self.assertEqual(service.dispatch("GET", "/corpus?q=CUDA", {})[1]["entries"][0]["term"], "CUDA")
            self.assertEqual(len(service.sync.read_all()), 2)
            entry_id = service.db.db.execute("SELECT id FROM corpus_entries WHERE term='CUDA'").fetchone()[0]
            self.assertEqual(service.dispatch("POST", "/corpus/delete", {"id": entry_id})[0], 200)
            self.assertEqual(service.sync.read_all()[-1]["operation"], "delete")
            status, _ = service.dispatch("POST", "/ai/providers", {"provider_id": "qwen", "name": "Qwen", "base_url": "https://example.invalid/v1", "model": "qwen", "is_default": True})
            self.assertEqual(status, 200)
            self.assertEqual(service.dispatch("GET", "/ai/providers", {})[1]["providers"][0]["provider_id"], "qwen")
            self.assertEqual(service.dispatch("POST", "/ai/providers/default", {"provider_id": "qwen"})[0], 200)
            status, result = service.dispatch("POST", "/ai/test", {"provider_id": "qwen"})
            self.assertEqual((status, result["status"]), (200, "ready"))
            self.assertEqual(service.dispatch("POST", "/ai/request", {"provider_id": "qwen", "input": "ping"})[1]["error"], "api_key_not_configured")
            service.secrets.set("qwen", "temporary")
            self.assertEqual(service.dispatch("POST", "/ai/providers/delete", {"provider_id": "qwen"})[0], 200)
            self.assertEqual(service.dispatch("GET", "/sync/conflicts", {})[1]["conflicts"], [])
            service.dispatch("POST", "/settings", {"learning_enabled": True})
            self.assertEqual(service.dispatch("POST", "/learning/commit", {"terms": ["CUDA", "加速"]})[1]["recorded"], 2)
            self.assertEqual(service.dispatch("POST", "/learning/commit", {"text": "哪里CUDA"})[1]["recorded"], 3)
            self.assertEqual(service.dispatch("POST", "/punctuation/set", {"key": ",", "mode": "chinese", "output": "，"})[0], 200)
            self.assertEqual(service.dispatch("GET", "/punctuation", {})[1]["rules"][0]["output"], "，")
            service.db.record_commit(["哪里", "哪里"])
            self.assertEqual(service.dispatch("GET", "/learning/export", {})[1]["unigrams"][0]["count"], 2)
            self.assertTrue(service.dispatch("POST", "/learning/clear", {})[1]["cleared"])
            self.assertEqual(service.sync.read_all()[-1]["operation"], "reset")

    def test_service_refreshes_rime_artifacts(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            dictionary = Path(td) / "skt.dict.yaml"
            snapshot = Path(td) / "prefs.tsv"
            service = stack.enter_context(closing(LocalService(Path(td) / "local.db", device_id="device", secret_store=EnvironmentSecretStore(), rime_dict_path=dictionary, prefs_snapshot_path=snapshot)))
            service.dispatch("POST", "/corpus/import", {"entries": [{"term": "CUDA", "pinyin": "cuda"}]})
            self.assertIn("CUDA", dictionary.read_text(encoding="utf-8"))
            service.dispatch("POST", "/learning/commit", {"terms": ["CUDA"]})
            self.assertIn("CUDA", snapshot.read_text(encoding="utf-8"))

    def test_local_service_ai_request(self):
        received = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received["get_path"] = self.path
                raw = json.dumps({"data": [{"id": "demo-model"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                raw = json.dumps({"output_text": "mock response"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            service = stack.enter_context(closing(LocalService(Path(td) / "local.db", device_id="device", secret_store=EnvironmentSecretStore())))
            service.dispatch("POST", "/ai/providers", {"provider_id": "mock", "name": "Mock", "base_url": f"http://127.0.0.1:{server.server_port}/v1", "model": "demo"})
            service.secrets.set("mock", "secret")
            status, result = service.dispatch("POST", "/ai/request", {"provider_id": "mock", "input": "ping", "web_search": True})
            self.assertEqual((status, result["status"]), (200, "ok"))
            self.assertEqual(received["body"]["tools"], [{"type": "web_search"}])
            status, models = service.dispatch("POST", "/ai/models", {"provider_id": "mock"})
            self.assertEqual((status, models["models"][0]["id"]), (200, "demo-model"))
            custom_client = ResponsesClient(f"http://127.0.0.1:{server.server_port}/v1", "secret", "demo", endpoint="/custom/responses")
            custom_client.list_models()
            self.assertEqual(received["get_path"], "/v1/models")
            service.db.save_provider({"provider_id": "mock", "name": "Mock", "base_url": f"http://127.0.0.1:{server.server_port}/v1", "model": "demo", "capabilities": {"web_search": False, "temperature": False, "max_output_tokens": False}})
            service.dispatch("POST", "/ai/request", {"provider_id": "mock", "input": "capability ping", "web_search": True})
            self.assertNotIn("tools", received["body"])
            status, queued = service.dispatch("POST", "/ai/request", {"provider_id": "mock", "input": "async ping", "async": True})
            self.assertEqual((status, queued["status"]), (202, "queued"))
            job_status, job = service.dispatch("GET", "/ai/jobs/" + queued["job_id"], {})
            self.assertEqual(job_status, 200)
            for _ in range(20):
                if job["status"] == "ok":
                    break
                import time
                time.sleep(0.01)
                _, job = service.dispatch("GET", "/ai/jobs/" + queued["job_id"], {})
            self.assertEqual(job["status"], "ok")
            self.assertEqual(service.dispatch("POST", "/ai/jobs/" + queued["job_id"] + "/cancel", {})[0], 200)
        server.shutdown()
        server.server_close()

    def test_cancel_running_ai_job_hides_result(self):
        future = Future()
        self.assertTrue(future.set_running_or_notify_cancel())
        secrets = EnvironmentSecretStore(prefix="SKT_TEST_CANCEL_")
        secrets.set("mock", "test-key")
        self.addCleanup(secrets.delete, "mock")
        with tempfile.TemporaryDirectory() as td, closing(LocalService(Path(td) / "local.db", secret_store=secrets)) as service:
            service.db.save_provider({"provider_id": "mock", "name": "Mock", "base_url": "http://127.0.0.1", "model": "demo"})
            with patch.object(ResponsesClient, "create_async", return_value=future):
                status, request = service.dispatch("POST", "/ai/request", {"provider_id": "mock", "async": True})
            self.assertEqual(status, 202)
            route = f"/ai/jobs/{request['job_id']}"
            self.assertEqual(service.dispatch("GET", route, {})[1]["status"], "pending")
            self.assertEqual(service.dispatch("POST", route + "/cancel", {})[1]["status"], "cancelled")
            self.assertEqual(service.dispatch("GET", route, {})[1]["status"], "cancelled")
            future.set_result({"output_text": "discard this response"})
            self.assertEqual(service.dispatch("GET", route, {}), (200, {"status": "cancelled", "job_id": request["job_id"]}))
            self.assertEqual(service.dispatch("POST", route + "/cancel", {})[1]["status"], "cancelled")

    def test_json_formats(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "terms.json"
            p.write_text(json.dumps({"entries": [{"term": "CUDA"}]}), encoding="utf-8")
            self.assertEqual(parse_file(p)[0]["term"], "CUDA")

    def test_confirmed_text_segmentation(self):
        self.assertEqual(segment_confirmed_text("哪里CUDA 2026!"), ["哪", "里", "CUDA", "2026"])

    def test_responses_output_and_citations(self):
        response = {"output": [{"type": "message", "content": [{
            "type": "output_text", "text": "FDFD",
            "annotations": [{"type": "url_citation", "url": "https://example.test"}],
        }]}]}
        self.assertEqual(ResponsesClient.output_text(response), "FDFD")
        self.assertEqual(len(ResponsesClient.citations(response)), 1)

    def test_vocabulary_candidates_require_review(self):
        response = {"output_text": "[{\"term\":\"FDFD\",\"category\":\"电磁仿真\"}]", "output": [{"content": [{"annotations": [{"type": "url_citation", "url": "https://example.test/fdfd"}]}]}]}
        candidates = extract_vocabulary_candidates(response)
        self.assertEqual(candidates[0]["term"], "FDFD")
        self.assertTrue(candidates[0]["verified_by_search"])
        unverified = extract_vocabulary_candidates({"output_text": "[{\"term\":\"CUDA\",\"source_url\":\"https://model.example\"}]"})
        self.assertFalse(unverified[0]["verified_by_search"])

    def test_responses_client_payload_and_async(self):
        received = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received["path"] = self.path
                received["auth"] = self.headers.get("Authorization")
                received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                raw = json.dumps({"output_text": "ok"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = ResponsesClient(f"http://127.0.0.1:{server.server_port}/v1", "secret", "demo", headers={"X-Test": "1"})
            result = client.create_async("ping", web_search=True, temperature=0.2).result(timeout=2)
            self.assertEqual(result["output_text"], "ok")
            self.assertEqual(received["path"], "/v1/responses")
            self.assertEqual(received["auth"], "Bearer secret")
            self.assertEqual(received["body"]["tools"], [{"type": "web_search"}])
            self.assertEqual(received["body"]["temperature"], 0.2)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import argparse
import json
import time
import uuid
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlparse

from .core import CorpusDB, ResponsesClient, SyncStore, extract_vocabulary_candidates, parse_file, segment_confirmed_text
from .secrets import SecretStore, system_secret_store


class LocalService:
    def __init__(self, db_path: str | Path, sync_path: str | Path | None = None, device_id: str = "local", secret_store: SecretStore | None = None, rime_dict_path: str | Path | None = None, prefs_snapshot_path: str | Path | None = None):
        self.db = CorpusDB(db_path, device_id)
        self.sync = SyncStore(sync_path, self.db.device_id) if sync_path else None
        self.secrets = secret_store or system_secret_store()
        self.rime_dict_path = Path(rime_dict_path) if rime_dict_path else None
        self.prefs_snapshot_path = Path(prefs_snapshot_path) if prefs_snapshot_path else None
        self.ai_jobs: dict[str, Future | None] = {}
        self.ai_jobs_lock = Lock()
        self.refresh_native_artifacts()

    def close(self) -> None:
        self.db.close()

    def refresh_native_artifacts(self) -> None:
        if self.rime_dict_path:
            self.db.export_rime_dict(self.rime_dict_path)
        if self.prefs_snapshot_path:
            self.db.export_preference_snapshot(self.prefs_snapshot_path)

    @staticmethod
    def _request_options(provider: dict, requested_web_search: bool) -> tuple[bool, int | None, float | None]:
        capabilities = provider.get("capabilities") or {}
        return (requested_web_search and capabilities.get("web_search", True),
                provider["max_output_tokens"] if capabilities.get("max_output_tokens", True) else None,
                provider["temperature"] if capabilities.get("temperature", True) else None)

    def dispatch(self, method: str, path: str, body: dict) -> tuple[int, dict]:
        route = urlparse(path).path
        query = parse_qs(urlparse(path).query)
        if method == "GET" and route == "/health":
            return 200, {"status": "ok", "service": "skt-ime"}
        if method == "GET" and route == "/settings":
            return 200, {"settings": {"learning_enabled": self.db.get_setting("learning_enabled", True), "ai_enabled": self.db.get_setting("ai_enabled", True)}}
        if method == "GET" and route == "/corpus":
            values = lambda key: query.get(key, [""])[0]
            return 200, {"entries": self.db.list_entries(values("q"), values("category"), values("tag"))}
        if method == "POST" and route == "/settings":
            for key in ("learning_enabled", "ai_enabled"):
                if key in body:
                    self.db.set_setting(key, bool(body[key]))
                    if self.sync:
                        self.sync.append("setting", "set", {"key": key, "value": bool(body[key])})
            return 200, {"settings": {"learning_enabled": self.db.get_setting("learning_enabled", True), "ai_enabled": self.db.get_setting("ai_enabled", True)}}
        if method == "GET" and route == "/ai/providers":
            return 200, {"providers": self.db.list_providers()}
        if method == "POST" and route == "/ai/providers":
            self.db.save_provider(body)
            return 200, {"provider_id": body["provider_id"]}
        if method == "POST" and route == "/ai/providers/default":
            if not self.db.set_default_provider(str(body.get("provider_id", ""))):
                return 404, {"error": "provider_not_found"}
            return 200, {"default_provider_id": body["provider_id"]}
        if method == "POST" and route == "/ai/providers/delete":
            provider_id = str(body.get("provider_id", ""))
            if not self.db.delete_provider(provider_id):
                return 404, {"error": "provider_not_found"}
            self.secrets.delete(provider_id)
            return 200, {"deleted_provider_id": provider_id}
        if method == "POST" and route == "/ai/test":
            provider_id = body.get("provider_id")
            provider = next((p for p in self.db.list_providers() if p["provider_id"] == provider_id), None)
            if not provider:
                return 404, {"status": "error", "error": "provider_not_found"}
            if not provider["base_url"].startswith(("http://", "https://")):
                return 400, {"status": "error", "error": "invalid_base_url"}
            started = time.monotonic()
            return 200, {"status": "ready", "provider_id": provider_id, "model": provider["model"], "elapsed_ms": round((time.monotonic() - started) * 1000, 2), "message": "configuration accepted; network call requires a stored API key"}
        if method == "POST" and route == "/ai/models":
            provider_id = str(body.get("provider_id", ""))
            provider = next((p for p in self.db.list_providers() if p["provider_id"] == provider_id), None)
            if not provider:
                return 404, {"error": "provider_not_found"}
            api_key = self.secrets.get(provider_id)
            if not api_key:
                return 400, {"error": "api_key_not_configured"}
            try:
                models = ResponsesClient(provider["base_url"], api_key, provider["model"], provider["endpoint"], provider["timeout_seconds"], provider["headers"]).list_models()
            except Exception as exc:
                return 502, {"error": "models_endpoint_unavailable", "message": str(exc)[:300]}
            return 200, {"models": models}
        if method == "POST" and route == "/ai/collect/preview":
            response = body.get("response")
            if not isinstance(response, dict):
                return 400, {"error": "response_object_required"}
            candidates = extract_vocabulary_candidates(response)
            return 200, {"candidates": candidates, "count": len(candidates), "requires_confirmation": True}
        if method == "POST" and route == "/ai/request":
            if not self.db.get_setting("ai_enabled", True):
                return 200, {"status": "disabled"}
            provider_id = body.get("provider_id")
            provider = next((p for p in self.db.list_providers() if p["provider_id"] == provider_id), None)
            if not provider:
                return 404, {"status": "error", "error": "provider_not_found"}
            api_key = self.secrets.get(provider_id)
            if not api_key:
                return 400, {"status": "error", "error": "api_key_not_configured"}
            client = ResponsesClient(provider["base_url"], api_key, provider["model"], provider["endpoint"], provider["timeout_seconds"], provider["headers"])
            use_web_search, max_output_tokens, temperature = self._request_options(provider, bool(body.get("web_search")))
            if bool(body.get("async")):
                job_id = str(uuid.uuid4())
                future = client.create_async(str(body.get("input", "")), web_search=use_web_search, max_output_tokens=max_output_tokens, temperature=temperature)
                with self.ai_jobs_lock:
                    self.ai_jobs[job_id] = future
                return 202, {"status": "queued", "job_id": job_id}
            try:
                response = client.create(str(body.get("input", "")), web_search=use_web_search, max_output_tokens=max_output_tokens, temperature=temperature)
            except Exception as exc:
                return 502, {"status": "error", "error": "provider_request_failed", "message": str(exc)[:300]}
            return 200, {"status": "ok", "response": response}
        if method == "GET" and route.startswith("/ai/jobs/"):
            job_id = route.rsplit("/", 1)[-1]
            with self.ai_jobs_lock:
                if job_id not in self.ai_jobs:
                    return 404, {"error": "job_not_found"}
                future = self.ai_jobs[job_id]
                if future is None:
                    return 200, {"status": "cancelled", "job_id": job_id}
                if not future.done():
                    return 200, {"status": "pending", "job_id": job_id}
            try:
                return 200, {"status": "ok", "job_id": job_id, "response": future.result()}
            except Exception as exc:
                return 200, {"status": "error", "job_id": job_id, "error": "provider_request_failed", "message": str(exc)[:300]}
        if method == "POST" and route.startswith("/ai/jobs/") and route.endswith("/cancel"):
            job_id = route.split("/")[-2]
            with self.ai_jobs_lock:
                if job_id not in self.ai_jobs:
                    return 404, {"error": "job_not_found"}
                future = self.ai_jobs[job_id]
                if future is None:
                    return 200, {"status": "cancelled", "job_id": job_id}
                if future.done():
                    return 200, {"status": "completed", "job_id": job_id}
                self.ai_jobs[job_id] = None
            future.cancel()
            return 200, {"status": "cancelled", "job_id": job_id}
        if method == "POST" and route == "/corpus/preview":
            source = Path(body["path"])
            preview = self.db.preview(parse_file(source), body.get("source_type", "file_import"), source.name)
            return 200, {"total": preview.total, "valid": preview.valid, "updates": preview.updates, "duplicates": preview.duplicates, "invalid": preview.invalid}
        if method == "POST" and route == "/corpus/import":
            preview = self.db.preview(body.get("entries", []), body.get("source_type", "manual"), body.get("source_name", "api"))
            imported = self.db.import_confirmed(preview)
            self.refresh_native_artifacts()
            if self.sync:
                for item in preview.valid + preview.updates:
                    payload = self.db.entry_payload(item["id"])
                    if payload:
                        payload.pop("device_id", None)
                        self.sync.append("corpus_entry", "upsert", payload)
            return 200, {"imported": imported, "total": preview.total}
        if method == "POST" and route == "/corpus/export-rime":
            self.db.export_rime_dict(body["path"])
            return 200, {"exported": body["path"]}
        if method == "POST" and route == "/corpus/export":
            self.db.export_entries(body["path"])
            return 200, {"exported": body["path"]}
        if method == "POST" and route == "/corpus/delete":
            entry_id = str(body.get("id", ""))
            if not self.db.delete_entry(entry_id):
                return 404, {"error": "entry_not_found"}
            self.refresh_native_artifacts()
            if self.sync:
                payload = self.db.entry_payload(entry_id) or {"id": entry_id, "status": "deleted"}
                self.sync.append("corpus_entry", "delete", {"id": entry_id, "status": "deleted", "revision": payload.get("revision", 0), "updated_at": payload.get("updated_at", "")})
            return 200, {"deleted": entry_id}
        if method == "POST" and route == "/learning/commit":
            if not self.db.get_setting("learning_enabled", True):
                return 200, {"recorded": 0, "disabled": True}
            terms = [str(x) for x in body.get("terms", [])] if "terms" in body else segment_confirmed_text(str(body.get("text", "")))
            self.db.record_commit(terms)
            self.refresh_native_artifacts()
            if self.sync:
                self.sync.append("learning", "delta", {"terms": terms})
            return 200, {"recorded": len(terms)}
        if method == "GET" and route == "/learning/export":
            return 200, self.db.export_learning()
        if method == "POST" and route == "/learning/clear":
            self.db.clear_learning()
            if self.sync:
                self.sync.append("learning", "reset", {})
            return 200, {"cleared": True}
        if method == "POST" and route == "/punctuation/set":
            rule_id = self.db.set_punctuation_rule(str(body.get("key", "")), str(body.get("mode", "chinese")), str(body.get("output", "")), bool(body.get("paired", False)), str(body.get("rule_id", "")) or None)
            if self.sync:
                self.sync.append("punctuation_rule", "upsert", {"rule_id": rule_id, "key": body.get("key", ""), "mode": body.get("mode", "chinese"), "output": body.get("output", ""), "paired": bool(body.get("paired", False))})
            return 200, {"rule_id": rule_id}
        if method == "GET" and route == "/punctuation":
            return 200, {"rules": self.db.export_punctuation()}
        if method == "POST" and route == "/punctuation/import":
            rules = body.get("rules", [])
            if not isinstance(rules, list):
                return 400, {"error": "rules_array_required"}
            for rule in rules:
                if not isinstance(rule, dict) or not rule.get("key") or not rule.get("output"):
                    continue
                rule_id = self.db.set_punctuation_rule(str(rule["key"]), str(rule.get("mode", "chinese")), str(rule["output"]), bool(rule.get("paired", False)), str(rule.get("rule_id", "")) or None)
                if self.sync:
                    self.sync.append("punctuation_rule", "upsert", {"rule_id": rule_id, "key": rule["key"], "mode": rule.get("mode", "chinese"), "output": rule["output"], "paired": bool(rule.get("paired", False))})
            return 200, {"rules": self.db.export_punctuation()}
        if method == "POST" and route == "/punctuation/delete":
            rule_id = str(body.get("rule_id", ""))
            if not self.db.delete_punctuation_rule(rule_id):
                return 404, {"error": "rule_not_found"}
            if self.sync:
                self.sync.append("punctuation_rule", "delete", {"rule_id": rule_id})
            return 200, {"deleted": rule_id}
        if method == "POST" and route == "/sync/append":
            if not self.sync:
                return 409, {"error": "sync_not_configured"}
            event = self.sync.append(body["entity_type"], body["operation"], body.get("payload", {}))
            return 200, event
        if method == "POST" and route == "/sync/merge":
            if not self.sync:
                return 409, {"error": "sync_not_configured"}
            result = self.sync.merge_into(self.db)
            self.sync.write_snapshot(self.db)
            self.refresh_native_artifacts()
            return 200, result
        if method == "GET" and route == "/sync/conflicts":
            return 200, {"conflicts": self.db.list_conflicts()}
        if method == "POST" and route == "/sync/conflicts/resolve":
            try:
                resolved = self.db.resolve_conflict(str(body.get("conflict_id", "")), str(body.get("resolution", "")))
            except ValueError as exc:
                return 400, {"error": str(exc)}
            if not resolved:
                return 404, {"error": "conflict_not_found"}
            return 200, {"resolved": True}
        return 404, {"error": "not_found"}


def make_handler(service: LocalService):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            status, payload = service.dispatch("GET", self.path, {})
            self._send(status, payload)

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                status, payload = service.dispatch("POST", self.path, body)
            except (ValueError, KeyError, json.JSONDecodeError, OSError) as exc:
                status, payload = 400, {"error": type(exc).__name__, "message": str(exc)}
            self._send(status, payload)

        def log_message(self, *_args) -> None:
            return

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="skt-ime.db")
    parser.add_argument("--sync")
    parser.add_argument("--device-id", default="local")
    parser.add_argument("--rime-dict")
    parser.add_argument("--prefs-snapshot")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    service = LocalService(args.db, args.sync, args.device_id, rime_dict_path=args.rime_dict, prefs_snapshot_path=args.prefs_snapshot)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(service))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close(); service.close()


if __name__ == "__main__":
    main()

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS corpus_entries(id TEXT PRIMARY KEY, term TEXT NOT NULL,
 pinyin TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '', weight REAL NOT NULL DEFAULT 100,
 description TEXT NOT NULL DEFAULT '', source_type TEXT NOT NULL, source_name TEXT, source_url TEXT,
 status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 0, device_id TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS corpus_term_active ON corpus_entries(term) WHERE status='active';
CREATE TABLE IF NOT EXISTS corpus_aliases(entry_id TEXT NOT NULL, alias TEXT NOT NULL, PRIMARY KEY(entry_id,alias), FOREIGN KEY(entry_id) REFERENCES corpus_entries(id));
CREATE TABLE IF NOT EXISTS corpus_tags(entry_id TEXT NOT NULL, tag TEXT NOT NULL, PRIMARY KEY(entry_id,tag), FOREIGN KEY(entry_id) REFERENCES corpus_entries(id));
CREATE TABLE IF NOT EXISTS unigram_counts(term TEXT PRIMARY KEY,count INTEGER NOT NULL,last_used_at TEXT);
CREATE TABLE IF NOT EXISTS ngram_counts(gram_size INTEGER NOT NULL,gram_key TEXT NOT NULL,count INTEGER NOT NULL,last_used_at TEXT,PRIMARY KEY(gram_size,gram_key));
CREATE TABLE IF NOT EXISTS punctuation_rules(rule_id TEXT PRIMARY KEY,key TEXT NOT NULL,mode TEXT NOT NULL,output TEXT NOT NULL,paired INTEGER NOT NULL DEFAULT 0,enabled INTEGER NOT NULL DEFAULT 1,updated_at TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sync_events(event_id TEXT PRIMARY KEY,device_id TEXT NOT NULL,sequence INTEGER NOT NULL,entity_type TEXT NOT NULL,operation TEXT NOT NULL,payload_json TEXT NOT NULL,created_at TEXT NOT NULL,schema_version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS applied_events(event_id TEXT PRIMARY KEY,applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_conflicts(conflict_id TEXT PRIMARY KEY,entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,local_json TEXT NOT NULL,remote_json TEXT NOT NULL,resolution TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ai_providers(provider_id TEXT PRIMARY KEY,name TEXT NOT NULL,base_url TEXT NOT NULL,endpoint TEXT NOT NULL DEFAULT '/responses',model TEXT NOT NULL,timeout_seconds REAL NOT NULL DEFAULT 60,max_output_tokens INTEGER,temperature REAL,headers_json TEXT NOT NULL DEFAULT '{}',capabilities_json TEXT NOT NULL DEFAULT '{}',is_default INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,value_json TEXT NOT NULL,updated_at TEXT NOT NULL);
"""


@dataclass
class ImportPreview:
    valid: list[dict[str, Any]]
    duplicates: list[dict[str, Any]]
    invalid: list[dict[str, Any]]
    updates: list[dict[str, Any]]

    @property
    def total(self) -> int:
        return len(self.valid) + len(self.duplicates) + len(self.invalid) + len(self.updates)


class CorpusDB:
    def __init__(self, path: str | Path, device_id: str | None = None):
        self.path = str(path)
        identity_path = Path(self.path).with_name(".skt-ime-device-id")
        if device_id and device_id != "local":
            self.device_id = device_id
        elif identity_path.exists():
            self.device_id = identity_path.read_text(encoding="utf-8").strip()
        else:
            self.device_id = str(uuid.uuid4())
            if self.path != ":memory:":
                identity_path.write_text(self.device_id, encoding="utf-8")
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def set_setting(self, key: str, value: Any) -> None:
        with self.db:
            self.db.execute("INSERT INTO app_settings(key,value_json,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at", (key, json.dumps(value, ensure_ascii=False), utc_now()))

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.db.execute("SELECT value_json FROM app_settings WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row[0])

    def save_provider(self, provider: dict[str, Any]) -> None:
        required = ("provider_id", "name", "base_url", "model")
        if any(not provider.get(key) for key in required):
            raise ValueError("provider_id, name, base_url and model are required")
        with self.db:
            if provider.get("is_default"):
                self.db.execute("UPDATE ai_providers SET is_default=0")
            self.db.execute("INSERT INTO ai_providers(provider_id,name,base_url,endpoint,model,timeout_seconds,max_output_tokens,temperature,headers_json,capabilities_json,is_default,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(provider_id) DO UPDATE SET name=excluded.name,base_url=excluded.base_url,endpoint=excluded.endpoint,model=excluded.model,timeout_seconds=excluded.timeout_seconds,max_output_tokens=excluded.max_output_tokens,temperature=excluded.temperature,headers_json=excluded.headers_json,capabilities_json=excluded.capabilities_json,is_default=excluded.is_default,updated_at=excluded.updated_at", (provider["provider_id"], provider["name"], provider["base_url"].rstrip("/"), provider.get("endpoint", "/responses"), provider["model"], float(provider.get("timeout_seconds", 60)), provider.get("max_output_tokens"), provider.get("temperature"), json.dumps(provider.get("headers", {}), ensure_ascii=False), json.dumps(provider.get("capabilities", {}), ensure_ascii=False), int(bool(provider.get("is_default"))), utc_now()))

    def list_providers(self) -> list[dict[str, Any]]:
        result = []
        for row in self.db.execute("SELECT * FROM ai_providers ORDER BY name"):
            item = dict(row)
            item["headers"] = json.loads(item.pop("headers_json"))
            item["capabilities"] = json.loads(item.pop("capabilities_json"))
            result.append(item)
        return result

    def delete_provider(self, provider_id: str) -> bool:
        with self.db:
            result = self.db.execute("DELETE FROM ai_providers WHERE provider_id=?", (provider_id,))
        return result.rowcount == 1

    def set_default_provider(self, provider_id: str) -> bool:
        with self.db:
            exists = self.db.execute("SELECT 1 FROM ai_providers WHERE provider_id=?", (provider_id,)).fetchone()
            if not exists:
                return False
            self.db.execute("UPDATE ai_providers SET is_default=0")
            self.db.execute("UPDATE ai_providers SET is_default=1 WHERE provider_id=?", (provider_id,))
        return True

    def _normalize(self, item: dict[str, Any], source_type: str, source_name: str) -> dict[str, Any] | None:
        term = str(item.get("term", item.get("text", ""))).strip()
        if not term:
            return None
        tags = item.get("tags", [])
        aliases = item.get("aliases", [])
        if isinstance(tags, str): tags = [tags]
        if isinstance(aliases, str): aliases = [aliases]
        return {"id": str(item.get("id") or uuid.uuid4()), "term": term,
                "pinyin": str(item.get("pinyin", "")).strip(), "aliases": list(aliases),
                "category": str(item.get("category", "")).strip(), "tags": list(tags),
                "weight": float(item.get("weight", 100)), "description": str(item.get("description", "")),
                "source_type": source_type, "source_name": source_name, "source_url": item.get("source_url"),
                "status": str(item.get("status", "active"))}

    def preview(self, items: Iterable[dict[str, Any]], source_type: str, source_name: str) -> ImportPreview:
        valid, duplicates, invalid, updates = [], [], [], []
        seen: set[str] = set()
        for raw in items:
            try:
                item = self._normalize(raw, source_type, source_name)
            except (TypeError, ValueError):
                invalid.append(dict(raw) if isinstance(raw, dict) else {"value": raw})
                continue
            if item is None:
                invalid.append(dict(raw)); continue
            existing = self.db.execute("SELECT id FROM corpus_entries WHERE term=? AND status='active'", (item["term"],)).fetchone()
            if item["term"] in seen:
                duplicates.append(item)
            elif existing:
                item["id"] = existing["id"]; updates.append(item)
            else:
                seen.add(item["term"]); valid.append(item)
        return ImportPreview(valid, duplicates, invalid, updates)

    def import_confirmed(self, preview: ImportPreview) -> int:
        now = utc_now(); count = 0
        with self.db:
            for item in preview.valid:
                self.db.execute("INSERT INTO corpus_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (item["id"], item["term"], item["pinyin"], item["category"], item["weight"], item["description"], item["source_type"], item["source_name"], item["source_url"], item["status"], now, now, 0, self.device_id))
                for alias in item["aliases"]: self.db.execute("INSERT OR IGNORE INTO corpus_aliases VALUES (?,?)", (item["id"], str(alias)))
                for tag in item["tags"]: self.db.execute("INSERT OR IGNORE INTO corpus_tags VALUES (?,?)", (item["id"], str(tag)))
                count += 1
            for item in preview.updates:
                now = utc_now()
                self.db.execute("UPDATE corpus_entries SET pinyin=?,category=?,weight=?,description=?,source_type=?,source_name=?,source_url=?,updated_at=?,revision=revision+1 WHERE id=?",
                    (item["pinyin"], item["category"], item["weight"], item["description"], item["source_type"], item["source_name"], item["source_url"], now, item["id"]))
                self.db.execute("DELETE FROM corpus_aliases WHERE entry_id=?", (item["id"],))
                self.db.execute("DELETE FROM corpus_tags WHERE entry_id=?", (item["id"],))
                for alias in item["aliases"]: self.db.execute("INSERT OR IGNORE INTO corpus_aliases VALUES (?,?)", (item["id"], str(alias)))
                for tag in item["tags"]: self.db.execute("INSERT OR IGNORE INTO corpus_tags VALUES (?,?)", (item["id"], str(tag)))
                count += 1
        return count

    def export_rime_dict(self, path: str | Path) -> None:
        rows = self.db.execute("SELECT term,pinyin,weight FROM corpus_entries WHERE status='active' ORDER BY weight DESC,term").fetchall()
        text = "\n".join(["# SKT-IME personal dictionary", "# encoding: utf-8", "---", "name: skt_ime_personal", "version: '1.0'", "sort: by_weight", "columns:", "  - text", "  - code", "  - weight", "...", ""] + [f"{r['term']}\t{r['pinyin']}\t{r['weight']:g}" for r in rows]) + "\n"
        target = Path(path); tmp = target.with_suffix(target.suffix + ".tmp"); tmp.write_text(text, encoding="utf-8"); tmp.replace(target)

    def export_preference_snapshot(self, path: str | Path) -> None:
        """Write a compact read-only snapshot for the native Rime filter."""
        rows = self.db.execute("SELECT gram_size,gram_key,count FROM ngram_counts UNION ALL SELECT 1,term,count FROM unigram_counts ORDER BY gram_size,gram_key").fetchall()
        snapshot = []
        for row in rows:
            parts = str(row["gram_key"]).split("\u001f")
            context = "\u001f".join(parts[:-1]) if int(row["gram_size"]) > 1 else ""
            term = parts[-1]
            snapshot.append(f"{context}\t{term}\t{row['count']}")
        text = "\n".join(snapshot) + "\n"
        target = Path(path); tmp = target.with_suffix(target.suffix + ".tmp"); tmp.write_text(text, encoding="utf-8"); tmp.replace(target)

    def delete_entry(self, entry_id: str) -> bool:
        with self.db:
            result = self.db.execute("UPDATE corpus_entries SET status='deleted',updated_at=?,revision=revision+1 WHERE id=? AND status!='deleted'", (utc_now(), entry_id))
        return result.rowcount == 1

    def update_entry(self, entry_id: str, *, pinyin: str | None = None, category: str | None = None, weight: float | None = None, description: str | None = None) -> bool:
        existing = self.entry_payload(entry_id)
        if not existing or existing["status"] == "deleted":
            return False
        values = (existing["pinyin"] if pinyin is None else str(pinyin).strip(), existing["category"] if category is None else str(category).strip(), existing["weight"] if weight is None else float(weight), existing["description"] if description is None else str(description), utc_now(), entry_id)
        with self.db:
            result = self.db.execute("UPDATE corpus_entries SET pinyin=?,category=?,weight=?,description=?,updated_at=?,revision=revision+1 WHERE id=? AND status='active'", values)
        return result.rowcount == 1

    def entry_payload(self, entry_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM corpus_entries WHERE id=?", (entry_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["aliases"] = [r[0] for r in self.db.execute("SELECT alias FROM corpus_aliases WHERE entry_id=? ORDER BY alias", (entry_id,))]
        item["tags"] = [r[0] for r in self.db.execute("SELECT tag FROM corpus_tags WHERE entry_id=? ORDER BY tag", (entry_id,))]
        return item

    def list_entries(self, query: str = "", category: str = "", tag: str = "") -> list[dict[str, Any]]:
        pattern = f"%{query}%"
        rows = self.db.execute("SELECT * FROM corpus_entries WHERE status='active' AND term LIKE ? AND (?='' OR category=?) ORDER BY term", (pattern, category, category)).fetchall()
        result = []
        for row in rows:
            item = self.entry_payload(row["id"])
            if item and (not tag or tag in item["tags"]):
                result.append(item)
        return result

    def export_entries(self, path: str | Path) -> None:
        payload = {"entries": self.list_entries()}
        target = Path(path)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)

    def record_commit(self, terms: list[str]) -> None:
        """Record only confirmed terms and adjacent n-grams."""
        if not terms:
            return
        stamp = utc_now()
        with self.db:
            for index, term in enumerate(terms):
                self.db.execute("INSERT INTO unigram_counts(term,count,last_used_at) VALUES(?,?,?) ON CONFLICT(term) DO UPDATE SET count=count+1,last_used_at=excluded.last_used_at", (term, 1, stamp))
                for size in (2, 3):
                    if index + 1 >= size:
                        key = "\u001f".join(terms[index + 1 - size:index + 1])
                        self.db.execute("INSERT INTO ngram_counts(gram_size,gram_key,count,last_used_at) VALUES(?,?,?,?) ON CONFLICT(gram_size,gram_key) DO UPDATE SET count=count+1,last_used_at=excluded.last_used_at", (size, key, 1, stamp))

    def export_learning(self) -> dict[str, Any]:
        return {"unigrams": [dict(row) for row in self.db.execute("SELECT term,count,last_used_at FROM unigram_counts ORDER BY count DESC")], "ngrams": [dict(row) for row in self.db.execute("SELECT gram_size,gram_key,count,last_used_at FROM ngram_counts ORDER BY gram_size, count DESC")]}

    def clear_learning(self) -> None:
        with self.db:
            self.db.execute("DELETE FROM unigram_counts")
            self.db.execute("DELETE FROM ngram_counts")

    def list_conflicts(self, unresolved_only: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM sync_conflicts"
        if unresolved_only:
            query += " WHERE resolution IS NULL"
        query += " ORDER BY created_at DESC"
        result = []
        for row in self.db.execute(query):
            item = dict(row)
            item["local"] = json.loads(item.pop("local_json"))
            item["remote"] = json.loads(item.pop("remote_json"))
            result.append(item)
        return result

    def resolve_conflict(self, conflict_id: str, resolution: str) -> bool:
        if resolution not in {"local", "remote"}:
            raise ValueError("resolution must be local or remote")
        row = self.db.execute("SELECT * FROM sync_conflicts WHERE conflict_id=? AND resolution IS NULL", (conflict_id,)).fetchone()
        if not row:
            return False
        if resolution == "remote":
            remote = json.loads(row["remote_json"])
            entry_id = str(remote.get("id", row["entity_id"]))
            existing = self.entry_payload(entry_id)
            if existing:
                with self.db:
                    self.db.execute("UPDATE corpus_entries SET term=?,pinyin=?,category=?,weight=?,description=?,source_type=?,source_name=?,source_url=?,status=?,updated_at=?,revision=? WHERE id=?", (remote.get("term", existing["term"]), remote.get("pinyin", ""), remote.get("category", ""), float(remote.get("weight", 100)), remote.get("description", ""), remote.get("source_type", "sync"), remote.get("source_name"), remote.get("source_url"), remote.get("status", "active"), remote.get("updated_at", utc_now()), int(remote.get("revision", existing.get("revision", 0))), entry_id))
                    self.db.execute("DELETE FROM corpus_aliases WHERE entry_id=?", (entry_id,))
                    self.db.execute("DELETE FROM corpus_tags WHERE entry_id=?", (entry_id,))
                    for alias in remote.get("aliases", []):
                        self.db.execute("INSERT OR IGNORE INTO corpus_aliases VALUES (?,?)", (entry_id, str(alias)))
                    for tag in remote.get("tags", []):
                        self.db.execute("INSERT OR IGNORE INTO corpus_tags VALUES (?,?)", (entry_id, str(tag)))
        with self.db:
            self.db.execute("UPDATE sync_conflicts SET resolution=? WHERE conflict_id=?", (resolution, conflict_id))
        return True

    def personal_score(self, term: str, context: list[str], base_score: float, alpha: float = 1.0, beta: float = 0.25, gamma: float = 0.5) -> float:
        """Score a candidate with trigram/bigram backoff and smoothed unigram frequency."""
        context = context[-2:]
        counts = []
        for size in (3, 2):
            if len(context) + 1 >= size:
                key = "\u001f".join((context + [term])[-size:])
                row = self.db.execute("SELECT count FROM ngram_counts WHERE gram_size=? AND gram_key=?", (size, key)).fetchone()
                counts.append(int(row[0]) if row else 0)
                if row:
                    break
        context_count = counts[0] if counts else 0
        row = self.db.execute("SELECT count FROM unigram_counts WHERE term=?", (term,)).fetchone()
        personal = int(row[0]) if row else 0
        return base_score + alpha * __import__("math").log1p(context_count) + gamma * __import__("math").log1p(personal) + beta * (1.0 if personal else 0.0)

    def set_punctuation_rule(self, key: str, mode: str, output: str, paired: bool = False, rule_id: str | None = None) -> str:
        rule_id = rule_id or str(uuid.uuid4())
        with self.db:
            self.db.execute("INSERT INTO punctuation_rules(rule_id,key,mode,output,paired,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(rule_id) DO UPDATE SET key=excluded.key,mode=excluded.mode,output=excluded.output,paired=excluded.paired,updated_at=excluded.updated_at,revision=punctuation_rules.revision+1", (rule_id, key, mode, output, int(paired), utc_now()))
        return rule_id

    def delete_punctuation_rule(self, rule_id: str) -> bool:
        with self.db:
            result = self.db.execute("UPDATE punctuation_rules SET enabled=0,updated_at=?,revision=revision+1 WHERE rule_id=? AND enabled=1", (utc_now(), rule_id))
        return result.rowcount == 1

    def punctuation(self, key: str, mode: str) -> str | None:
        row = self.db.execute("SELECT output FROM punctuation_rules WHERE key=? AND mode=? AND enabled=1 ORDER BY revision DESC LIMIT 1", (key, mode)).fetchone()
        return str(row[0]) if row else None

    def export_punctuation(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.db.execute("SELECT rule_id,key,mode,output,paired,enabled,updated_at,revision FROM punctuation_rules ORDER BY key,mode")]


def parse_file(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path); text = p.read_text(encoding="utf-8"); ext = p.suffix.lower()
    if ext == ".json":
        data = json.loads(text); return data.get("entries", data) if isinstance(data, dict) else data
    if ext == ".jsonl": return [json.loads(line) for line in text.splitlines() if line.strip()]
    if ext in {".csv", ".tsv"}:
        return list(csv.DictReader(text.splitlines(), delimiter="\t" if ext == ".tsv" else ","))
    if ext == ".txt": return [{"term": line.strip()} for line in text.splitlines() if line.strip()]
    if ext in {".md", ".markdown"}:
        result, category = [], ""
        for line in text.splitlines():
            if line.startswith("#"):
                category = line.lstrip("# ").strip(); continue
            if line.lstrip().startswith("-"):
                result.append({"term": line.lstrip()[1:].strip(), "category": category}); continue
            m = re.match(r"^\|\s*([^|]+)\|\s*([^|]*)\|\s*([^|]*)\|", line)
            if m and m.group(1).strip() not in {"词条", "---"}:
                result.append({"term": m.group(1).strip(), "aliases": [m.group(2).strip()] if m.group(2).strip() else [], "category": m.group(3).strip()})
        return result
    if ext in {".yaml", ".yml"}:
        # Deliberately narrow fallback. Full YAML support is enabled when PyYAML is packaged.
        return [{"term": m.group(2).strip()} for m in re.finditer(r"^\s*-?\s*(term|text)\s*:\s*(.+)$", text, re.M)]
    raise ValueError(f"unsupported import format: {ext}")


def segment_confirmed_text(text: str) -> list[str]:
    """Convert confirmed text into aggregate-learning units without retaining raw text."""
    units: list[str] = []
    for match in re.finditer(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\w\s]", text):
        token = match.group(0)
        if token.isspace() or re.fullmatch(r"[^\w\s]", token):
            continue
        units.append(token)
    return units


class ResponsesClient:
    _executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="skt-ai")
    def __init__(self, base_url: str, api_key: str, model: str, endpoint: str = "/responses", timeout: float = 60, headers: dict[str, str] | None = None):
        self.base_url = base_url.rstrip("/"); self.url = self.base_url + "/" + endpoint.lstrip("/"); self.api_key = api_key; self.model = model; self.timeout = timeout; self.headers = headers or {}

    def create(self, input_text: str, *, web_search: bool = False, max_output_tokens: int | None = None, temperature: float | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "input": input_text}
        if web_search: body["tools"] = [{"type": "web_search"}]
        if max_output_tokens is not None: body["max_output_tokens"] = max_output_tokens
        if temperature is not None: body["temperature"] = temperature
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", **self.headers})
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def create_async(self, *args: Any, **kwargs: Any) -> Future:
        """Submit a request without blocking the input method process."""
        return self._executor.submit(self.create, *args, **kwargs)

    def list_models(self) -> list[dict[str, Any]]:
        url = self.base_url + "/models"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.api_key}", **self.headers})
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = payload.get("data", payload) if isinstance(payload, dict) else payload
        return [item for item in models if isinstance(item, dict)] if isinstance(models, list) else []

    def list_models_async(self) -> Future:
        return self._executor.submit(self.list_models)

    @staticmethod
    def output_text(response: dict[str, Any]) -> str:
        if response.get("output_text"):
            return str(response["output_text"])
        return "".join(str(content.get("text", ""))
                        for item in response.get("output", [])
                        for content in item.get("content", [])
                        if content.get("type") in {"output_text", "text"})

    @staticmethod
    def citations(response: dict[str, Any]) -> list[dict[str, Any]]:
        return [annotation
                for item in response.get("output", [])
                for content in item.get("content", [])
                for annotation in content.get("annotations", [])
                if annotation.get("type") in {"url_citation", "citation"}]


def extract_vocabulary_candidates(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse model JSON into reviewable corpus candidates without importing them."""
    text = ResponsesClient.output_text(response).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start < 0 or end <= start:
            return []
        try:
            data = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return []
    if isinstance(data, dict):
        data = data.get("entries", data.get("terms", []))
    if not isinstance(data, list):
        return []
    citations = ResponsesClient.citations(response)
    citation_urls = {str(annotation.get("url")) for annotation in citations if annotation.get("url")}
    fallback_url = next(iter(citation_urls), None)
    result = []
    for item in data:
        if not isinstance(item, dict) or not str(item.get("term", "")).strip():
            continue
        candidate = dict(item)
        candidate["term"] = str(candidate["term"]).strip()
        candidate["source_type"] = "ai_collection"
        candidate["source_url"] = candidate.get("source_url") or fallback_url
        candidate["verified_by_search"] = bool(candidate.get("source_url") in citation_urls)
        result.append(candidate)
    return result


class SyncStore:
    def __init__(self, root: str | Path, device_id: str):
        self.root = Path(root); self.device_id = device_id; self.events = self.root / "devices" / device_id / "events"; self.events.mkdir(parents=True, exist_ok=True)
        (self.root / "snapshots").mkdir(parents=True, exist_ok=True)
        (self.root / "schema").mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / "manifest.json"
        manifest = {"schema_version": 1, "devices": {}}
        if self.manifest_path.exists():
            try:
                loaded = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    manifest.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
        manifest.setdefault("devices", {})[device_id] = {"last_seen_at": utc_now()}
        tmp_manifest = self.manifest_path.with_suffix(".tmp")
        tmp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_manifest.replace(self.manifest_path)
        (self.root / "schema" / "version.json").write_text(json.dumps({"schema_version": 1}, indent=2), encoding="utf-8")
        self.sequence = max([int(p.stem.split("-")[0]) for p in self.events.glob("*.json") if p.stem.split("-")[0].isdigit()] or [0])

    def append(self, entity_type: str, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.sequence += 1; event = {"event_id": str(uuid.uuid4()), "device_id": self.device_id, "sequence": self.sequence, "entity_type": entity_type, "operation": operation, "payload": payload, "created_at": utc_now(), "schema_version": 1}
        raw = json.dumps(event, ensure_ascii=False, sort_keys=True).encode(); digest = hashlib.sha256(raw).hexdigest()[:12]; target = self.events / f"{self.sequence:020d}-{digest}.json"; tmp = target.with_suffix(".tmp"); tmp.write_bytes(raw); tmp.replace(target); return event

    def write_snapshot(self, db: CorpusDB) -> Path:
        snapshot = {
            "schema_version": 1,
            "device_id": self.device_id,
            "created_at": utc_now(),
            "corpus": db.list_entries(),
            "learning": db.export_learning(),
            "punctuation_rules": db.export_punctuation(),
            "settings": {key: db.get_setting(key) for key in ("learning_enabled", "ai_enabled")},
        }
        name = f"{self.device_id}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        target = self.root / "snapshots" / name
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
        return target

    def read_all(self) -> list[dict[str, Any]]:
        result = []
        for p in sorted(self.root.glob("devices/*/events/*.json")):
            try: result.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError): continue
        return result

    def merge_into(self, db: CorpusDB) -> dict[str, int]:
        """Apply remote events once and retain concurrent corpus conflicts."""
        applied = conflicts = 0
        for event in self.read_all():
            if db.db.execute("SELECT 1 FROM applied_events WHERE event_id=?", (event["event_id"],)).fetchone():
                continue
            payload = event.get("payload", {})
            if event.get("entity_type") == "corpus_entry" and event.get("operation") == "upsert":
                existing = db.entry_payload(str(payload.get("id", "")))
                if existing:
                    remote_revision = int(payload.get("revision", 0))
                    local_revision = int(existing.get("revision", 0))
                    if remote_revision > local_revision:
                        with db.db:
                            db.db.execute("UPDATE corpus_entries SET term=?,pinyin=?,category=?,weight=?,description=?,source_type=?,source_name=?,source_url=?,status=?,updated_at=?,revision=? WHERE id=?", (payload.get("term", existing["term"]), payload.get("pinyin", ""), payload.get("category", ""), float(payload.get("weight", 100)), payload.get("description", ""), payload.get("source_type", "sync"), payload.get("source_name"), payload.get("source_url"), payload.get("status", "active"), payload.get("updated_at", utc_now()), remote_revision, payload["id"]))
                            db.db.execute("DELETE FROM corpus_aliases WHERE entry_id=?", (payload["id"],))
                            db.db.execute("DELETE FROM corpus_tags WHERE entry_id=?", (payload["id"],))
                            for alias in payload.get("aliases", []):
                                db.db.execute("INSERT OR IGNORE INTO corpus_aliases VALUES (?,?)", (payload["id"], str(alias)))
                            for tag in payload.get("tags", []):
                                db.db.execute("INSERT OR IGNORE INTO corpus_tags VALUES (?,?)", (payload["id"], str(tag)))
                    elif remote_revision == local_revision and any(payload.get(key) != existing.get(key) for key in ("term", "pinyin", "category", "weight", "description", "status")):
                        conflicts += 1
                        db.db.execute("INSERT INTO sync_conflicts VALUES(?,?,?,?,?,?,?)", (str(uuid.uuid4()), "corpus_entry", payload.get("id", ""), json.dumps(existing, ensure_ascii=False), json.dumps(payload, ensure_ascii=False), None, utc_now()))
                else:
                    item = db._normalize(payload, "sync", event.get("device_id", ""))
                    if item:
                        db.import_confirmed(ImportPreview([item], [], [], []))
                        with db.db:
                            db.db.execute("UPDATE corpus_entries SET revision=?,updated_at=?,device_id=? WHERE id=?", (int(payload.get("revision", 0)), payload.get("updated_at", utc_now()), event.get("device_id", "sync"), payload.get("id")))
            elif event.get("entity_type") == "corpus_entry" and event.get("operation") == "delete":
                entry_id = str(payload.get("id", ""))
                existing = db.entry_payload(entry_id)
                if existing and int(payload.get("revision", 0)) >= int(existing.get("revision", 0)):
                    db.delete_entry(entry_id)
            elif event.get("entity_type") == "learning" and event.get("operation") == "delta":
                terms = [str(term) for term in payload.get("terms", []) if str(term)]
                db.record_commit(terms)
            elif event.get("entity_type") == "learning" and event.get("operation") == "reset":
                db.clear_learning()
            elif event.get("entity_type") == "punctuation_rule" and event.get("operation") == "upsert":
                rule = payload
                db.set_punctuation_rule(str(rule.get("key", "")), str(rule.get("mode", "chinese")), str(rule.get("output", "")), bool(rule.get("paired", False)), str(rule.get("rule_id", "")) or None)
            elif event.get("entity_type") == "punctuation_rule" and event.get("operation") == "delete":
                db.delete_punctuation_rule(str(payload.get("rule_id", "")))
            elif event.get("entity_type") == "setting" and event.get("operation") == "set":
                if str(payload.get("key", "")) in {"learning_enabled", "ai_enabled"}:
                    db.set_setting(str(payload["key"]), payload.get("value"))
            db.db.execute("INSERT INTO applied_events VALUES (?,?)", (event["event_id"], utc_now()))
            applied += 1
        db.db.commit()
        return {"applied": applied, "conflicts": conflicts}

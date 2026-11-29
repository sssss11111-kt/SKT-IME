# SKT-IME

SKT-IME is a personal cross-platform input method project built around Rime/librime. The repository currently contains the shared Python services, librime personalization plugin and platform commit bridges. Packaging and real OS installation remain release work.

## Current status

- SQLite personal corpus with preview-before-import
- Markdown, JSON, JSONL, CSV, TSV, TXT and narrow YAML import paths
- Atomic Rime dictionary export
- OpenAI Responses-compatible client with custom base URL, endpoint, model, headers, timeout and optional `web_search`
- Provider capabilities for optional request parameters, async jobs, cancellation and optional `/models` discovery
- Asynchronous AI request submission through a thread pool
- Immutable sync event files with per-device sequence numbers
- Versioned conflict resolution, snapshots and synchronized learning/punctuation settings
- PySide6 corpus search, review-before-import, source inspection and JSON export
- Versioned corpus merge with concurrent-update conflict records
- Offline unit tests

The Windows Weasel and macOS Squirrel integration remains a platform build task. The upstream repositories are kept under `work/` for source verification and are not rewritten.

## Verify

```bash
./scripts/verify-local.sh
python3 -m unittest discover -s tests -v
python3 outputs/phase0_probe.py
python3.11 -m apps.control_center.main skt-ime.db
python3 -m skt_ime.service --db skt-ime.db --sync ./personal-ime-sync \
  --rime-dict ./rime/skt_ime_personal.dict.yaml \
  --prefs-snapshot ./rime/skt_ime_preferences.tsv
```

The core uses only the Python standard library in this stage. Python 3.11+ is required for the planned product runtime.

The control center requires PySide6 and keyring. API keys are stored through the
operating-system credential backend. The service refuses to start when no system
credential backend is available.

To restore the pinned upstream source checkouts used for native builds, run
`./scripts/bootstrap-upstream.sh`. The repository keeps platform integration
patches under `platform/patches/` and excludes large upstream build trees from
GitHub.

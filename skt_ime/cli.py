from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import CorpusDB, parse_file


def main() -> None:
    parser = argparse.ArgumentParser(prog="skt-ime")
    parser.add_argument("--db", default="skt-ime.db")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("path")
    imp.add_argument("--device-id", default="local")
    imp.add_argument("--source-type", default="file_import")
    imp.add_argument("--confirm", action="store_true")
    exp = sub.add_parser("export-rime")
    exp.add_argument("path")
    args = parser.parse_args()
    db = CorpusDB(args.db, getattr(args, "device_id", "local"))
    try:
        if args.command == "import":
            source = Path(args.path)
            preview = db.preview(parse_file(source), args.source_type, source.name)
            result = {"total": preview.total, "valid": len(preview.valid), "updates": len(preview.updates), "duplicates": len(preview.duplicates), "invalid": len(preview.invalid)}
            if args.confirm:
                result["imported"] = db.import_confirmed(preview)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            db.export_rime_dict(args.path)
            print(json.dumps({"exported": str(args.path)}, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()

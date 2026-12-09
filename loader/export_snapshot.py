"""Exports all report views (rpt.*, qa.*) as JSON snapshot for the dashboard.

One file per view, frontend/public/data/<schema>.<view>.json, plus meta.json
(data contract: docs/DATENMODELL.md). The views come from
INFORMATION_SCHEMA.VIEWS, not from a fixed list; the conversion is the same
function the API uses (cockpit_db.views). No calculation here, only type
conversion. Files of views that no longer exist are removed.

Usage:  uv run python -m loader.export_snapshot [--output DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from cockpit_db import DatabaseConfigError, DatabaseConnectionError, get_connection
from cockpit_db.views import VIEW_SCHEMAS, build_meta, list_views, read_view, utc_now_iso

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "public" / "data"


def _write_json(path: Path, content: dict) -> int:
    """Write compact UTF-8 JSON via a temporary file; returns the size in bytes."""
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return len(data)


def export_snapshot(output_dir: Path) -> list[tuple[str, int, int]]:
    """Export every rpt/qa view and meta.json. Returns (file name, rows, bytes) per file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = utc_now_iso()
    written: list[tuple[str, int, int]] = []

    conn = get_connection(autocommit=True)  # read only, no open transaction
    try:
        views = list_views(conn)
        for name in views:
            content = read_view(conn, name, generated_at=generated_at, allowed=views)
            size = _write_json(output_dir / f"{name}.json", content)
            written.append((f"{name}.json", len(content["rows"]), size))
        meta = build_meta(conn, views, generated_at)
    finally:
        conn.close()

    written.append(("meta.json", len(views), _write_json(output_dir / "meta.json", meta)))

    # remove snapshot files of views that were dropped or renamed
    expected = {f for f, _, _ in written}
    for schema in VIEW_SCHEMAS:
        for old in output_dir.glob(f"{schema}.*.json"):
            if old.name not in expected:
                old.unlink()
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export all rpt/qa views as JSON snapshot for the dashboard.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR, help="target directory")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    try:
        written = export_snapshot(args.output)
    except (DatabaseConfigError, DatabaseConnectionError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1

    print(f"Snapshot geschrieben nach {args.output}:")
    for name, rows, size in written:
        label = "Views" if name == "meta.json" else "Zeilen"
        print(f"  {name:<38} {rows:>6} {label:<6} {size / 1024:8.1f} KB")
    total = sum(size for _, _, size in written)
    print(f"  {'gesamt':<38} {len(written):>6} Dateien {total / 1024 / 1024:6.2f} MB  "
          f"{time.perf_counter() - started:5.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

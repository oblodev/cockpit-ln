"""Loads the generator CSV files unchanged into the staging tables (stg).

Pure pass-through: every value is loaded as text exactly as it is in the file,
nothing is converted, filtered or deduplicated. Cleaning happens in T-SQL (etl).

Per table: read and check the file completely, then in one transaction
TRUNCATE the staging table and insert all rows. A second run therefore does not
create artificial duplicates, and a broken file leaves the table unchanged.

Usage:  uv run python -m loader [--input DIR]
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from cockpit_db import DatabaseConfigError, DatabaseConnectionError, DbSettings, get_connection

DEFAULT_INPUT_DIR = Path(__file__).resolve().parent.parent / "generator" / "output"
BATCH_SIZE = 20_000
METADATA_COLUMNS = {"stg_id", "loaded_at", "source_file"}

# Load order: master data first. CSV file name = staging table name.
TABLES = [
    "products",
    "shipping_rates",
    "marketplace_orders",
    "marketplace_settlements",
    "inventory_snapshots",
    "ad_spend",
    "returns",
    "accounting_revenue",
    "sales_plan",
]


class LoadError(RuntimeError):
    """Loading failed; the message names the file and, if possible, the line."""


@dataclass
class LoadResult:
    table: str
    rows: int
    seconds: float


def check_files(input_dir: Path) -> None:
    missing = [f"{name}.csv" for name in TABLES if not (input_dir / f"{name}.csv").is_file()]
    if missing:
        raise LoadError(
            f"CSV-Datei(en) fehlen in {input_dir}: {', '.join(missing)}. "
            "Bitte erst den Generator ausführen: uv run python -m generator"
        )


def staging_columns(cursor, table: str) -> dict[str, int]:
    """Column name -> maximum length in characters, without the metadata columns."""
    rows = cursor.execute(
        """
        SELECT c.name, c.max_length
        FROM sys.columns c
        WHERE c.object_id = OBJECT_ID(?)
        ORDER BY c.column_id
        """,
        f"stg.{table}",
    ).fetchall()
    if not rows:
        raise LoadError(f"Tabelle stg.{table} fehlt. Bitte erst scripts/db-init.sh ausführen.")
    # nvarchar: max_length in bytes (2 per character), -1 = nvarchar(max)
    return {r.name: (r.max_length // 2 if r.max_length > 0 else 0) for r in rows if r.name not in METADATA_COLUMNS}


def read_csv(path: Path, columns: dict[str, int]) -> tuple[list[str], list[list[str]]]:
    """Read the file as text and check header, number of fields and value lengths."""
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header is None:
            raise LoadError(f"{path.name}: Datei ist leer (keine Kopfzeile).")
        # The header must match the staging columns exactly (no unknown, no missing, no repeated columns).
        unknown = [col for col in header if col not in columns]
        missing = [col for col in columns if col not in header]
        repeated = sorted({col for col in header if header.count(col) > 1})
        if unknown or missing or repeated:
            problems = []
            if unknown:
                problems.append(f"unbekannt: {unknown}")
            if missing:
                problems.append(f"fehlen: {missing}")
            if repeated:
                problems.append(f"doppelt: {repeated}")
            raise LoadError(f"{path.name}, Zeile 1: Kopfzeile passt nicht zu stg.{path.stem} ({'; '.join(problems)}).")
        limits = [columns[col] for col in header]
        rows = []
        for row in reader:
            line = reader.line_num
            if len(row) != len(header):
                raise LoadError(f"{path.name}, Zeile {line}: {len(row)} statt {len(header)} Felder.")
            for col, value, limit in zip(header, row, limits):
                if limit and len(value) > limit:
                    raise LoadError(f"{path.name}, Zeile {line}: Wert in Spalte '{col}' ist länger als {limit} Zeichen.")
            rows.append(row)
    return header, rows


def load_table(conn, input_dir: Path, table: str) -> LoadResult:
    import pyodbc

    started = time.perf_counter()
    path = input_dir / f"{table}.csv"
    cursor = conn.cursor()
    columns = staging_columns(cursor, table)
    header, rows = read_csv(path, columns)

    column_list = ", ".join(f"[{col}]" for col in header)
    placeholders = ", ".join("?" for _ in header)
    sql = f"INSERT INTO stg.[{table}] ({column_list}, source_file) VALUES ({placeholders}, ?)"
    sizes = [(pyodbc.SQL_WVARCHAR, columns[col], 0) for col in header] + [(pyodbc.SQL_WVARCHAR, 260, 0)]

    cursor.fast_executemany = True
    try:
        cursor.execute(f"TRUNCATE TABLE stg.[{table}]")
        for start in range(0, len(rows), BATCH_SIZE):
            batch = [row + [path.name] for row in rows[start:start + BATCH_SIZE]]
            cursor.setinputsizes(sizes)
            try:
                cursor.executemany(sql, batch)
            except pyodbc.Error as exc:
                # Data rows start in line 2 of the file.
                first, last = start + 2, start + 1 + len(batch)
                raise LoadError(f"{path.name}, Zeilen {first}–{last}: Einfügen fehlgeschlagen ({exc.args[-1]})") from None
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return LoadResult(f"stg.{table}", len(rows), time.perf_counter() - started)


def load_all(input_dir: Path = DEFAULT_INPUT_DIR, settings: DbSettings | None = None) -> list[LoadResult]:
    """Load all CSV files into stg, one transaction per table. Stops at the first error.

    settings: target database; default = the local settings from .env (the Azure
    deployment passes its own target, see loader/deploy_azure.py)."""
    check_files(input_dir)
    conn = get_connection(settings, autocommit=False)
    try:
        return [load_table(conn, input_dir, table) for table in TABLES]
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the generator CSV files unchanged into the stg tables.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_DIR, help="directory with the CSV files")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    try:
        results = load_all(args.input)
    except (LoadError, DatabaseConfigError, DatabaseConnectionError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1

    print(f"Geladen aus {args.input}:")
    for r in results:
        print(f"  {r.table:<28} {r.rows:>8} Zeilen  {r.seconds:6.1f} s")
    print(f"  {'gesamt':<28} {sum(r.rows for r in results):>8} Zeilen  {time.perf_counter() - started:6.1f} s")
    return 0

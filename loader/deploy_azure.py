"""Deploys the database to Azure SQL Database in one run (milestone 5).

Steps (each with its runtime, to keep an eye on the free vCore seconds):
  1. SQL scripts sql/01-06 (schemas, tables, procedures, views)
  2. synthetic data: generate (fixed seed, locally) and load into stg
  3. etl.usp_run_all (clean into dim/core)
  4. read-only user cockpit_reader (sql/90_reader_user.sql): password from
     .env.azure, only SELECT on rpt and qa
  5. short report: row counts, etl log, qa overview, rights of the reader

The target comes from a separate file .env.azure (gitignored; template
.env.azure.example), never from .env - so a local run can never hit Azure by
accident and the other way round. Passwords are never printed.

The SQL scripts run through pyodbc (split at GO), not through sqlcmd in the
Docker container: the connection logic (encryption, certificate check, driver
choice) is the same as for loader and API, nothing extra must be installed, and
the password does not have to be handed into the container. Batches that only
consist of "USE DatenCockpit;" are skipped: the connection goes directly to the
database, and Azure SQL cannot switch databases with USE.

Usage:  uv run python -m loader.deploy_azure [--env-file .env.azure] [--only-reader] [--yes]
        (or ./scripts/deploy-azure-db.sh)
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import time
from pathlib import Path

from dotenv import dotenv_values

from cockpit_db import DatabaseConfigError, DatabaseConnectionError, DbSettings, get_connection, is_azure_sql_host

REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = REPO_ROOT / "sql"
DEFAULT_ENV_FILE = REPO_ROOT / ".env.azure"
READER_SCRIPT = "90_reader_user.sql"
READER_USER = "cockpit_reader"
AZURE_HOST_SUFFIX = ".database.windows.net"

GO_LINE = re.compile(r"^\s*GO\s*(--.*)?$", re.IGNORECASE)
USE_ONLY = re.compile(r"^\s*USE\s+\[?DatenCockpit\]?\s*;?\s*$", re.IGNORECASE)

# Waking up a paused serverless database takes up to about a minute.
WAKE_ATTEMPTS = 6
WAKE_WAIT_SECONDS = 15
LOGIN_TIMEOUT_SECONDS = 30

CORE_TABLES = ["dim.product", "core.order_line", "core.settlement_line", "core.inventory_snapshot",
               "core.ad_daily", "core.return_line", "core.accounting_revenue", "core.sales_plan"]


class DeployError(RuntimeError):
    """The deployment cannot start or a step failed; the message says why."""


# ------------------------------------------------------------------ settings

def read_azure_settings(env_file: Path) -> tuple[DbSettings, str]:
    """Admin connection to Azure SQL and the password for cockpit_reader, from .env.azure."""
    if not env_file.is_file():
        raise DeployError(f"{env_file} fehlt. Vorlage kopieren: cp .env.azure.example .env.azure "
                          "und die Platzhalter ersetzen (siehe docs/DEPLOY.md).")
    values = {k: (v or "").strip() for k, v in dotenv_values(env_file).items()}
    required = ["AZURE_SQL_SERVER", "AZURE_SQL_ADMIN_USER", "AZURE_SQL_ADMIN_PASSWORD", "AZURE_SQL_READER_PASSWORD"]
    missing = [k for k in required if not values.get(k) or values[k].startswith("<")]
    if missing:
        raise DeployError(f"In {env_file.name} fehlen Werte (oder stehen noch Platzhalter): {', '.join(missing)}")

    host = values["AZURE_SQL_SERVER"]
    if not host.endswith(AZURE_HOST_SUFFIX) or not is_azure_sql_host(host):
        raise DeployError(f"AZURE_SQL_SERVER muss auf '{AZURE_HOST_SUFFIX}' enden, ist aber '{host}'. "
                          "Für die lokale Datenbank gilt scripts/run-all.sh.")
    port = values.get("AZURE_SQL_PORT") or "1433"
    if not port.isdigit():
        raise DeployError(f"AZURE_SQL_PORT muss eine Zahl sein, ist aber '{port}'.")

    settings = DbSettings(
        host=host,
        port=int(port),
        database=values.get("AZURE_SQL_DATABASE") or "DatenCockpit",
        user=values["AZURE_SQL_ADMIN_USER"],
        password=values["AZURE_SQL_ADMIN_PASSWORD"],
        trust_server_certificate=False,  # Azure: always check the certificate
        odbc_driver=values.get("DB_ODBC_DRIVER") or None,
    )
    return settings, values["AZURE_SQL_READER_PASSWORD"]


# ------------------------------------------------------------------ SQL scripts

def split_batches(text: str) -> list[str]:
    """Split a T-SQL script at lines that only contain GO (as sqlcmd does). Empty batches are dropped."""
    batches, current = [], []
    for line in text.splitlines():
        if GO_LINE.match(line):
            batches.append("\n".join(current))
            current = []
        else:
            current.append(line)
    batches.append("\n".join(current))
    return [b for b in batches if b.strip()]


BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def is_use_batch(batch: str) -> bool:
    """True for a batch that only switches to the database. Comments (/* */ and --)
    and blank lines are ignored: the scripts have their header comment in the same
    batch as the USE."""
    without_blocks = BLOCK_COMMENT.sub("", batch)
    code = [line for line in without_blocks.splitlines() if line.strip() and not line.strip().startswith("--")]
    return len(code) == 1 and bool(USE_ONLY.match(code[0]))


def schema_scripts() -> list[Path]:
    """sql/01-89: everything except the reader script (that one needs a password)."""
    return [p for p in sorted(SQL_DIR.glob("[0-9][0-9]_*.sql")) if int(p.name[:2]) < 90]


def run_script(conn, path: Path, *, skip_use: bool = True) -> list[str]:
    """Run one script batch by batch. Returns the PRINT messages; raises on the first error."""
    import pyodbc

    messages: list[str] = []
    cursor = conn.cursor()
    for number, batch in enumerate(split_batches(path.read_text(encoding="utf-8")), start=1):
        if skip_use and is_use_batch(batch):
            continue
        try:
            cursor.execute(batch)
            while True:  # errors of later statements in the batch only appear here
                messages.extend(str(m[1]) for m in (cursor.messages or []))
                if not cursor.nextset():
                    break
        except pyodbc.Error as exc:
            raise DeployError(f"{path.name}, Batch {number}: {exc.args[-1]}") from None
    return messages


def set_reader(conn, password: str) -> list[str]:
    """Create cockpit_reader or set its password (sql/90_reader_user.sql); password only as parameter."""
    cursor = conn.cursor()
    cursor.execute("EXEC sp_set_session_context @key = N'reader_password', @value = ?", password)
    try:
        return run_script(conn, SQL_DIR / READER_SCRIPT)
    finally:
        cursor.execute("EXEC sp_set_session_context @key = N'reader_password', @value = NULL")


def reader_permissions(conn) -> list[tuple[str, str, str]]:
    """All explicit rights of cockpit_reader: (permission, class, object)."""
    rows = conn.cursor().execute(
        """SELECT p.permission_name, p.class_desc,
                  CASE p.class WHEN 3 THEN SCHEMA_NAME(p.major_id) WHEN 1 THEN OBJECT_NAME(p.major_id)
                       ELSE DB_NAME() END
           FROM sys.database_permissions AS p
           WHERE p.grantee_principal_id = DATABASE_PRINCIPAL_ID(?) AND p.state IN ('G', 'W')
           ORDER BY 1, 2, 3""", READER_USER).fetchall()
    roles = conn.cursor().execute(
        "SELECT r.name FROM sys.database_role_members AS m "
        "JOIN sys.database_principals AS r ON r.principal_id = m.role_principal_id "
        "WHERE m.member_principal_id = DATABASE_PRINCIPAL_ID(?)", READER_USER).fetchall()
    return [tuple(r) for r in rows] + [("ROLE MEMBER", "DATABASE_ROLE", r[0]) for r in roles]


EXPECTED_READER_PERMISSIONS = [
    ("CONNECT", "DATABASE", None),
    ("SELECT", "SCHEMA", "qa"),
    ("SELECT", "SCHEMA", "rpt"),
]


def check_reader_permissions(conn) -> None:
    """The reader must have exactly CONNECT plus SELECT on rpt and qa - nothing else."""
    actual = [(perm, cls, None if cls == "DATABASE" else obj) for perm, cls, obj in reader_permissions(conn)]
    if sorted(actual, key=str) != sorted(EXPECTED_READER_PERMISSIONS, key=str):
        raise DeployError(f"{READER_USER} hat andere Rechte als erwartet: {actual}")


# ------------------------------------------------------------------ steps

def connect(settings: DbSettings):
    """Connect as admin; waits while a paused serverless database wakes up."""
    for attempt in range(1, WAKE_ATTEMPTS + 1):
        try:
            return get_connection(settings, autocommit=True, login_timeout=LOGIN_TIMEOUT_SECONDS)
        except DatabaseConnectionError as exc:
            if attempt == WAKE_ATTEMPTS:
                raise DeployError(f"Keine Verbindung nach {WAKE_ATTEMPTS} Versuchen: {exc}") from None
            print(f"   Datenbank antwortet nicht (Versuch {attempt}/{WAKE_ATTEMPTS}), "
                  f"vermutlich wacht sie auf – neuer Versuch in {WAKE_WAIT_SECONDS} s …")
            time.sleep(WAKE_WAIT_SECONDS)
    raise AssertionError("unreachable")


def print_rows(cursor, rows) -> None:
    columns = [c[0] for c in cursor.description]
    print("   " + " | ".join(columns))
    for row in rows:
        print("   " + " | ".join("" if v is None else str(v) for v in row))


def report(conn) -> None:
    cursor = conn.cursor()
    print("   Zeilen:")
    for table in CORE_TABLES:
        print(f"     {table:<28} {cursor.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:>8}")
    print("   Datenqualität (qa.v_check_summary):")
    rows = cursor.execute("SELECT sort_order, check_name, status, affected_rows, finding "
                          "FROM qa.v_check_summary ORDER BY sort_order").fetchall()
    print_rows(cursor, rows)
    as_of = cursor.execute("SELECT MAX(as_of_date) FROM rpt.v_stock_coverage").fetchone()[0]
    print(f"   Datenstand (Stichtag): {as_of}")


def deploy(settings: DbSettings, reader_password: str, *, only_reader: bool = False) -> None:
    started = time.perf_counter()
    timings: list[tuple[str, float]] = []

    def step(label: str):
        print(f"== {label}")
        return time.perf_counter()

    t = step(f"Verbinden mit {settings.host} / {settings.database} als {settings.user}")
    conn = connect(settings)
    try:
        edition = conn.cursor().execute("SELECT CAST(SERVERPROPERTY('EngineEdition') AS int)").fetchone()[0]
        if edition != 5:
            raise DeployError(f"Ziel ist keine Azure SQL Database (EngineEdition {edition}).")
        timings.append(("Verbinden", time.perf_counter() - t))

        if not only_reader:
            t = step("1/4 SQL-Skripte 01–06")
            for path in schema_scripts():
                run_script(conn, path)
                print(f"   OK {path.name}")
            timings.append(("SQL-Skripte", time.perf_counter() - t))

            t = step("2/4 Daten erzeugen und nach stg laden")
            from generator.generate import generate
            from loader.load import load_all

            with tempfile.TemporaryDirectory(prefix="daten-cockpit-") as tmp:
                generate(Path(tmp))
                for r in load_all(Path(tmp), settings):
                    print(f"   {r.table:<28} {r.rows:>8} Zeilen  {r.seconds:6.1f} s")
            timings.append(("Laden", time.perf_counter() - t))

            t = step("3/4 etl.usp_run_all")
            cursor = conn.cursor()
            rows = cursor.execute("EXEC etl.usp_run_all").fetchall()
            print_rows(cursor, rows)
            if any(r.status != "success" for r in rows):
                raise DeployError("etl.usp_run_all meldet einen Fehler (siehe Protokoll oben).")
            timings.append(("etl", time.perf_counter() - t))

        t = step("4/4 Lese-User cockpit_reader (nur SELECT auf rpt und qa)")
        for message in set_reader(conn, reader_password):
            print(f"   {message.split('[SQL Server]')[-1]}")
        check_reader_permissions(conn)
        print("   Rechte geprüft: CONNECT, SELECT auf rpt und qa – sonst nichts.")
        timings.append(("Lese-User", time.perf_counter() - t))

        t = step("Bericht")
        report(conn)
        timings.append(("Bericht", time.perf_counter() - t))
    finally:
        conn.close()

    print("== Laufzeit")
    for label, seconds in timings:
        print(f"   {label:<14} {seconds:7.1f} s")
    print(f"   {'gesamt':<14} {time.perf_counter() - started:7.1f} s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deploy the database (schema, data, etl, read-only user) to Azure SQL.")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE, help="file with the Azure target")
    parser.add_argument("--only-reader", action="store_true",
                        help="only create cockpit_reader / set its password (no reload, saves vCore seconds)")
    parser.add_argument("--yes", action="store_true", help="do not ask before starting")
    args = parser.parse_args(argv)

    try:
        settings, reader_password = read_azure_settings(args.env_file)
        if not args.yes:
            what = "nur Lese-User" if args.only_reader else "Skripte, Daten neu laden, etl, Lese-User"
            answer = input(f"Ziel: {settings.host} / {settings.database} ({what}). Fortfahren? [j/N] ")
            if answer.strip().lower() not in {"j", "ja", "y", "yes"}:
                print("Abgebrochen.")
                return 1
        deploy(settings, reader_password, only_reader=args.only_reader)
    except (DeployError, DatabaseConfigError, DatabaseConnectionError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

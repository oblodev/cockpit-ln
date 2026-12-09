"""Tests for the Azure deployment - without Azure.

The building blocks of loader/deploy_azure.py run against the local database:
the scripts without their USE batches (as on Azure, connection directly to the
database) and the read-only user cockpit_reader with exactly SELECT on rpt/qa.
The local user is removed again at the end.
"""

import re
import secrets

import pytest

from cockpit_db import DbSettings, get_connection, load_settings
from cockpit_db.views import list_views, read_view
from loader import deploy_azure as d

READER = "cockpit_reader"


def test_split_batches_like_sqlcmd():
    script = "SELECT 1;\nGO\n\n  go  \nSELECT 2;\nSELECT 3;\nGO -- end\nGOTO_LABEL:\nSELECT N'GO';\n"
    assert d.split_batches(script) == ["SELECT 1;", "SELECT 2;\nSELECT 3;", "GOTO_LABEL:\nSELECT N'GO';"]


@pytest.mark.parametrize("batch, expected", [
    ("USE DatenCockpit;", True),
    ("\n-- switch\nuse [DatenCockpit]\n", True),
    ("/*\n    header of the script\n    USE is explained here\n*/\n\nUSE DatenCockpit;", True),
    ("/* header */\nUSE DatenCockpit;\nCREATE TABLE x (id int);", False),
    ("USE DatenCockpit;\nSELECT 1;", False),
    ("USE master;", False),
    ("SELECT 1;", False),
])
def test_is_use_batch(batch, expected):
    assert d.is_use_batch(batch) is expected


def test_every_script_starts_with_use_and_runs_without_it():
    # locally sqlcmd needs the USE (it starts in master); on Azure the runner skips it
    for path in [*d.schema_scripts(), d.SQL_DIR / d.READER_SCRIPT]:
        batches = d.split_batches(path.read_text(encoding="utf-8"))
        # exactly one batch switches the database, and it contains nothing else
        assert sum(d.is_use_batch(b) for b in batches) == 1, path.name
        with_use = [b for b in batches if re.search(r"^\s*USE\s", b, re.IGNORECASE | re.MULTILINE)]
        assert all(d.is_use_batch(b) for b in with_use), path.name
    assert [p.name[:2] for p in d.schema_scripts()] == ["01", "02", "03", "04", "05", "06"]


def write_env(tmp_path, **values):
    path = tmp_path / ".env.azure"
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


AZURE_VALUES = {
    "AZURE_SQL_SERVER": "example-server.database.windows.net",
    "AZURE_SQL_DATABASE": "DatenCockpit",
    "AZURE_SQL_ADMIN_USER": "cockpit_admin",
    "AZURE_SQL_ADMIN_PASSWORD": "Admin-Pass-123!",
    "AZURE_SQL_READER_PASSWORD": "Reader-Pass-456!",
}


def test_read_azure_settings(tmp_path):
    settings, reader_password = d.read_azure_settings(write_env(tmp_path, **AZURE_VALUES))
    assert settings.host == "example-server.database.windows.net" and settings.port == 1433
    assert settings.trust_server_certificate is False
    assert reader_password == "Reader-Pass-456!"
    assert "Admin-Pass" not in repr(settings)


@pytest.mark.parametrize("change, message", [
    ({"AZURE_SQL_SERVER": "127.0.0.1"}, "database.windows.net"),
    ({"AZURE_SQL_READER_PASSWORD": "<lese-passwort>"}, "AZURE_SQL_READER_PASSWORD"),
    ({"AZURE_SQL_ADMIN_PASSWORD": ""}, "AZURE_SQL_ADMIN_PASSWORD"),
])
def test_read_azure_settings_refuses_wrong_target_or_placeholders(tmp_path, change, message):
    with pytest.raises(d.DeployError, match=message):
        d.read_azure_settings(write_env(tmp_path, **{**AZURE_VALUES, **change}))


def test_missing_env_file_is_a_clear_error(tmp_path, capsys):
    assert d.main(["--env-file", str(tmp_path / "missing"), "--yes"]) == 1
    assert ".env.azure.example" in capsys.readouterr().err


def test_template_has_only_placeholders():
    template = (d.REPO_ROOT / ".env.azure.example").read_text(encoding="utf-8")
    for key in ["AZURE_SQL_ADMIN_PASSWORD", "AZURE_SQL_READER_PASSWORD"]:
        line = next(line for line in template.splitlines() if line.startswith(key + "="))
        assert line.split("=", 1)[1].startswith("<"), key


@pytest.fixture
def admin(db_connection):
    conn = get_connection(autocommit=True)
    yield conn
    conn.close()


def test_scripts_run_without_use_batches(admin):
    # what the deployment does on Azure: connection directly to the database, USE skipped
    for path in d.schema_scripts():
        d.run_script(admin, path, skip_use=True)
    assert admin.cursor().execute("SELECT COUNT(*) FROM sys.views WHERE SCHEMA_NAME(schema_id) IN "
                                  "('rpt', 'qa')").fetchone()[0] == len(list_views(admin))


def test_reader_script_without_password_does_nothing(admin):
    messages = d.run_script(admin, d.SQL_DIR / d.READER_SCRIPT)
    assert any("kein Passwort" in m for m in messages)


@pytest.fixture
def reader(admin):
    """cockpit_reader with a random password (locally: login + user); removed afterwards."""
    password = "Rd-" + secrets.token_urlsafe(18) + "!9a"
    d.set_reader(admin, password)
    d.set_reader(admin, password)  # idempotent: the second run only sets the password again
    local = load_settings()
    settings = DbSettings(host=local.host, port=local.port, database=local.database, user=READER,
                          password=password, trust_server_certificate=local.trust_server_certificate)
    yield settings
    # closed reader connections stay open in the ODBC pool: end them, then remove the test login
    cursor = admin.cursor()
    for (session_id,) in cursor.execute(
            "SELECT session_id FROM sys.dm_exec_sessions WHERE login_name = N'cockpit_reader'").fetchall():
        cursor.execute(f"KILL {int(session_id)}")
    cursor.execute(
        "IF DATABASE_PRINCIPAL_ID(N'cockpit_reader') IS NOT NULL DROP USER cockpit_reader; "
        "IF SUSER_ID(N'cockpit_reader') IS NOT NULL DROP LOGIN cockpit_reader;")


def test_reader_has_exactly_select_on_rpt_and_qa(admin, reader):
    import pyodbc

    d.check_reader_permissions(admin)
    assert ("SELECT", "SCHEMA", "rpt") in d.reader_permissions(admin)
    # the password is not left in the session context
    assert not admin.cursor().execute("SELECT SESSION_CONTEXT(N'reader_password')").fetchone()[0]

    conn = get_connection(reader, autocommit=True)
    try:
        # the API works as reader: same views, same content
        assert list_views(conn) == list_views(admin)
        assert read_view(conn, "rpt.v_kpi_month")["rows"] == read_view(admin, "rpt.v_kpi_month")["rows"]
        assert read_view(conn, "qa.v_check_summary")["rows"]
        # nothing else: no tables of the other layers, no writing, no procedures
        for sql in ["SELECT TOP 1 * FROM core.order_line", "SELECT TOP 1 * FROM stg.products",
                    "SELECT TOP 1 * FROM dim.product", "DELETE FROM stg.products",
                    "EXEC etl.usp_run_all", "CREATE TABLE rpt.x (id int)"]:
            with pytest.raises(pyodbc.Error, match="permission|denied|not exist|Berechtigung"):
                conn.cursor().execute(sql).fetchall()
    finally:
        conn.close()


def test_deploy_refuses_a_non_azure_target(db_connection, monkeypatch):
    # even if the host check were bypassed: deploy() stops before changing anything locally
    local = load_settings()
    with pytest.raises(d.DeployError, match="EngineEdition"):
        d.deploy(local, "unused", only_reader=True)

"""Unit tests for reading the connection settings. No database or ODBC driver needed."""

from pathlib import Path

import pytest

from cockpit_db.connection import DatabaseConfigError, build_connection_string, load_settings

SECRET = "Geheim;Pass}word1"
VARS = {
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "1433",
    "DB_NAME": "DatenCockpit",
    "DB_USER": "sa",
    "DB_PASSWORD": SECRET,
}


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Isolated environment: only VARS are set, and an empty .env is used."""
    for name in [*VARS, "DB_TRUST_SERVER_CERTIFICATE", "DB_ODBC_DRIVER"]:
        monkeypatch.delenv(name, raising=False)
    for name, value in VARS.items():
        monkeypatch.setenv(name, value)
    empty_env_file = tmp_path / ".env"
    empty_env_file.write_text("")
    return monkeypatch, empty_env_file


def test_trust_server_certificate_defaults_to_no(env):
    _, env_file = env
    settings = load_settings(env_file)
    assert settings.trust_server_certificate is False
    assert "TrustServerCertificate=no" in build_connection_string(settings)


def test_trust_server_certificate_can_be_enabled(env):
    monkeypatch, env_file = env
    monkeypatch.setenv("DB_TRUST_SERVER_CERTIFICATE", "yes")
    assert "TrustServerCertificate=yes" in build_connection_string(load_settings(env_file))


def test_connection_string_uses_driver_18_and_encryption(env):
    _, env_file = env
    conn_str = build_connection_string(load_settings(env_file))
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn_str
    assert "Encrypt=yes" in conn_str
    assert "SERVER=tcp:127.0.0.1,1433" in conn_str


def test_password_with_special_characters_is_escaped(env):
    _, env_file = env
    assert "PWD={Geheim;Pass}}word1}" in build_connection_string(load_settings(env_file))


def test_password_not_in_repr(env):
    _, env_file = env
    assert SECRET not in repr(load_settings(env_file))


def test_missing_settings_are_named_without_password(env):
    monkeypatch, env_file = env
    monkeypatch.delenv("DB_HOST")
    with pytest.raises(DatabaseConfigError, match="DB_HOST") as excinfo:
        load_settings(env_file)
    assert SECRET not in str(excinfo.value)


def test_invalid_trust_value_is_rejected(env):
    monkeypatch, env_file = env
    monkeypatch.setenv("DB_TRUST_SERVER_CERTIFICATE", "vielleicht")
    with pytest.raises(DatabaseConfigError, match="DB_TRUST_SERVER_CERTIFICATE"):
        load_settings(env_file)


def test_driver_can_be_configured(env):
    monkeypatch, env_file = env
    monkeypatch.setenv("DB_ODBC_DRIVER", "ODBC Driver 17 for SQL Server")
    settings = load_settings(env_file)
    assert settings.odbc_driver == "ODBC Driver 17 for SQL Server"
    assert "DRIVER={ODBC Driver 17 for SQL Server}" in build_connection_string(settings)


def test_encrypt_and_certificate_check_for_azure(env):
    # against Azure SQL: encrypted and the certificate is checked (default)
    monkeypatch, env_file = env
    monkeypatch.setenv("DB_HOST", "example-server.database.windows.net")
    conn_str = build_connection_string(load_settings(env_file))
    assert "Encrypt=yes" in conn_str and "TrustServerCertificate=no" in conn_str


@pytest.mark.parametrize("configured, installed, expected", [
    (None, ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"], "ODBC Driver 18 for SQL Server"),
    (None, ["ODBC Driver 17 for SQL Server"], "ODBC Driver 17 for SQL Server"),
    ("ODBC Driver 17 for SQL Server", ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"],
     "ODBC Driver 17 for SQL Server"),
])
def test_resolve_driver(configured, installed, expected):
    from cockpit_db.connection import resolve_driver

    assert resolve_driver(configured, installed) == expected


@pytest.mark.parametrize("configured, installed", [
    (None, ["SQLite3"]),
    (None, []),
    ("ODBC Driver 17 for SQL Server", ["ODBC Driver 18 for SQL Server"]),
])
def test_resolve_driver_fails_clearly(configured, installed):
    from cockpit_db.connection import DatabaseConnectionError, resolve_driver

    with pytest.raises(DatabaseConnectionError, match="installiert"):
        resolve_driver(configured, installed)



@pytest.mark.parametrize("host, expected", [
    ("example-server.database.windows.net", True),
    ("Example-Server.Database.Windows.NET.", True),
    ("tcp:example-server.database.windows.net,1433", True),
    ("example.privatelink.database.windows.net", True),
    ("example.database.usgovcloudapi.net", True),
    ("127.0.0.1", False),
    ("localhost", False),
    ("database.windows.net.example.com", False),
])
def test_is_azure_sql_host(host, expected):
    from cockpit_db import is_azure_sql_host

    assert is_azure_sql_host(host) is expected


def test_pytest_refuses_an_azure_target(tmp_path):
    # the hard stop in tests/conftest.py: tests empty tables and must never run against Azure
    import os
    import subprocess
    import sys

    probe = tmp_path / "test_probe.py"
    probe.write_text("def test_never_runs():\n    raise AssertionError('must not run')\n", encoding="utf-8")
    conftest = Path(__file__).with_name("conftest.py")
    (tmp_path / "conftest.py").write_text(conftest.read_text(encoding="utf-8"), encoding="utf-8")
    repo_root = str(Path(__file__).resolve().parent.parent)
    env = {**os.environ, "DB_HOST": "example-server.database.windows.net", "PYTHONPATH": repo_root}
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(probe)],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "zeigt auf Azure SQL" in result.stdout + result.stderr
    assert "must not run" not in result.stdout

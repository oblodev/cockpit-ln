"""Unit tests for reading the connection settings. No database or ODBC driver needed."""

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


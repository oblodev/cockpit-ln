#!/usr/bin/env bash
# Runs all SQL scripts sql/NN_*.sql in name order inside the SQL Server container.
# Usage (from the repo root):  ./scripts/db-init.sh
# Stops at the first error. The password is read inside the container from
# MSSQL_SA_PASSWORD and passed to sqlcmd via SQLCMDPASSWORD, never as an argument.
set -euo pipefail

cd "$(dirname "$0")/.."

SERVICE=sqlserver
SQLCMD=/opt/mssql-tools18/bin/sqlcmd

# Find the container. A failing "docker compose ps" (e.g. missing .env) is an
# error and must not be mistaken for "no container running".
ps_errors=$(mktemp)
trap 'rm -f "$ps_errors"' EXIT
if ! container_id=$(docker compose ps -q "$SERVICE" 2>"$ps_errors"); then
    echo "Fehler: 'docker compose ps' ist fehlgeschlagen:" >&2
    cat "$ps_errors" >&2
    exit 1
fi
if [ -z "$container_id" ]; then
    echo "Fehler: Der Datenbank-Container läuft nicht. Bitte zuerst starten: docker compose up -d" >&2
    exit 1
fi

health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}kein Healthcheck{{end}}' "$container_id")
if [ "$health" != "healthy" ]; then
    echo "Fehler: Der Datenbank-Container ist noch nicht bereit (Status: $health)." >&2
    echo "Bitte kurz warten und mit 'docker compose ps' prüfen, bis dort (healthy) steht." >&2
    exit 1
fi

shopt -s nullglob
files=(sql/[0-9][0-9]_*.sql)
if [ "${#files[@]}" -eq 0 ]; then
    echo "Fehler: Keine SQL-Dateien unter sql/ gefunden." >&2
    exit 1
fi

for file in "${files[@]}"; do
    # -b: abort with exit code on SQL errors; -I: QUOTED_IDENTIFIER ON; -C: trust the local self-signed certificate;
    # -f 65001: read the files as UTF-8 (umlauts in N'...' literals)
    if ! docker compose exec -T "$SERVICE" sh -c \
        'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec '"$SQLCMD"' -S localhost -U sa -C -b -I -f 65001 -i /dev/stdin' \
        < "$file"; then
        echo "FEHLER  $file – Abbruch, nachfolgende Dateien wurden nicht ausgeführt." >&2
        exit 1
    fi
    echo "OK      $file"
done

echo "Fertig: ${#files[@]} Datei(en) ausgeführt."

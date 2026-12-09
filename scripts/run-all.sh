#!/usr/bin/env bash
# Rebuilds the local data in one go: generate CSV files, create/update the
# database objects, load the CSV files into stg, clean them into dim/core (etl)
# and export the rpt/qa views as JSON snapshot for the dashboard.
# Usage (from the repo root, container running):  ./scripts/run-all.sh
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== 1/5 Synthetische Daten erzeugen"
uv run python -m generator

echo "== 2/5 Datenbankobjekte anlegen"
./scripts/db-init.sh

echo "== 3/5 CSV-Dateien nach stg laden"
uv run python -m loader

echo "== 4/5 Bereinigen und nach dim/core laden (etl.usp_run_all)"
# -b: exit code on error; -W/-s/-w: compact table output of the run log
docker compose exec -T sqlserver sh -c \
    'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -I -f 65001 -d DatenCockpit -W -s "|" -w 250 -Q "SET NOCOUNT ON; EXEC etl.usp_run_all;"'

echo "== 5/5 Snapshot für das Dashboard exportieren (frontend/public/data)"
uv run python -m loader.export_snapshot

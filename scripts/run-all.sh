#!/usr/bin/env bash
# Rebuilds the local data in one go: generate CSV files, create/update the
# database objects, load the CSV files into stg. The etl step follows later.
# Usage (from the repo root, container running):  ./scripts/run-all.sh
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== 1/3 Synthetische Daten erzeugen"
uv run python -m generator

echo "== 2/3 Datenbankobjekte anlegen"
./scripts/db-init.sh

echo "== 3/3 CSV-Dateien nach stg laden"
uv run python -m loader

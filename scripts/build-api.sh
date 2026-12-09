#!/usr/bin/env bash
# Prepares api/ for deployment: copies the shared package cockpit_db into the
# Function App folder, because only api/ is deployed (Static Web Apps, M5).
# The copy is gitignored and is rebuilt on every run. Locally (pytest) the API
# uses cockpit_db from the repo root; the copy is not needed for that.
# Usage (from the repo root):  ./scripts/build-api.sh
set -euo pipefail

cd "$(dirname "$0")/.."

rm -rf api/cockpit_db
mkdir -p api/cockpit_db
cp cockpit_db/*.py api/cockpit_db/
echo "cockpit_db nach api/cockpit_db kopiert: $(ls api/cockpit_db | tr '\n' ' ')"

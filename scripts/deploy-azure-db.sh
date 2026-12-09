#!/usr/bin/env bash
# Deploys the database to Azure SQL: scripts 01-06, synthetic data, etl and the
# read-only user cockpit_reader. Target and passwords come from .env.azure
# (template .env.azure.example). Details: docs/DEPLOY.md.
# Usage (from the repo root):  ./scripts/deploy-azure-db.sh [--only-reader] [--yes]
set -euo pipefail

cd "$(dirname "$0")/.."
uv run python -m loader.deploy_azure "$@"

#!/usr/bin/env bash
# Shuts SQL Server down cleanly and then stops the container.
# Usage (from the repo root):  ./scripts/db-stop.sh
#
# Why not just "docker compose stop": PID 1 in the container (launch_sqlservr.sh)
# does not forward SIGTERM to sqlservr under Rosetta, so Docker kills SQL Server
# with SIGKILL after the grace period and the next start has to run recovery.
# The T-SQL command SHUTDOWN instead writes a checkpoint in every database and
# then ends SQL Server in an orderly way.
set -euo pipefail

cd "$(dirname "$0")/.."

SERVICE=sqlserver
SQLCMD=/opt/mssql-tools18/bin/sqlcmd
WAIT_HEALTHY_SECONDS=120
WAIT_EXIT_SECONDS=60

container_id=$(docker compose ps -q "$SERVICE" 2>/dev/null || true)
if [ -z "$container_id" ]; then
    echo "Der Datenbank-Container ist bereits gestoppt. Nichts zu tun."
    exit 0
fi

# SHUTDOWN needs a working connection: if SQL Server is still starting, wait for it.
health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}kein Healthcheck{{end}}' "$container_id")
waited=0
while [ "$health" = "starting" ] && [ "$waited" -lt "$WAIT_HEALTHY_SECONDS" ]; do
    [ "$waited" -eq 0 ] && echo "SQL Server startet noch, warte bis er bereit ist ..."
    sleep 2
    waited=$((waited + 2))
    health=$(docker inspect -f '{{.State.Health.Status}}' "$container_id")
done
if [ "$health" != "healthy" ]; then
    echo "Fehler: SQL Server ist nicht bereit (Status: $health), sauberes Herunterfahren nicht möglich." >&2
    echo "Notfalls hart stoppen mit: docker compose stop (beim nächsten Start läuft dann eine Wiederherstellung)." >&2
    exit 1
fi

echo "Fahre SQL Server per SHUTDOWN herunter ..."
# The connection is closed by the server during SHUTDOWN, so sqlcmd's exit code
# is not meaningful here; success is checked below via the container state.
docker compose exec -T "$SERVICE" sh -c \
    'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec '"$SQLCMD"' -S localhost -U sa -C -Q "SHUTDOWN"' || true

waited=0
while [ "$(docker inspect -f '{{.State.Running}}' "$container_id")" = "true" ]; do
    if [ "$waited" -ge "$WAIT_EXIT_SECONDS" ]; then
        echo "Fehler: Der Container läuft nach ${WAIT_EXIT_SECONDS}s immer noch." >&2
        echo "Bitte prüfen mit: docker compose logs --tail 30 $SERVICE" >&2
        exit 1
    fi
    sleep 1
    waited=$((waited + 1))
done

# Let Compose register the stopped state (the container has already exited).
docker compose stop "$SERVICE" >/dev/null 2>&1

exit_code=$(docker inspect -f '{{.State.ExitCode}}' "$container_id")
echo "SQL Server sauber beendet (Exit-Code des Containers: $exit_code)."

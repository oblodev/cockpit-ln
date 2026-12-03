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
WAIT_EXIT_SECONDS=60          # after a confirmed SHUTDOWN
WAIT_EXIT_UNCONFIRMED_SECONDS=5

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
# sqlcmd returns 1 even after a successful SHUTDOWN (the server closes the
# connection), so its exit code cannot tell success from failure. The reliable
# signal is SQL Server's own confirmation message, which is checked here.
shutdown_output=$(docker compose exec -T "$SERVICE" sh -c \
    'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec '"$SQLCMD"' -S localhost -U sa -C -Q "SHUTDOWN"' 2>&1) || true
echo "$shutdown_output"
shutdown_confirmed=false
if printf '%s' "$shutdown_output" | grep -q "Server shut down by request"; then
    shutdown_confirmed=true
else
    echo "Warnung: SQL Server hat SHUTDOWN nicht bestätigt (Ausgabe siehe oben)." >&2
    WAIT_EXIT_SECONDS=$WAIT_EXIT_UNCONFIRMED_SECONDS
fi

waited=0
while [ "$(docker inspect -f '{{.State.Running}}' "$container_id")" = "true" ]; do
    if [ "$waited" -ge "$WAIT_EXIT_SECONDS" ]; then
        echo "Fehler: Der Container läuft nach ${WAIT_EXIT_SECONDS}s immer noch; SQL Server wurde nicht heruntergefahren." >&2
        echo "Der Container läuft weiter. Bitte prüfen mit: docker compose logs --tail 30 $SERVICE" >&2
        exit 1
    fi
    sleep 1
    waited=$((waited + 1))
done

# Let Compose register the stopped state (the container has already exited).
if ! compose_output=$(docker compose stop "$SERVICE" 2>&1); then
    echo "Warnung: SQL Server ist beendet, aber 'docker compose stop' ist fehlgeschlagen:" >&2
    echo "$compose_output" >&2
    exit 1
fi

exit_code=$(docker inspect -f '{{.State.ExitCode}}' "$container_id")
if [ "$shutdown_confirmed" = true ]; then
    echo "SQL Server sauber beendet (Exit-Code des Containers: $exit_code)."
else
    echo "Warnung: Der Container ist beendet (Exit-Code $exit_code), aber ohne SHUTDOWN-Bestätigung." >&2
    echo "Ob sauber heruntergefahren wurde, ist unklar; beim nächsten Start ggf. Wiederherstellung im Log." >&2
    exit 1
fi

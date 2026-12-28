# shellcheck shell=bash
# Shared by the scripts here. ENVIRONMENT is "production" (default) or "staging"; each has its own settings file,
# containers and volumes, so they can share a machine without sharing data.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENVIRONMENT="${ENVIRONMENT:-production}"
ENV_FILE="${ENV_FILE:-$ROOT/.env.$ENVIRONMENT}"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/infra/backups/$ENVIRONMENT}"

die() { echo "error: $*" >&2; exit 1; }

compose() {
  [[ -f "$ENV_FILE" ]] || die "$ENV_FILE not found. Create it with infra/scripts/generate-secrets.sh"
  docker compose --project-name "vedamind-$ENVIRONMENT" --env-file "$ENV_FILE" \
    -f "$ROOT/infra/docker-compose.prod.yml" "$@"
}

setting() { # setting NAME: its value in the settings file, or nothing
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}

# Runs a PostgreSQL tool where the database is: in its container, or here when PG_LOCAL=1 (with the usual PGHOST,
# PGUSER, PGPASSWORD), which is how the tests run it.
pg() {
  if [[ "${PG_LOCAL:-0}" == 1 ]]; then "$@"; else compose exec -T postgres "$@"; fi
}

# shellcheck disable=SC2034  # used by the scripts that source this file
db_settings() {
  if [[ "${PG_LOCAL:-0}" == 1 ]]; then
    DB="${PGDATABASE:?}" DB_USER="${PGUSER:?}"
  else
    DB="$(setting POSTGRES_DB)" DB_USER="$(setting POSTGRES_USER)"
  fi
}

sql() { # sql DATABASE QUERY
  pg psql -X -q -At -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$1" -c "$2" < /dev/null
}

row_counts() { # one "table count" line per table
  local query
  query="$(sql "$1" "SELECT string_agg(format('SELECT %L || '' '' || count(*) FROM %I', tablename, tablename), ' UNION ALL ' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'public'")"
  if [[ -n "$query" ]]; then sql "$1" "$query" | sort; fi
}

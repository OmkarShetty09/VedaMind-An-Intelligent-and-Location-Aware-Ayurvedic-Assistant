#!/usr/bin/env bash
# Restores a backup.
#   infra/scripts/restore.sh --check [file]     rehearsal: restores into a separate database, reports, deletes it
#   infra/scripts/restore.sh --replace <file>   puts the backup in place of the live database
# The backup is always restored into a new database first, all or nothing. --replace then swaps the names and keeps
# the replaced database, so a wrong choice can be undone.
source "$(dirname "$0")/_common.sh"
db_settings

mode="${1:-}"
file="${2:-}"
if [[ -z "$file" && "$mode" == --check ]]; then
  file="$(find "$BACKUP_DIR" -maxdepth 1 -name 'vedamind-*.dump' 2>/dev/null | sort | tail -n 1)"
fi
[[ "$mode" == --check || "$mode" == --replace ]] || die "usage: $0 --check [file] | --replace <file>"
[[ -f "$file" ]] || die "backup not found: ${file:-none in $BACKUP_DIR}"
if [[ -f "$file.sha256" ]]; then
  (cd "$(dirname "$file")" && sha256sum --quiet -c "$(basename "$file").sha256") || die "the file has changed since the backup"
fi

stamp="$(date -u +%Y%m%d%H%M%S)"
new="${DB}_restore_$stamp"
drop_new() { sql postgres "DROP DATABASE IF EXISTS \"$new\"" || true; }
trap drop_new EXIT

started="$(date +%s)"
sql postgres "CREATE DATABASE \"$new\" OWNER \"$DB_USER\""
pg pg_restore -U "$DB_USER" -d "$new" --no-owner --no-privileges --single-transaction --exit-on-error < "$file"
counts="$(row_counts "$new")"
[[ "$(awk '$1 == "django_migrations" {print $2}' <<< "$counts")" -gt 0 ]] || die "the backup holds no VedaMind tables"
echo "Restored $(basename "$file") in $(($(date +%s) - started)) s:"
awk '$2 > 0 {printf "  %-45s %s\n", $1, $2}' <<< "$counts"

[[ "$mode" == --replace ]] || { echo "Rehearsal finished. The live database was not touched."; exit 0; }

if [[ "${CONFIRM:-}" != "$DB" ]]; then
  read -r -p "This replaces the $ENVIRONMENT database. Type its name ($DB) to go on: " answer
  [[ "$answer" == "$DB" ]] || die "not confirmed; nothing changed"
fi
old="${DB}_before_$stamp"
[[ "${PG_LOCAL:-0}" == 1 ]] || compose stop backend celery-worker celery-beat rag
sql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DB' AND pid <> pg_backend_pid()" > /dev/null
# One transaction: there is no moment without a database under the live name.
sql postgres "BEGIN; ALTER DATABASE \"$DB\" RENAME TO \"$old\"; ALTER DATABASE \"$new\" RENAME TO \"$DB\"; COMMIT"
trap - EXIT
[[ "${PG_LOCAL:-0}" == 1 ]] || compose start rag backend celery-worker celery-beat
echo "Done. The previous database is kept as $old; drop it when you are sure."

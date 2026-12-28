#!/usr/bin/env bash
# Proves that a backup brings lost data back. Needs a local PostgreSQL and PGHOST, PGUSER, PGPASSWORD.
# Works on databases of its own (backup_test*), never on a real one.
set -euo pipefail
cd "$(dirname "$0")"
export PG_LOCAL=1 PGDATABASE=backup_test CONFIRM=backup_test
BACKUP_DIR="$(mktemp -d)"
export BACKUP_DIR
q() { psql -X -q -At -v ON_ERROR_STOP=1 -d "${2:-backup_test}" -c "$1"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
drop_all() {
  q "SELECT datname FROM pg_database WHERE datname LIKE 'backup\_test%'" postgres | while read -r db; do
    q "DROP DATABASE \"$db\"" postgres
  done
}
drop_all
trap drop_all EXIT

q "CREATE DATABASE backup_test" postgres
q "CREATE TABLE django_migrations (id int); INSERT INTO django_migrations VALUES (1);
   CREATE TABLE users (id int PRIMARY KEY, name text); INSERT INTO users SELECT n, 'user ' || n FROM generate_series(1, 500) n"
before="$(q "SELECT md5(string_agg(u::text, '' ORDER BY id)) FROM users u")"

./backup.sh > /dev/null
file="$(ls "$BACKUP_DIR"/*.dump)"

./restore.sh --check > /dev/null || fail "rehearsal"
[[ "$(q "SELECT count(*) FROM pg_database WHERE datname LIKE 'backup\_test\_%'" postgres)" == 0 ]] || fail "rehearsal left a database"
echo "ok: rehearsal leaves nothing behind"

q "DELETE FROM users WHERE id > 10; UPDATE users SET name = 'damaged'"
CONFIRM=no ./restore.sh --replace "$file" < /dev/null > /dev/null 2>&1 && fail "replaced without confirmation"
[[ "$(q "SELECT count(*) FROM users")" == 10 ]] || fail "unconfirmed restore changed data"
echo "ok: nothing is replaced without confirmation"

./restore.sh --replace "$file" > /dev/null
[[ "$(q "SELECT md5(string_agg(u::text, '' ORDER BY id)) FROM users u")" == "$before" ]] || fail "restored data differs"
echo "ok: lost and damaged rows are back, identical"

head -c 2000 "$file" > "$BACKUP_DIR/cut.dump"
./restore.sh --check "$BACKUP_DIR/cut.dump" > /dev/null 2>&1 && fail "accepted a truncated backup"
echo x >> "$file"
./restore.sh --check "$file" > /dev/null 2>&1 && fail "accepted a changed backup"
[[ "$(q "SELECT count(*) FROM users")" == 500 ]] || fail "a bad backup changed data"
echo "ok: damaged backups are refused and change nothing"

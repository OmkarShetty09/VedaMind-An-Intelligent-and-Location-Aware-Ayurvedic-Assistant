#!/usr/bin/env bash
# Backs up the database: accounts, conversations, safety rules and the indexed knowledge base.
#   ENVIRONMENT=production infra/scripts/backup.sh
# The file appears under its final name only once it is complete and readable. Files older than KEEP_DAYS are
# deleted, but never the newest three. Copy the folder to another machine: a backup on the same disk does not
# survive the disk.
source "$(dirname "$0")/_common.sh"
KEEP_DAYS="${KEEP_DAYS:-14}"
db_settings

mkdir -p "$BACKUP_DIR"
name="vedamind-$(date -u +%Y%m%dT%H%M%SZ).dump"
partial="$BACKUP_DIR/.$name.partial"

pg pg_dump -U "$DB_USER" -d "$DB" --format=custom --no-owner --no-privileges > "$partial"
pg pg_restore --list < "$partial" > /dev/null || die "the backup cannot be read back; see $partial"

mv "$partial" "$BACKUP_DIR/$name"
(cd "$BACKUP_DIR" && sha256sum "$name" > "$name.sha256")
echo "Backup: $BACKUP_DIR/$name ($(du -h "$BACKUP_DIR/$name" | cut -f1))"

find "$BACKUP_DIR" -maxdepth 1 -name 'vedamind-*.dump' -printf '%f\n' | sort -r | tail -n +4 | while read -r old; do
  if [[ -n "$(find "$BACKUP_DIR/$old" -mtime "+$KEEP_DAYS")" ]]; then
    rm -f "${BACKUP_DIR:?}/${old:?}" "${BACKUP_DIR:?}/${old:?}.sha256"
    echo "Deleted old backup $old"
  fi
done

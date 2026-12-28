#!/usr/bin/env bash
# Releases the checked-out commit, or goes back to an earlier one. A person runs this; nothing calls it automatically.
#   ENVIRONMENT=staging infra/scripts/deploy.sh
#   infra/scripts/deploy.sh                      production, asks for confirmation
#   infra/scripts/deploy.sh --rollback <commit>  starts images built by an earlier release
# Rolling back does not undo database migrations. If a migration is the problem, use restore.sh as well.
source "$(dirname "$0")/_common.sh"
cd "$ROOT"

if [[ "${1:-}" == --rollback ]]; then
  RELEASE="$(git rev-parse --short "${2:?which commit?}")"
  docker image inspect "vedamind-backend:$RELEASE" > /dev/null || die "no images for $RELEASE on this machine"
else
  [[ -z "$(git status --porcelain --untracked-files=no)" ]] || die "uncommitted changes: a release must be a commit"
  RELEASE="$(git rev-parse --short HEAD)"
fi
export RELEASE

[[ -f "$ENV_FILE" ]] || die "$ENV_FILE not found. Create it with infra/scripts/generate-secrets.sh"
[[ -n "$(setting DOMAIN)" ]] || die "DOMAIN is empty in $ENV_FILE"
[[ -n "$(setting GEMINI_API_KEY)" ]] || die "GEMINI_API_KEY is empty in $ENV_FILE"
compose config --quiet

if [[ "$ENVIRONMENT" == production && "${CONFIRM:-}" != "$RELEASE" ]]; then
  read -r -p "Release $RELEASE to PRODUCTION ($(setting DOMAIN)). Type the commit to go on: " answer
  [[ "$answer" == "$RELEASE" ]] || die "not confirmed; nothing changed"
fi

[[ "${1:-}" == --rollback ]] || compose build
if [[ -n "$(compose ps --status running -q postgres)" ]]; then
  "$ROOT/infra/scripts/backup.sh"
fi
profiles=()
if [[ -s "${ALERT_WEBHOOK_FILE:-$ROOT/infra/monitoring/alert_webhook_url}" ]]; then profiles=(--profile monitoring); fi
# --wait returns once every health check passes, and fails otherwise.
if ! compose "${profiles[@]}" up -d --no-build --wait --wait-timeout 240; then
  compose ps
  die "release $RELEASE did not become healthy. Go back with: $0 --rollback <previous commit>"
fi
compose exec -T backend curl -fsS http://localhost:8000/healthz
mkdir -p "$BACKUP_DIR"
echo "$(date -u +%FT%TZ) $RELEASE" >> "$BACKUP_DIR/releases.log"
echo "Release $RELEASE is running."

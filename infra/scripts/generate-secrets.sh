#!/usr/bin/env bash
# Creates the settings file of an environment with random secrets, or adds the ones it lacks. Never changes a value.
#   ENVIRONMENT=staging infra/scripts/generate-secrets.sh
source "$(dirname "$0")/_common.sh"
touch "$ENV_FILE"
chmod 600 "$ENV_FILE"

add() { # add NAME VALUE
  grep -qE "^$1=" "$ENV_FILE" || { echo "$1=$2" >> "$ENV_FILE"; echo "added $1"; }
}
random() { openssl rand -hex 32; } # hex, because the database password also goes into a URL

add DOMAIN ""
add POSTGRES_DB vedamind
add POSTGRES_USER vedamind
for name in POSTGRES_PASSWORD DJANGO_SECRET_KEY JWT_SIGNING_KEY RAG_ADMIN_TOKEN GF_ADMIN_PASSWORD; do
  add "$name" "$(random)"
done
add GEMINI_API_KEY ""
add GROQ_API_KEY ""
for name in LLM_PRIMARY_MODEL LLM_CHEAP_MODEL LLM_FALLBACK_MODEL GEMINI_EMBEDDING_MODEL EMBEDDING_DIM; do
  add "$name" "$(sed -n "s/^$name=//p" "$ROOT/.env.example")"
done
echo "Fill in DOMAIN and GEMINI_API_KEY in $ENV_FILE"

#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"

# Build the RAG index: data/raw -> chunks -> embeddings -> pgvector + manifest.
# The development stack, unless the settings file of a server is there.
if [[ -f "$ENV_FILE" ]]; then
  run() { compose exec -T rag "$@"; }
else
  run() { docker compose -f "$ROOT/docker-compose.yml" exec -T rag "$@"; }
fi

echo "==> Scanning corpus sources"
run python -m app.ingestion status

echo ""
echo "==> Verifying corpus rights manifests"
run python -m app.ingestion validate || {
    echo "Corpus validation failed. Fix the issues above before ingesting."
    exit 1
}

echo ""
echo "==> Ingesting corpus"
run python -m app.ingestion ingest "$@"

echo ""
echo "==> Post-ingestion report"
run python -m app.ingestion report

echo "Corpus ingested successfully."

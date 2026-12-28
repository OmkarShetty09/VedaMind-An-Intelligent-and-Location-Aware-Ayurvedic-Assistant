#!/usr/bin/env bash
# Validates infra/nginx with a throwaway certificate. Uses a local nginx if there is one, docker otherwise.
set -euo pipefail
cd "$(dirname "$0")/../nginx"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/certs"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=test.invalid" \
  -keyout "$tmp/certs/privkey.pem" -out "$tmp/certs/fullchain.pem" 2>/dev/null
if command -v nginx >/dev/null; then
  cp -r nginx.conf snippets "$tmp/"
  sed -i "/http2 on;/d" "$tmp/nginx.conf"  # distributions still ship versions that do not know this directive
  sed -i "s#/etc/nginx/certs#$tmp/certs#; s#/etc/nginx/snippets#$tmp/snippets#" "$tmp/nginx.conf"
  sed -i "s/listen 80 /listen 8080 /; s/listen 443 /listen 8443 /; s#/dev/stdout#$tmp/access.log#; s#/dev/stderr#$tmp/error.log#" "$tmp/nginx.conf"  # no root needed
  nginx -t -c "$tmp/nginx.conf" -g "pid $tmp/nginx.pid;"
else
  docker run --rm -v "$PWD/nginx.conf:/etc/nginx/nginx.conf:ro" -v "$PWD/snippets:/etc/nginx/snippets:ro" \
    -v "$tmp/certs:/etc/nginx/certs:ro" nginx:1.28-alpine nginx -t
fi

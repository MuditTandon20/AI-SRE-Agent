#!/usr/bin/env bash
# Creates infra/public/.env with generated secrets. Safe to rerun: existing values are kept.
#   ./infra/public/setup.sh demo.example.com
# Without a domain, pass the server address as 203-0-113-9.sslip.io (dashes, not dots).
set -euo pipefail
cd "$(dirname "$0")"
site="${1:-}"
if [[ ! -f .env ]]; then
  [[ "$site" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Usage: $0 <domain or 203-0-113-9.sslip.io>" >&2; exit 1; }
  umask 077
  read -rsp "OpenAI API key (hidden; press Enter to start with the rules baseline only): " key
  echo
  {
    echo "SITE_ADDRESS=$site"
    for name in API_TOKEN DB_OWNER_PASSWORD DB_API_PASSWORD DB_WORKER_PASSWORD DB_SEED_PASSWORD; do
      echo "$name=$(openssl rand -hex 32)"
    done
    echo "OPENAI_API_KEY=$key"
    echo "LLM_DAILY_USD_CAP=0.50"
    echo "LLM_TOTAL_USD_CAP=5"
  } > .env
  echo "Created infra/public/.env (readable only by you)."
elif [[ -n "$site" ]]; then
  echo "infra/public/.env already exists; edit it to change the address or key." >&2
fi
chmod 600 .env
docker compose up -d --build --wait --wait-timeout 600
# Queues any incident that has no LLM result yet, for example after adding the key.
docker compose restart seeder
docker compose ps

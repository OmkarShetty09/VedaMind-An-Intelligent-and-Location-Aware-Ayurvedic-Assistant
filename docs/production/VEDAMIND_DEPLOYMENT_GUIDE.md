# Deployment guide

One Linux server with Docker, 4 CPU cores and 8 GB of memory. **Nothing deploys by itself: a person runs `deploy.sh` and
confirms.** Development, staging and production are separate: own server (or at least own folder), own settings file, own
database.

| | Compose file | Settings file |
|---|---|---|
| Development | `docker-compose.yml` | `.env` |
| Staging | `infra/docker-compose.prod.yml` | `.env.staging` |
| Production | `infra/docker-compose.prod.yml` | `.env.production` |

Only nginx (ports 80 and 443) can be reached from outside.

## First time

1. Point the domain at the server and clone the repository.
2. Create the settings: `ENVIRONMENT=staging infra/scripts/generate-secrets.sh`. Then set `DOMAIN` and `GEMINI_API_KEY`
   in the file, and `GROQ_API_KEY` so that answers continue when Gemini fails. Never commit the file.
3. Put the certificate in `infra/nginx/certs/` as `fullchain.pem` and `privkey.pem`, for example from certbot. After each
   renewal, reload nginx: `docker compose --env-file .env.staging -f infra/docker-compose.prod.yml exec nginx nginx -s reload`.
4. Optional: put a webhook address in `infra/monitoring/alert_webhook_url`. This turns on Prometheus and the alerts.
5. Release: `ENVIRONMENT=staging infra/scripts/deploy.sh`.
6. Load the knowledge base: `ENVIRONMENT=staging infra/scripts/seed-rag-corpus.sh`. If Gemini's daily limit stops it, run
   it again; finished passages are kept.
7. Create an administrator: `... exec backend python manage.py createsuperuser`.
8. Measure with the real key, on staging: `... exec rag python -m app.evaluation.retrieval`.
9. Go through the [checklist](VEDAMIND_PRODUCTION_CHECKLIST.md).

## Releasing a new version

`infra/scripts/deploy.sh` refuses uncommitted changes, checks the settings, asks you to type the commit, builds, backs up
the database, starts the new version and waits until every part is healthy.

**Going back:** `infra/scripts/deploy.sh --rollback <commit>` starts the earlier images. It does not undo database
changes; if those are the problem, restore the backup taken by the release
([recovery plan](VEDAMIND_DISASTER_RECOVERY_PLAN.md)).

## Every day

Add to cron on the server:

```
15 2 * * *  cd /srv/vedamind && ENVIRONMENT=production infra/scripts/backup.sh
45 2 * * 0  cd /srv/vedamind && ENVIRONMENT=production infra/scripts/restore.sh --check
```

and copy the backup folder to another machine.

## Settings worth knowing

| Setting | Meaning |
|---|---|
| `WEB_CONCURRENCY`, `WEB_THREADS` | Web processes (3) and threads in each (32) |
| `CHAT_STREAMS_PER_PROCESS` | Answers at once per process (24). Keep it well below `WEB_THREADS` |
| `MIN_SIMILARITY` | How close a passage must be to count as relevant |
| `DAILY_TOKEN_BUDGET` | AI tokens per person per day |
| `NUM_PROXIES` | Proxies in front of Django: 1. With a CDN in front, raise it, or sign-in limits will count the wrong address |

## Monitoring

`/livez`: the process runs. `/healthz`: database, Redis and answer service. `/metrics`: numbers for Prometheus. The last
two are closed from outside. Prometheus and Alertmanager listen on the server itself only; use an SSH tunnel. Each alert
in `infra/monitoring/alerts.yml` says what to do. Logs are JSON, limited in size, and joined by a correlation id across
both services. They contain no messages, medicines or coordinates.

## Not tested

GitHub builds and starts the stack on every change, but this guide has not been followed on a real server. Do staging first.

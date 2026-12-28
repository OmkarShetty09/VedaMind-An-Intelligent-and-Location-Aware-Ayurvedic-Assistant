# Disaster recovery

| | Target | Basis |
|---|---|---|
| Data lost at most | 24 hours | Daily backup, and one before each release |
| Time to restore, server intact | Minutes | Measured: 2 s for the database (1,850 passages, few users) |
| Time to rebuild on a new server | About 2 hours | **Estimate, never practised** |

Everything that cannot be recreated is in PostgreSQL: accounts, profiles, chats, safety rules, audit log and indexed
passages. Redis holds only caches, limits and short-lived tasks. Settings files are not in the backup: **keep
`.env.production` in a password manager.** Without its signing keys everyone has to sign in again.

## What was tested

`infra/scripts/test-backup.sh` does this on its own database, and CI runs it on every change:

| Test | Result |
|---|---|
| Delete 490 of 500 rows, damage the rest, restore | All 500 back, identical |
| Restore without confirmation | Refused, nothing changed |
| Truncated or altered backup | Refused, nothing changed |
| Rehearsal | Leaves no database behind |

The app's own database was also backed up (4.4 MB), restored under another name and opened by the app: no pending
migrations, safety rules present, all 1,850 passages searchable.

## What to do

**Data lost or damaged**

1. Stop writes: `docker compose --env-file .env.production -f infra/docker-compose.prod.yml stop backend celery-worker celery-beat`
2. `infra/scripts/restore.sh --check <file>` and look at the row counts.
3. `infra/scripts/restore.sh --replace <file>`. The replaced database is kept as `..._before_<time>`.
4. Start again: `infra/scripts/deploy.sh --rollback <current commit>`, then try sign-in, a question and a turmeric with
   warfarin question.
5. Drop the kept database once you are sure.

**A bad release:** `infra/scripts/deploy.sh --rollback <commit>`.

**Server lost:** new server, clone, settings file, certificate, last backup into the backup folder. Start `postgres`
alone, `restore.sh --replace <file>`, then `deploy.sh`.

**A secret leaked:** replace it in the settings file and release again. New Django and JWT keys sign everyone out.
Replace AI keys at the provider first.

| Failure | What users see |
|---|---|
| Gemini down | Answers from Groq, then Ollama if set up |
| All AI down | The sources that would have been used, with an explanation |
| Embeddings down | Search by words only |
| Redis down | Slower, still working |
| Safety check down | No answers, on purpose |
| Too many people | "Please try again in a minute"; urgent replies still work |

## Still to do

Copies on another machine, encrypted. One practice rebuild on an empty server. A named person who gets the alerts.

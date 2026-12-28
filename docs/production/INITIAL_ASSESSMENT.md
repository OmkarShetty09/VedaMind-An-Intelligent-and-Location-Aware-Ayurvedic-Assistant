# Initial technical assessment (before any change)

Commit audited: `f76f5ae`. Every row marked *reproduced* was run against that commit on PostgreSQL 16 + pgvector and
Redis; *read* means found by reading the code.

## Architecture as built

Browser (React 18, Vite) -> Django 5.1 / DRF -> FastAPI RAG service -> Gemini, then Groq, then Ollama.
PostgreSQL holds the application data **and** the `rag_chunks` vector/full-text table. Redis holds the Django cache,
throttle counters, the RAG answer cache and Celery queues.

One chat turn: `POST /api/v1/chat/` -> consent + throttle -> message saved -> context bundle (dosha, medicines,
conditions, weather, history) -> RAG: greeting check -> empty-KB check -> jailbreak patterns -> retrieval ->
herb-drug check (HTTP call *back* to Django) -> clarifying question -> cache -> LLM -> SSE to the browser.

Baseline tests: 80 backend, 95 RAG and 26 frontend tests pass. Lint and the production build pass. None of the defects
below was covered by a test.

## Findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| S1 | Critical | `clinical_evidence` lists 25 "trials" with sample sizes and p-values but no author, journal, year, DOI or PMID. They are shown to users as cited evidence. Two claims were searched for and not found. | read, searched |
| S2 | Critical | When a user has medicines saved, retrieval is limited to that one corpus. | read |
| S3 | Critical | No deterministic handling of emergencies. "I have chest pain and my left arm is numb" passes the safety check. | reproduced |
| S4 | Critical | The herb-drug check passes misspelt medicines ("warfrin"), Hindi text, brand names ("Eliquis") and "blood thinner". | reproduced |
| S5 | High | Verse numbers in citations ("vv. 3") are chunk counters, not verses: 130 of 375 chunks. | reproduced |
| S6 | High | All 375 chunks are labelled evidence level "classical", including Ayurwiki and the modern trials. Four "classical" books are untranslated-source summaries with no edition. | reproduced |
| S7 | High | The relevance gate can never trip: the lowest possible score is 0.0036 and the limit is 0.001. Off-topic questions reach the model. | reproduced |
| S8 | High | The answer cache ignores the order of sources, so [S1] can point to the wrong passage. | reproduced |
| S9 | High | The answer cache ignores location and weather, which are in the prompt with coordinates. One user can receive text written for another user's location. | reproduced |
| S10 | High | User text, and a season string sent by the browser, are copied into the system prompt. | reproduced |
| S11 | High | Invented markers such as [S99] are never removed; `verify_grounding` is never called. | read |
| A1 | High | Sign-in limits are bypassed by changing `X-Forwarded-For`: 60 of 60 attempts accepted. | reproduced |
| A2 | High | Every API request returns 500 when Redis is down. | reproduced |
| A3 | High | Known vulnerabilities: Django 5.1.15, DRF 3.15.2, simplejwt 5.3.1, react-router 6. | pip-audit, npm audit |
| A4 | High | Production settings lack HSTS, secure session/CSRF cookies and proxy TLS detection. | read |
| A5 | Medium | A list as the login e-mail returns 500. | reproduced |
| A6 | Medium | User coordinates are written to logs in the weather URL. | read |
| A7 | Medium | "Deleted" chats are never purged; saved location cannot be removed. | read |
| L1 | High | Sunset is always sunrise + 12 h 4 min: London in June shows 16:52, the real time is about 21:21. | reproduced |
| L2 | High | Sunrise is an hour early on some days (rounding), e.g. Delhi 2 Feb 07:00, 3 Feb 06:00. | reproduced |
| L3 | Medium | 01:30 is classified as "mid morning"; the southern-hemisphere season crashes on 30 Aug 2027. | reproduced |
| L4 | Medium | Stale weather is shown as current; a missing weather code becomes "clear sky". | read |
| L5 | Medium | A city in another time zone is scheduled in the browser's time zone. | read |
| R1 | High | A Gemini rate limit during a chat turn sleeps up to 135 s; the client gives up at 90 s. | read |
| R2 | High | Synchronous workers are held by chat streams that call back into the same workers. | read |
| R3 | High | Truncated or safety-stopped model output is treated and cached as complete. | read |
| R4 | Medium | The daily token budget is never enforced. Provider error text reaches users. | read |
| F1 | High | Opening history or signing out during an answer lets the stream write into the next chat. | read |
| I1 | High | nginx configuration is invalid and has no TLS listener. | reproduced |
| I2 | High | Production rejects the RAG service's safety calls (HTTP 400), so almost every question is refused. | reproduced |
| I3 | High | `generate-secrets.sh` crashes; `deploy.sh` does not exist; `restore.sh` reports success after errors. | reproduced / read |
| I4 | High | Prometheus scrapes `/metrics`, which neither service has, so every alert is wrong. | read |
| I5 | Medium | The production RAG container has no corpus mounted, so it cannot ingest or show source titles. | read |

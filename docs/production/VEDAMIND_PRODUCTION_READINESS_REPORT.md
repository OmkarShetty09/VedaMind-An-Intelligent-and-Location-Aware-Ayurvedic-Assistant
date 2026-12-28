# VedaMind production readiness report

28 December 2026. Compared: commit `f76f5ae` (before) and `main` after the production readiness work (after).
Every number here was produced by running the code. Things that could not be run are listed under
[Not verified](#not-verified), not assumed.

## Executive summary

**Condition.** VedaMind is now fit for a private staging server. It should not be opened to the public until the five
release conditions below are met.

**What was wrong.** The original looked finished, and its tests passed, but it could not have run in production: the web
server configuration was invalid, and Django rejected the safety check's own calls. More seriously, chest pain got no
urgent reply, a misspelt "warfrin" passed the herb-medicine check, verse numbers in 130 citations were made up by the
code, and 25 invented-looking "clinical trials" were shown as evidence.

**What was done.** All of these are fixed and have regression tests. The knowledge base grew from 375 passages (277 after
removing link lists, repeats and unverified trials) to 4,461: 137 more chapters of the
Charaka and Sushruta Samhitas in translation, and 453 journal articles whose licence, authors and link are recorded.

**Main risks left.** No clinician has reviewed the safety rules. No answer written by a real AI model has been measured.
The containers have only run on a test machine, never on a real server.

## Production readiness score

Scores are a judgement; the evidence is what counts.

| Area | Score /10 | Evidence |
|---|---|---|
| Architecture | 8 | Clear split between backend, answer service and web server. The existing design was kept. |
| Code quality | 8 | 251 backend, 220 answer-service and 33 website tests pass; lint clean. |
| Security | 8 | No known vulnerable packages (pip-audit, npm audit). Sign-in limits, access control and token tampering retested. The access token is still in localStorage. |
| AI / RAG reliability | 6 | Right source found for 111 of 117 questions. Measured with a stand-in for Gemini's embeddings; no live AI. |
| Ayurvedic safety | 6 | 42 of 42 safety test questions handled as expected, through the running app. Only 18 interaction rules, none reviewed by a clinician. |
| Database | 8 | Imports replace data in one transaction, refuse to shrink it by half, and resume. Restore proven. |
| Performance | 7 | 50 people at once: no failed answers, 3.9 s for the slowest 5%, with a stand-in AI on one 4-core machine. |
| Frontend UX | 8 | No automated accessibility findings on the pages tested, phone and desktop, light and dark. No screen-reader test by a person. |
| Scalability | 6 | One server. The limit measured is about 19 new answers a second on 4 cores. |
| Monitoring | 7 | 11 alerts, each with an action; rules pass `promtool`. Never seen firing on a live server. |
| Disaster recovery | 7 | Backup, rehearsal, restore and refusal of damaged files tested on real data. Off-site copies are still to be set up. |

## Findings

| Severity | Identified | Fixed | Remaining |
|---|---|---|---|
| Critical | 4 | 4 | 0 |
| High | 26 | 25 | 1 (safety rules not reviewed by a clinician) |
| Medium | 18 | 14 | 4 (no way to reset a password; token in localStorage; relevance limit not set for Gemini; non-commercial licences) |

The first 33 findings are in [INITIAL_ASSESSMENT.md](INITIAL_ASSESSMENT.md). Found while testing the fixes:

| Severity | Finding | Status |
|---|---|---|
| High | "My child swallowed a bottle of tablets" and "I stopped taking my insulin" got ordinary answers | Fixed, tested |
| High | The local AI fallback (Ollama) could never work: it sent an empty authorization header | Fixed, tested over real HTTP |
| High | The production backend could not start: its metrics folder did not exist when the database was prepared | Fixed; an automatic check now starts the whole stack |
| High | The background worker stopped at once on a fresh install: a library refused the pinned Redis version | Fixed; the same check asks the worker |
| Medium | "What is ama?" was stopped for anyone on warfarin, because "ama" was read as misspelt "amla" | Fixed; all 470 topic words are now tested |
| Medium | In the dark theme, answers, notices and typed text were nearly invisible | Fixed, checked in a browser |
| Medium | The import script refused to run while any source was set aside on purpose | Fixed |
| Medium | With 476 journal articles, trials pushed the classics and definitions out of the answers | Fixed: they get a second vote in the ranking |
| Medium | An import stopped by the Gemini daily limit lost everything it had embedded | Fixed, tested |
| High | No clinician has reviewed the interaction rules and emergency wording | **Open** |
| Medium | No way to reset a forgotten password; token in localStorage; relevance limit; licences | **Open** |

## Final release decision

# CONDITIONALLY PRODUCTION READY

Staging: yes. Public launch: only after all five conditions hold.

1. A qualified clinician reviews the 18 interaction rules, the caution texts and the emergency replies.
2. With a real Gemini key, `app.evaluation.retrieval` and `app.evaluation.end_to_end` are run and the written answers
   are read by someone who knows the subject. `MIN_SIMILARITY` is adjusted if the first shows it is wrong.
3. The production stack is built and started on a staging server with a real domain and certificate, and the
   [checklist](VEDAMIND_PRODUCTION_CHECKLIST.md) is completed there.
4. Backups are copied to another machine, and one is restored from there.
5. The use is confirmed as non-commercial, or the non-commercial sources are removed (see the RAG report).

## Not verified

| What | Why |
|---|---|
| Answers written by Gemini or Groq: accuracy, speed, cost, unsupported claims | No API key here |
| Search with Gemini embeddings | No API key; a local model (e5-small) stood in |
| The production stack on a real server, with a real domain and certificate | No server. On every change GitHub builds the images, starts everything except monitoring with a throwaway certificate, and asks the website, the API and the worker |
| Live weather and city search | Those sites are blocked here; covered by tests with simulated replies |
| The daily safety digest by e-mail | No mail server |
| Medical correctness of the rules and sources | Needs a clinician |

## Reports

[Security](VEDAMIND_SECURITY_AUDIT.md) · [AI safety](VEDAMIND_AI_SAFETY_AUDIT.md) ·
[RAG evaluation](VEDAMIND_RAG_EVALUATION_REPORT.md) · [Performance](VEDAMIND_PERFORMANCE_REPORT.md) ·
[Deployment](VEDAMIND_DEPLOYMENT_GUIDE.md) · [Disaster recovery](VEDAMIND_DISASTER_RECOVERY_PLAN.md) ·
[Checklist](VEDAMIND_PRODUCTION_CHECKLIST.md)

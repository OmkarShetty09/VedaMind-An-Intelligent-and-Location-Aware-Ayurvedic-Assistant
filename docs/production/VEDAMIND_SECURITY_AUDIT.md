# Security audit

Method: reading the code, reproducing each problem on the original commit, fixing it, and attacking the running app
again. Guides: OWASP Top 10 (2021) and ASVS. This was not a penetration test by an independent party.

## Fixed

| Problem | Before | After |
|---|---|---|
| Sign-in limit bypassed by a forged `X-Forwarded-For` | 60 of 60 attempts accepted | Behind nginx, with a new forged address each time: 10 accepted, then 15 of 15 refused (429) |
| Vulnerable packages | npm: 17 (4 critical, 7 high); Python backend: 24 | npm 0; both Python services 0 |
| Redis down | Every request 500 | Sign-in and pages work; limits fail over |
| Production settings | No HSTS, secure cookies or proxy TLS | Set; `manage.py check --deploy` reports no issues (2 checks silenced on purpose in the settings) |
| nginx | Configuration invalid, no TLS | TLS, HSTS, CSP without inline scripts, rate limits; `/metrics` and `/healthz` closed to the internet |
| Default secrets | `generate-secrets.sh` crashed | Generated, file mode 600; the stack refuses to start without them |
| Location in logs | Coordinates in the weather URL | Removed; stored location rounded to about 1 km |
| Deletion | Chats never purged; location could not be removed | Users can delete location, chats and account |
| Prompt injection | User and browser text copied into the system prompt | Treated as data; unknown values refused |
| Provider errors shown to users | Yes | Logged only |

## Retested on the running app

| Test | Result |
|---|---|
| Read, delete or write to another person's conversation | 404, 404, 404 |
| Token with `alg: none`, token with a changed signature | 401, 401 |
| Six private addresses without signing in | 401 on all |
| Making yourself staff through the profile | Ignored |
| SQL in the message, city search and herb name | Handled as text |
| 200,000-character message; list instead of text | 400, 400 |
| Answer service without or with a wrong token | 422, 401 |
| Another website calling the API (CORS) | Not allowed |
| Deleting an account with the wrong password | 400 |
| Refresh cookie | HttpOnly, SameSite=Strict, limited to `/api/v1/auth/` |
| API keys in the files or git history | None found by pattern search |

## OWASP Top 10

| Category | State |
|---|---|
| A01 Access control | Checked per user in every query; tested |
| A02 Cryptography | TLS 1.2+, HSTS, Django password hashing |
| A03 Injection | Django ORM and parameterised SQL; React escapes text; CSP |
| A04 Insecure design | Safety check cannot be skipped: if it fails, no answer is given |
| A05 Misconfiguration | Fixed as above; database, Redis and answer service are not published |
| A06 Outdated components | Audited in CI on every change |
| A07 Authentication | Limits, rotating refresh tokens, revocation on sign-out |
| A08 Integrity | Lock file for the website. Python packages are pinned by minor version, not by hash |
| A09 Logging | Safety decisions audited without the user's words; alerts defined |
| A10 Server-side requests | Fixed hosts only |

## Open

| Severity | What | Why it stays | Suggested |
|---|---|---|---|
| Medium | Access token in `localStorage` is readable by any script on the page | Moving it changes how every request signs in | Keep it in memory and renew from the cookie. Until then the CSP blocks foreign scripts |
| Medium | No password reset | New feature that needs a mail service | Add Django's reset by e-mail link. Until then an administrator sets a new password |
| Low | Python packages without hashes | Changes the install on every platform | `pip-compile --generate-hashes` |
| Low | Development accounts have public passwords in `.env.example` | Used by the Windows setup | Production never creates them; ports in the development stack now listen on this computer only |

# Production checklist

[x] was run and passed here. [ ] is still to be done.

## Before the public launch

- [ ] Clinician has reviewed interaction rules, cautions and emergency replies
- [ ] `app.evaluation.retrieval` run with the real Gemini key; `MIN_SIMILARITY` confirmed
- [ ] `app.evaluation.end_to_end` run with the real key; written answers read by someone who knows the subject
- [ ] Emergency and helpline numbers (written for India) suit the audience
- [ ] Non-commercial use confirmed, or those sources removed
- [ ] Privacy policy and terms published: health details are stored
- [ ] A licence file for the repository

## Safety

- [x] Urgent messages get the fixed reply without the AI (13 of 13)
- [x] Unsafe herb-medicine pairs stopped, also misspelt, in Hindi, Kannada and by brand (17 of 17)
- [x] No answer when the safety check fails
- [x] Amounts and invented citations removed

## Security

- [x] No known vulnerable packages
- [x] Access control, token tampering and sign-in limits retested
- [x] nginx configuration valid; app tried behind it with TLS
- [ ] `https://` on the real domain, HTTP redirects, certificate renews by itself
- [ ] `/metrics` and `/healthz` give 404 from outside the real server
- [ ] Administrator has a strong, unique password

## Release

- [x] All tests, lint and the website's production build
- [x] Compose files valid; missing secrets stop the start
- [ ] CI green on the pull request
- [ ] Images build; stack healthy on staging
- [ ] Rollback tried on staging

## Data

- [x] Backup and restore, including damaged files
- [ ] Nightly backup and weekly rehearsal in cron
- [ ] Copies on another machine, and one restored from there
- [ ] `.env.production` in a password manager

## Operation

- [x] Alert rules valid
- [ ] A test alert reaches a person
- [ ] Mail server settings (the app has none yet, so the daily safety digest cannot be sent)
- [ ] A way to reset a forgotten password (the app has none; until then an administrator does it in /admin)
- [x] 50 people at once with a stand-in AI
- [ ] The same on staging with a small number of real answers

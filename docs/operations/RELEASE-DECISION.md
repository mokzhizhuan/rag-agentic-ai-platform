# Release decision

Each use has its own gate. A passed gate says nothing about the ones below it.

| Use | Decision | Why |
|---|---|---|
| **Local demo**, synthetic documents | **Go** | Automated tests, a measured holdout and the restore rehearsal pass |
| **Private staging**, a few known people | **Go after the open checks below** | The full stack ran in containers with synthetic people, but never on a real server |
| **Public production** | **No** | Human review, live identity, live restore and role enforcement are missing |

## Open before private staging

- [ ] Start the stack on the real server and repeat the checks in [Staging server](STAGING-SERVER.md), including IPv4, IPv6, UDP and the certificate for the real name.
- [ ] Add swap and watch memory for a day, including one 20-page scan. In a short test the services used about 5 GB, and the language model 3.3 of its 3.5 GB.
- [ ] Make an encrypted backup on the server and restore it into a separate, empty installation.
- [ ] Confirm the provider's firewall. This repository changes no firewall and keeps your SSH rules.

## Open before public production

- [ ] Two people independently review the answers ([how](../MEASURED-RELIABILITY.md#review-answers-by-hand)). None has so far.
- [ ] Enforce roles. `core/rbac.py` only logs what it would decide, so every signed-in person can use every feature on their own data.
- [ ] Test sign-in, sign-out, expired and removed accounts with the real identity server.
- [ ] Try each connected repository server that will be used; the adapter was tested against imitated replies only.
- [ ] Store audit codes outside the server on a schedule. The command exists; nothing runs it.
- [ ] An outside security review.

## Not part of this repository

**Plans, payments, renewals and billing events do not exist in this code**, so renewal failure, cancellation, plan limits and duplicate billing events could not be tested here. They belong to Cedar and stay an open gate there. What exists here, and is tested, is a daily limit on model use per person that settles every call exactly once.

## Cedar compatibility

There is one Python implementation. Cedar's own repository, server and archives were **not read or changed**, and nothing here copies code to it.

```bash
python3 deploy/staging/prepare.py manifest
```

lists what a deployment of this code needs: migrations in order, setting names, secret names, images, feature defaults, ports and memory limits.

1. Compare the list with Cedar's settings. A name that is missing there uses the default shown.
2. Try `python manage.py migrate --plan` on a **copy** of Cedar's database. `connectors` is a new app; `chat`, `knowledge` and `enterprise_workflows` add tables and optional columns only.
3. Keep Cedar's own branding. Name and colours live in the front end; no Python code depends on them.
4. Turn new parts on one at a time: `RAG_RESEARCH_READER`, `RAG_DOCUMENT_LAYOUT`, then `RAG_SOURCES`.
5. Roll back as in [Staging server](STAGING-SERVER.md#upgrade-and-roll-back).

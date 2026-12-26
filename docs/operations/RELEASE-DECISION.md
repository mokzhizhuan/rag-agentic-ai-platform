# Release decision

Each use has its own gate. A passed gate says nothing about the ones below it.

## Support for reworded questions: hold

Measured once on a new sealed set of 160 questions. All four quality gates were missed: 95 of 103 needed correct answers, 27 of 36 reworded, 39 of 40 linked, 29 of 31 refusals. **Correct refusals fell from 32 to 29 of 32**, which alone is a reason to wait. The speed goal was reached. Details: [Measured reliability](../MEASURED-RELIABILITY.md).

- Research stays a choice people make, and Standard stays the default.
- `RAG_RESEARCH_REWORDED` is now `0` by default. The failing stage is the small model that judges evidence.
- The default was **not measured on a sealed set**; the 160 questions were used up by the version above. On the opened sets it refused every question it had to refuse, and got 371 of 439 right.
- Next: a stronger judge, tried on opened sets, then a new sealed set. `qwen2.5:1.5b` was twice as fast and no better on two of three development sets, and needs 1.6 GB more memory, too much for an 8 GB server.

The table below is about the parts released earlier.

| Use | Decision | Why |
|---|---|---|
| **Local demo**, synthetic documents | **Go** | Automated tests, a measured holdout and the restore rehearsal pass |
| **Private staging**, a few known people | **Go after the open checks below** | The full stack ran in containers with synthetic people, but never on a real server |
| **Public production** | **No** | Human review, live identity checks, a live restore and an outside security review are missing |

## Open before private staging

- [ ] Start the stack on the real server and repeat the checks in [Staging server](STAGING-SERVER.md), including IPv4, IPv6, UDP and the certificate for the real name.
- [ ] Add swap and watch memory for a day, including one 20-page scan. In a short test the services used about 5 GB, and the language model 3.3 of its 3.5 GB.
- [ ] Make an encrypted backup on the server and restore it into a separate, empty installation.
- [ ] Confirm the provider's firewall. This repository changes no firewall and keeps your SSH rules.

## Open before public production

- [ ] Two people independently review the answers ([how](../MEASURED-RELIABILITY.md#review-answers-by-hand)). None has so far.
- [ ] Test sign-in, sign-out, expired and removed accounts with the real identity server. Roles, their removal and an ended sign-in were tested with Keycloak in containers.
- [ ] Give every person a role and check it: [Roles and access](ACCESS-ROLES.md).
- [ ] Try each connected repository server that will be used. Gitea 1.24 was tested; GitHub and GitHub Enterprise were not.
- [ ] Store audit codes outside the server on a schedule. The command exists; nothing runs it.
- [ ] An outside security review.

## Closed with this release

- Roles are enforced on every route and in every worker, and a server that others can reach does not start without that.
- The evidence judge, text recognition and all services ran together within the memory limits of an 8 GB server, on a 16 GB machine.

## Not part of this repository

**Plans, payments, renewals and billing events do not exist in this code**, so renewal failure, cancellation, plan limits and duplicate billing events could not be tested here. They belong to Cedar and stay an open gate there. What exists here, and is tested, is a daily limit on model use per person that settles every call exactly once.

## Cedar compatibility

There is one Python implementation. Cedar's own repository, server and archives were **not read or changed**, and nothing here copies code to it.

```bash
python3 deploy/staging/prepare.py manifest
```

lists what a deployment of this code needs: migrations in order, setting names, secret names, images, feature defaults, ports and memory limits, every API route with the role it needs, and the open checks from this page.

1. Compare the list with Cedar's settings. A name that is missing there uses the default shown.
2. Try `python manage.py migrate --plan` on a **copy** of Cedar's database. `connectors` is a new app; the others only add tables, optional columns and short text columns that start empty.
3. Keep Cedar's own branding. Name and colours live in the front end; no Python code depends on them.
4. Give Cedar's people the roles from [Roles and access](ACCESS-ROLES.md) **before** the first start. Without a role they can only sign in.
5. Turn new parts on one at a time: `RAG_RESEARCH_READER`, `RAG_EVIDENCE_JUDGE`, `RAG_DOCUMENT_LAYOUT`, then `RAG_SOURCES`.
6. Roll back as in [Staging server](STAGING-SERVER.md#upgrade-and-roll-back).

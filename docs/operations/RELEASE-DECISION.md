# Release decision

Each use has its own gate. A passed gate says nothing about the ones below it.

## Maintenance cycle of 27 December 2026

| Use | Decision | What changed |
|---|---|---|
| **Local demo** | Go | All 19 end-to-end checks pass in one run |
| **Private staging** | Shipped version only, after the open checks below | Uploads are read by updated libraries, a backup was restored into an empty stack, answers are about a quarter faster. Still never run on a real server |
| **Public production** | **No** | Human review, a real 8 GB server, a review of the findings in the container images, live identity checks and an outside security review are missing |

**After the trial of the same day:** all 19 end-to-end checks and all 17 trial checks pass in one run each with the shipped settings. The decisions stay as they are. Until now the 19 checks had only been run in full with the compact experiment on. Human reviews: 0.

Nothing below changed: both experiments stay off and on hold. The default Research mode now refuses some near misses it answered wrongly before. That was measured on opened sets only.

## The two Research experiments: hold

Measured twice, on the sixth and seventh sealed sets, against the shipped version. Details: [Measured reliability](../MEASURED-RELIABILITY.md).

| Gate, fixed before each run | Compact, sets 6 and 7 | Evidence route, sets 6 and 7 |
|---|---|---|
| 103 of 128 correct | 83 and 92, **missed** | 93 and 99, **missed** |
| 36 of 48 reworded | 18 and 23, **missed** | 21 and 25, **missed** |
| 41 of 48 linked | 38 and 38, **missed** | 42 and 43, passed |
| 31 of 32 refusals | 31 and 32, passed | 29 and 32, missed once |
| Fits a small server beside Standard | 336 of 336 requests with the shipped version, whole stack inside 7.4 GB, passed there | 5.9 GB for models, **no** |
| A real server with 4 processors and 8 GB | **Open** | Not planned |
| Standard at most 10% slower | Passed in each run with Standard alone. One of seven runs beside Research was slower, right after a restart | Not measured there |
| No access to other people's data, nothing charged twice | Passed in the end-to-end run and the regression | Passed in the regression |
| Reviewed answers without unsupported statements | **Open**: no person has reviewed any | **Open** |

- `RAG_RESEARCH_COMPACT` and `RAG_RESEARCH_ROUTING` stay `0`. Research stays opt-in, Standard stays the default.
- **Local demo**: fine to switch on and show.
- **Private staging**: the experiments, no. The shipped version may go ahead after the open checks below. **Set `OLLAMA_EMBED_MAPPED=1`**: without it the chat model failed to start in 4 of 6 tries in one test and in none of 6 in another. It stays off by default until someone decides.
- **Public production**: no.
- The largest open issue: 55 of 96 reworded questions are still missed by compact, 50 by the route. About 40 variants did not change that. It needs a better judge that fits in 1 GB, not more tuning. Until there is one, major work on answers is frozen: [Maintenance handoff](../MAINTENANCE.md).

## The evidence route: hold

Measured once against the shipped version on a fifth sealed set. Details: [Measured reliability](../MEASURED-RELIABILITY.md).

| Gate, fixed before the run | Result | |
|---|---|---|
| 103 of 128 correct | 101 | Missed |
| 36 of 48 reworded | 28 | Missed |
| 40 of 48 linked | 41 | Passed |
| 31 of 32 refusals | 30 | Missed |
| No fewer refusals or links than shipped | 30 and 41, shipped 30 and 32 | Passed |
| Speed for four people and for Standard | 33% faster, 5% faster | Passed |
| Fits 8 GB without swap | 5.9 GB for models alone when Standard is used too | **Missed** |
| Reviewed answers without unsupported statements | No person has reviewed any | **Open** |

- `RAG_RESEARCH_ROUTING` stays `0`. Research stays opt-in, Standard stays the default.
- **Local demo** with 16 GB: fine to switch on and show. **Private staging** on 8 GB: no, the check refuses it. **Public production**: no.
- The largest open issue: 19 of 29 misses are reworded questions the judge refuses. More memory-friendly progress would be one embedding model for both jobs, which needs every document indexed again.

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
- [ ] Decide about `OLLAMA_EMBED_MAPPED=1` (above) and start the real server three times after indexing documents.
- [ ] Add swap and watch memory for a day, including one 20-page scan. In a short test the services used about 5 GB, and the language model 3.3 of its 3.5 GB.
- [ ] Make an encrypted backup on the server with `scripts/operations/backup.py` and restore it into a separate, empty installation. Rehearsed with invented data only.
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

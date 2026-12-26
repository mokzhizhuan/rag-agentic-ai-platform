# Roles and access

The server checks a role on **every** API route and again in every background worker. Unknown routes, methods and roles are refused. Hiding a page in the browser is only a convenience.

| Role | Opens |
|---|---|
| `rag-user` | Everything with your own content: assistant, documents, connected sources, files, workflows, background agents, and reading the measured results |
| `rag-ai-engineer` | AI search, comparisons, evaluation, run history, diagnostics |
| `rag-auditor` | Reading evaluations, run history, diagnostics and audit records |
| `rag-operator` | Run history, diagnostics, integrations |
| `rag-content-creator`, `rag-knowledge-manager`, `rag-workflow-designer` | Only the assistant plus files, documents or workflows. For people who should not have all of `rag-user` |
| `rag-admin` | All of the above |

Give people `rag-user`, plus other roles where needed. The full list per route is in `backend/core/rbac_policy.py`; the server does not start when a route is missing from it.

**No role opens another person's content.** Ownership is checked separately, and administrators get no exception. Service accounts own nothing and may use nothing.

## Before you update an existing installation

Until now roles were only recorded, so an account without a role could use everything. After the update it can only sign in.

1. Give every person `rag-user`, and at least one person `rag-admin`. Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode AddRole -User alice -Role rag-user
```

Ubuntu staging server:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec -T keycloak bash /opt/rag/keycloak-admin.sh add-role alice rag-user
```

In the development stack, use **Users → Role mapping** in Keycloak.

2. Let running and waiting background work finish. Work that was queued before the update has no recorded sign-in and is refused.
3. Update, and let the administrator sign in once.
4. Check. This prints numbers, never names, and fails while no administrator can sign in:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec backend python manage.py access
```

## End someone's access

Windows, role and current sign-in in one step:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode RemoveRole -User alice -Role rag-user
```

Ubuntu: remove the role or the account in Keycloak, then end the current sign-in with the person's ID (`keycloak-admin.sh id alice`):

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec backend python manage.py access --revoke PERSON-ID
```

Without the second step, the current sign-in lasts until its token runs out: five minutes with Keycloak's default.

| What | When it stops |
|---|---|
| New requests, lists, downloads, streams | At once |
| An answer being written | Before it is saved. The first words of a normal streamed answer may already be on the screen; a research answer is shown only after the check |
| Queued work | Refused when a worker picks it up |
| Running work | Its result is not kept |
| Copies from connected sources | Hidden at once |

An older sign-in never brings back a role that a newer one no longer has. Background work for someone who has not signed in for 72 hours is refused (`RAG_ACCESS_MAX_AGE_HOURS`).

## Go back

Do not switch enforcement off on a server that others can reach; it would not start. `RAG_ACCESS_MODE=shadow` works only together with `RAG_ISOLATED_DEVELOPMENT=1` on a server that answers on localhost. It logs decisions without applying them.

If the roles are wrong, correct them in Keycloak. To return to the previous version, follow [Upgrade and roll back](STAGING-SERVER.md#upgrade-and-roll-back) on a copy that nobody else can reach.

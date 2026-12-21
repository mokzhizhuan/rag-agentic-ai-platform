# Deploy Cedar Workspace for staging

Cedar Workspace uses the same application and identity roles as RAG Workspace. The cloud stack builds the Cedar frontend, serves it through Caddy, and runs Django and its existing Celery scheduler on a single Linux VM. PostgreSQL, the job broker, private files, and local Ollama models have separate persistent volumes. The gateway is the only service with host ports.

## Prepare the VM

Install Docker Engine with Compose v2 and Python 3. Point a DNS hostname at the VM and allow inbound TCP 80 and 443 so Caddy can issue certificates and serve HTTPS. Limit SSH access to operators.

From the repository root:

```bash
install -m 600 deploy/.env.example .env.cloud
```

Run the copy command for a new installation. Set the real `CEDAR_HOST`, a random Django secret, a database password, and a Keycloak bootstrap admin password in `.env.cloud`. Keep these values on the VM. Use the same hostname in the renderer:

```bash
python3 deploy/render-identity-realm.py cedar.example.com
docker compose --env-file .env.cloud -f compose.cloud.yml config --quiet
docker compose --env-file .env.cloud -f compose.cloud.yml up -d --build
docker compose --env-file .env.cloud -f compose.cloud.yml exec -T ollama ollama pull llama3.2
docker compose --env-file .env.cloud -f compose.cloud.yml exec -T ollama ollama pull nomic-embed-text
```

Use your configured model names if you changed them. Preserve the embedding model used by any imported knowledge data. This staging configuration runs Ollama on CPU. Provision enough memory and disk for the selected models.

## Verify the first deployment

1. Open `https://cedar.example.com/api/health/live/` and check that the API returns HTTP 200.
2. Open `https://cedar.example.com/auth/admin/`. In the `rag-app` realm, create an invited user, set a password, and assign the `rag-user` realm role.
3. Sign in through `https://cedar.example.com/` as the invited user. Check the Cedar branding, upload a sample document, ask a question with a known answer, and verify the citation.
4. Submit a background job and confirm it completes. Sign out and confirm the browser returns to the Cedar URL.
5. Check `docker compose --env-file .env.cloud -f compose.cloud.yml ps -a`. The migration service should exit successfully and the runtime services should stay up.

The realm template imports when Keycloak creates the realm. If the public hostname changes after setup, also update the existing `rag-frontend` client's redirect URIs, web origins, and post-logout URI in Keycloak. The PostgreSQL volume contains both the application and identity databases. Preserve it and the private media volume when updating the stack.

This configuration targets an invite-only, single-VM staging deployment using Ollama. External model providers, Langflow, off-VM backups, a restore drill, and a production rollout need their own configuration and verification.

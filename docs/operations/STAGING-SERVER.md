# Run RAG Workspace on a public staging server

For one Ubuntu server with 4 processors and 8 GB of memory, such as a Cedar staging server. `compose.staging.yml` hardens the [network stack](SELF-HOSTED-NETWORK.md) and leaves that stack, its branding and its data unchanged. Nothing here copies anything to the Cedar repository.

**Use a separate server from any live Cedar system.** Both need ports 80 and 443, and 8 GB is not enough for two.

## Before you start

- Ubuntu with Docker Engine, Docker Compose 2.24.4 or newer, Python 3 and a DNS name pointing at the server (IPv4, and IPv6 if it has one).
- About 7 GB of memory is assigned in total, so add swap if the server has none.
- Keep your existing SSH rules. Docker opens published ports ahead of `ufw`, so `ufw` alone does not protect a container. Here only the gateway publishes ports; the rest is separated by Docker networks. Use your provider's firewall as a second layer: allow 80, 443 and your own SSH address.

```bash
sudo ss -ltnp | grep -E ':(80|443) '
```

This should print nothing. If it prints something, stop: another service uses these ports.

## Check, then start

These two commands start nothing:

```bash
python3 deploy/staging/prepare.py setup rag-staging.example.com
```

```bash
python3 deploy/staging/prepare.py check
```

`setup` writes random passwords to `secrets/staging` and never prints them. `check` reads the final Compose configuration and fails if anything except the gateway publishes a port, runs as an unexpected root user, has extra privileges, no limits, no health check, a password in its environment, or a way to the internet it does not need.

Start it:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml up -d --build
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec ollama ollama pull llama3.2
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec ollama ollama pull granite-embedding:278m
```

Add a person. The temporary password must be 16 or more characters from `0-9a-f`:

```bash
openssl rand -hex 12 | tee /dev/tty | docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec -T keycloak bash /opt/rag/keycloak-admin.sh add-user alice rag-user
```

From another computer, only 80 and 443 should answer. Check both `curl -4` and `curl -6` against `https://<name>/api/health/live/`, and that `https://<name>/auth/admin/` returns 404.

## What the overlay changes

| Service | Account | Networks | Memory |
|---|---|---|---|
| gateway | 10001 | edge (public), web | 128 MB |
| keycloak | 1000 (image default) | web, data | 896 MB |
| backend | 10001, read-only files | web, data, cache, models | 1 GB |
| celery-worker | 10001, read-only files | data, cache, broker, models | 896 MB |
| db | starts as root, runs as postgres | data | 768 MB |
| redis-cache, redis-broker | 999, read-only files | cache, broker | 64, 128 MB |
| ollama | root (no other account in the image) | models, downloads | 3.5 GB |

- All networks except `edge` and `downloads` have no route to the internet. **Online AI providers therefore do not work here**; that is deliberate for staging.
- The Keycloak administration pages and master realm answer 404 publicly. Use the command above, or an SSH tunnel to the container.
- Every service drops all Linux privileges except those listed in the file. None can reach the Docker socket.

## Upgrade and roll back

1. Take a backup (below) and write down the current commit: `git rev-parse HEAD`.
2. Update the code, run `prepare.py check`, then the start command again. Migrations run first; the web service waits for them.
3. The research and tools release adds one database migration to `chat` (0011), one to `enterprise_workflows` (0005) and three to `knowledge` (0012–0014), and one Python package, `mcp`.
4. The evidence and sources release adds the `connectors` app (0001), the Python package `pdfplumber` and the system package `tesseract-ocr` with three languages, so the image is about 200 MB larger. Existing documents keep working; upload a PDF again to read its tables or scans.

5. The linked evidence and roles release adds `core` 0002, `chat` 0012–0013, `connectors` 0002, `enterprise_workflows` 0006, `knowledge` 0015 and `artifacts` 0007. No new packages. **Give everyone a role first**, and let waiting work finish: [Before you update](ACCESS-ROLES.md#before-you-update-an-existing-installation).

`python3 deploy/staging/prepare.py manifest` lists every migration, setting name, secret name, image, port and memory limit of the current code, without values.

To roll back, undo those migrations with the **new** code still running, then check out the old commit and start again. This deletes tool requests, drafts, call reservations and stored measurements, and the expiry date and source of saved memories. Documents and conversations stay.

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml run --rm migrate python manage.py migrate knowledge 0011
```

Repeat with `chat 0010` and `enterprise_workflows 0004`. If in doubt, restore the backup instead.

To undo only the linked evidence and roles release, use `chat 0011`, `core 0001`, `connectors 0001`, `enterprise_workflows 0005`, `knowledge 0014` and `artifacts 0006`. This forgets stored roles, trace IDs and retry times. Do it only on a server nobody else can reach, because the version before does not enforce roles. `RAG_EVIDENCE_JUDGE=0` switches the evidence judge off without a rollback.

To undo only the evidence and sources release, use `migrate connectors zero`. This forgets the connections; the copied documents stay as ordinary documents, and those that were hidden stay hidden. `RAG_RESEARCH_READER=0` and `RAG_DOCUMENT_LAYOUT=0` switch its other parts off without a rollback.

## Change the secrets

Do this after anyone with access leaves, and always after restoring data from elsewhere.

- [ ] **Database password:** change it in PostgreSQL first (`ALTER ROLE raguser PASSWORD …` through `docker compose exec db psql`), then replace `secrets/staging/postgres_password.txt`, then recreate all services.
- [ ] **Django key:** note each audit check result first. Replacing the key makes earlier audit events fail verification, because the key signs them.
- [ ] **Keycloak administrator:** the file only applies at the first start. Change the password in Keycloak, then update the file.
- [ ] **Provider keys**, if used elsewhere: create the new key, replace its file in `secrets/`, restart, then delete the old key at the provider.
- [ ] Sign everyone out in Keycloak and check that an old session is refused.

## Backup and restore

Stop the services that write, so files and database match, then save both databases and the private files:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml stop gateway backend celery-worker keycloak
```

```bash
mkdir -m 700 staging-backup && for d in ragdb keycloak; do docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec -T db pg_dump -U raguser -Fc "$d" > "staging-backup/$d.dump"; done
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml run --rm --no-deps -T backend tar -czf - -C /var/lib/rag/media . > staging-backup/media.tar.gz
```

Encrypt all three files before they leave the server. Type a long passphrase and keep it somewhere else:

```bash
cd staging-backup && for f in ragdb.dump keycloak.dump media.tar.gz; do gpg --symmetric --cipher-algo AES256 "$f" && rm "$f"; done && sha256sum *.gpg > checksums.txt
```

To restore, check them with `sha256sum -c checksums.txt` and open each with `gpg --output NAME --decrypt NAME.gpg`. A wrong passphrase or a changed file is refused. Keep `secrets/staging` separately: without the Django key, restored audit history no longer verifies.

Restore only into a **new, empty** installation. Start just the data services:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml up -d --wait db redis-cache redis-broker
```

```bash
for d in ragdb keycloak; do docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec -T db psql -U raguser postgres -c "DROP DATABASE IF EXISTS $d" -c "CREATE DATABASE $d"; docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec -T db pg_restore -U raguser --exit-on-error -d "$d" < "staging-backup/$d.dump"; done
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml run --rm --no-deps -T backend tar -xzf - -C /var/lib/rag/media < staging-backup/media.tar.gz
```

Check it before starting anything else:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml run --rm migrate python manage.py check_restore
```

Then forget the roles stored in the backup, so that a role removed since cannot start work:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml run --rm migrate python manage.py access --forget-all
```

`check_restore` changes nothing. It reports missing migrations, records linked to another person's records, missing files, broken audit history and unfinished work, without names or text. Then sign in as two different people and confirm each sees only their own documents.

The rehearsal of this uses synthetic people, documents, embeddings, workflows and files, with real `pg_dump`, `gpg` and `pg_restore`. It checks file hashes, owners, deleted records and refused access. It is `python manage.py test core.restore_rehearsal_test`, run where the PostgreSQL client tools and `gpg` are installed. CI runs only its damage check, because the application image does not contain those tools.

**Old Cedar backups are untrusted.** Take only database rows and document files from them, into a disposable installation first. Never restore scripts, programs, SSH keys, passwords, queues or whole disks. The operator does any real recovery; no command in this repository starts one.

## What was tested

All nine services ran together in containers with their limits, on a 4-processor, 16 GB machine without a graphics card: sign-in with four accounts, roles, a scanned table, linked answers across languages, privacy between two people and from an administrator, a role removed and a sign-in ended. The worker was killed during a research run and another finished it; the queue was stopped, and waiting work finished afterwards. Published ports, accounts, blocked internet access and a complete backup, wipe and restore were checked with a release before.

Memory in use after these steps was about 4.8 GB. **Ollama used 3.3 of its 3.5 GB**, so a larger language model does not fit, and the server needs swap. The first questions after a start took 7 to 15 seconds while the models loaded.

**Not tested:** IPv6, a real domain and certificate, a real server with 8 GB, and a full day of use.

## Who can see what

- Each record belongs to one person. The API and every database query filter on that person, and administrators get no exception: `core.owner_isolation_test` tries every registered route as another person and as an administrator.
- **Roles are enforced** on every route and in every worker: [Roles and access](ACCESS-ROLES.md). `prepare.py check` fails if a service would start without them.
- A server operator with the database password can read everything. Application roles do not change that.
- `manage.py access --revoke` ends a sign-in at once. Without it, a removed role or account works until the token expires, five minutes with Keycloak's default. Background work is checked again before it starts and before its result is kept.
- The audit chain is signed with the Django key and is ordered per person. It reveals edited events and gaps. Someone who has both the database and the key can rewrite it, and removed newest events show only when you kept a code outside the server (`ai_governance verify --anchor`). The application does not send that code anywhere; storing it elsewhere is up to you.

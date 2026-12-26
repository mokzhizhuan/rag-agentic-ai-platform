# Share RAG Workspace on your own network

This runs RAG Workspace on one computer you own and lets other people on the same private network use it in a browser. It needs no cloud account or API key. Documents, accounts, chat and the AI models stay on that computer unless you turn on [online AI providers](#online-ai-providers-optional).

Internet access is needed only to download images, packages and models during setup and updates.

## Before you start

- A computer that stays on, with Docker Desktop (or Docker Engine with Compose v2) running.
- About 5 GB of free memory with Ollama in Docker (a test with one user used 4.3 GB), more for several people or larger models.
- Ports 80 and 443 free on that computer.
- A fixed address for it. Reserve its IP address in your router if you can.

The commands below are for Windows PowerShell, from the repository folder. On Linux, use PowerShell 7 and `pwsh -File` instead.

**Your existing data is not moved.** This setup has its own accounts, documents and database. The development stack from `docker-compose.yml` is left alone and can run at the same time, but running both uses more memory.

## 1. Set up

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Setup
```

The script prints the address it found. If it is wrong, for example because a VPN is connected, pass the right one with `-Address 192.168.1.50` or a computer name that others can reach.

Add `-UseHostOllama` if Ollama already runs on this Windows or Mac computer with the models below. It avoids a second copy and can use your graphics card. Without it, Ollama runs in Docker.

Setup creates random passwords in `secrets/network` and settings in `.env.network`. Git ignores both. Running it again keeps the passwords.

## 2. Start

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Start
```

The first start builds the app and downloads the models (`llama3.2` and `granite-embedding:278m`), so it takes a while. With `-UseHostOllama`, download them yourself with `ollama pull`.

## 3. Allow other computers to connect

Run once in PowerShell **as administrator**:

```powershell
New-NetFirewallRule -DisplayName "RAG Workspace" -Direction Inbound -Protocol TCP -LocalPort 80,443 -Action Allow -Profile Private
```

This applies to networks that Windows marks as Private. Do not forward these ports from your router: this setup is for a private network, not the internet.

## 4. Trust the certificate on each computer

The connection is encrypted with a certificate made on your server, so each computer has to trust it once. Give people the file `rag-workspace-ca.crt` from the repository folder in a way you trust, such as a USB stick or shared drive. On Windows, each person runs:

```powershell
Import-Certificate -FilePath .\rag-workspace-ca.crt -CertStoreLocation Cert:\CurrentUser\Root
```

Then restart the browser. Firefox may need the file imported in its own certificate settings. Do not tell people to click through the browser warning.

## 5. Create accounts

People cannot register themselves. Create each account:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode AddUser -User alice
```

Give the person the temporary password. They choose their own at first sign-in. Accounts can be disabled or reset at `https://<address>/auth/admin/`, user `admin`, with the password in `secrets/network/keycloak_admin_password.txt`.

**Roles are enforced.** `rag-user` covers everything with a person's own content; AI search, evaluation and diagnostics need `rag-ai-engineer`. Change them with `-Mode AddRole` and `-Mode RemoveRole`. Documents and conversations are private to each account, also from administrators. See [Roles and access](ACCESS-ROLES.md).

## Everyday commands

| Mode | What it does |
| --- | --- |
| `Status` | Lists the services |
| `Stop` | Stops everything and keeps all data |
| `Start` | Starts it, and applies updates after `git pull` |
| `Backup` | Pauses the workspace briefly and saves everything to `network-backups` |
| `Restore -From <folder>` | Replaces all data with a backup, after you type `RESTORE` |

If the computer's address changes, run `Setup` with the new address and then `Start`. The certificate file stays the same.

Backups contain private documents and an admin password. Keep a copy on another disk. To move to a new computer, copy the repository and a backup there, then run `Setup` and `Restore`.

## Online AI providers (optional)

The workspace uses only Ollama until you turn online providers on. Store your keys first, as described in [Models and providers](../MODEL-PROVIDERS.md#add-a-key), then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Start -OnlineProviders On
```

The choice is remembered. Use `-OnlineProviders Off` to go back to Ollama only.

- **Privacy:** when someone picks an online provider, it receives their question and the matching passages from their documents.
- **Shared keys:** everyone who signs in uses the same keys, free limits and paid credit. Leave a paid provider's key empty if you do not want others to spend it.
- Ollama stays the default, and search always uses the local model.

## Limits

- On a computer without a graphics card, answers slow down when several people ask at once. Model calls wait in a queue, and a person may be asked to try again when it is full. Per-person limits are on.
- Each answer uses the 5 best passages, found by meaning and by exact words (`RAG_TOP_K` in `compose.self-hosted.yml`). A small model such as `llama3.2` can still say it found nothing when the answer is there; asking a more specific question can help.
- Models stay in memory for 15 minutes after the last question, so the first question after a longer break is slower. `ollama ps` shows whether a model is loaded and whether it uses the processor or the graphics card.
- Online AI providers are off unless you turn them on (see above). Web research and Langflow are not part of this setup.
- Password reset by email needs a mail server. Until you configure one in Keycloak, reset passwords from the admin page.
- One computer runs everything, so the workspace is unavailable while it is off. There has been no independent security review.

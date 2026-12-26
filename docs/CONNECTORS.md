# Connected sources

Copies chosen files from a shared folder or a Git repository into a person's Knowledge Library and keeps the copies up to date. Nothing is ever written to a source.

| Source | Support |
|---|---|
| Folder on the server | Works; tested with real folders |
| Git repository (GitHub REST format) | Tested with a real, disposable Gitea 1.24 server: private repository, read-only token, pages, rename, deletion, outage and withdrawn token. **Not tried against GitHub or GitHub Enterprise** |

## Allow a source (administrator)

Sources come from the server's settings. People choose files inside them; they cannot type a path or an address.

1. Put the folder and the source in `.env.network` (or `.env.staging`):

```
RAG_SOURCE_FOLDER=D:/Shared/Handbook
RAG_SOURCES='[{"id":"handbook","name":"Staff handbook","kind":"folder","path":"/srv/source","allow":["rag-user"]}]'
```

2. Start the workspace again. The folder is mounted read-only.

`allow` lists roles, `user:<subject>` for one person, or `*` for everyone signed in. On Linux, account 10001 needs permission to read the folder on a staging server.

A repository also needs `url`, `repository` and `branch`, for example `"url":"https://api.github.com","repository":"acme/docs","branch":"main"`. For a private one, store the token as a Docker secret and name it: `"secret":"docs_token"`. Give the token read access to that one repository. The backend and the worker both need the secret and a route to the server; the staging setup has no such route on purpose. Add `"private_network":true` only for a server on your own network.

In the development stack, `RAG_SOURCES` goes in `.env` and the path must exist inside the containers.

## Use it

**Knowledge Library → Connected sources → Connect → Choose files.** Choosing a folder also copies files added to it later. The same panel is under **Integrations**.

- Only new and changed files are read again. A renamed file keeps its document.
- A regular sync runs every hour. **Stop** ends a running one after the current file.
- A document you delete in the library does not come back.
- **Disconnect** asks whether to keep or delete the copies.

## When something goes wrong

| Situation | What happens |
|---|---|
| Role or source removed, or the source refuses access | Its documents are hidden from every search, answer, graph and preview at once. They return after the next successful sync |
| Access not confirmed for 72 hours | Hidden, because permission is uncertain |
| Long listing in several pages | All pages are read from one commit, so a push in between cannot mix two states |
| Source unreachable, listing incomplete, or suddenly empty | Nothing is deleted. The sync is tried again, later each time, and honours a requested wait |
| File deleted at the source, seen in a complete listing | The copy is deleted; its name stays as a record |
| New version cannot be indexed | The previous version stays searchable and is marked **Not updated** |
| Worker stops midway | Another one continues after five minutes with the next file |

## Protection

- Links inside the folder are never followed, at any level, and names such as `..` are refused.
- Repository calls never follow redirects. Addresses on this machine, the private network or a cloud's metadata service are refused unless the administrator allowed the private network.
- Files pass the same checks and quotas as uploads. Server paths, addresses and tokens are not shown to people, stored in the database or logged.

## Test with a real server

`backend/connectors/live_repository_test.py` runs against an empty, disposable Gitea server; the commands are at the top of the file. It is not part of CI. Never point it at a server with real repositories: it creates and deletes them.

## Limits

- One connection per person and source, 5,000 files per source, 10 MB per file.
- Each person gets their own copy.
- A role removed in Keycloak counts from the person's next request with a new token, at most five minutes later.
- File permissions inside a folder are not read: whoever may use the source may choose any of its files.

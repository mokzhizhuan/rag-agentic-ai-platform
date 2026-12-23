# RAG Workspace account theme

The Keycloak account console shows **Personal info** and **Sign-in methods**. Sign-in methods uses Keycloak's password and authenticator controls, including recovery authentication codes when enabled in the realm.

## Activate on local Docker

1. If your Keycloak container already mounts the `rag-workspace` login theme, run `docker compose restart keycloak` to load its account theme. If the mount is missing, include `-f docker-compose.login-theme.yml` with your existing Compose files and run `up -d --no-deps keycloak`.
2. In the Keycloak Admin Console, open `rag-app` → **Realm settings → Themes**. Set **Account theme** to `rag-workspace` and click **Save**.
3. Open **Manage sign-in methods** from the RAG Workspace account menu, or visit [the local account console](http://localhost:8180/realms/rag-app/account/).

## Optional recovery codes

In the bound **Browser** flow, find **Browser - Conditional 2FA** and set **Recovery Authentication Code Form** to **Alternative**, alongside **OTP Form**. Keep the **Recovery Authentication Codes** required action enabled and leave **Default action** off if enrollment should remain optional.

Under **Sign-in methods**, a test user with an authenticator can enroll recovery codes. Store those codes privately. In a fresh session, use **Try another way** on the OTP screen and choose the recovery code option to verify the fallback with the next unused code.

## Check the account console

With a disposable test account, save a personal info change and refresh to confirm it persisted. Open the password and authenticator setup screens from **Sign-in methods**. Verify the workspace return link and repeat the check at a narrow browser width.

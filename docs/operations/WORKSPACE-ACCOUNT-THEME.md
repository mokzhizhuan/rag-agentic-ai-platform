# RAG Workspace sign-in and account theme

The Keycloak sign-in, registration, password and account pages use the same colours and font as the application. They follow the light or dark setting of the device. The theme chosen inside the application does not carry over, because Keycloak runs at a different address.

The account console shows **Personal info** and **Sign-in methods**. Sign-in methods uses Keycloak's password and authenticator controls, including recovery authentication codes when enabled in the realm.

## Activate on local Docker

`docker-compose.yml` mounts the theme. A new installation also selects it. An existing installation keeps its saved realm settings, so select it once:

1. Recreate Keycloak. Users and settings are kept in PostgreSQL:

   ```powershell
   docker compose up -d --no-deps --force-recreate keycloak
   ```

2. In the [Admin Console](http://localhost:8180/admin/), open `rag-app` → **Realm settings → Themes**. Set **Login theme** and **Account theme** to `rag-workspace` and click **Save**.
3. Reload the sign-in page with Ctrl+F5, because the browser may keep the old styles. Then open **Manage sign-in methods** from the account menu, or visit [the local account console](http://localhost:8180/realms/rag-app/account/).

## Change the colours

Edit `frontend/src/tokens.css`, then copy both colour blocks into `keycloak/themes/rag-workspace/login/resources/css/workspace.css` and `account/resources/css/workspace-account.css`. CI fails if they differ.

## Optional recovery codes

In the bound **Browser** flow, find **Browser - Conditional 2FA** and set **Recovery Authentication Code Form** to **Alternative**, alongside **OTP Form**. Keep the **Recovery Authentication Codes** required action enabled and leave **Default action** off if enrollment should remain optional.

Under **Sign-in methods**, a test user with an authenticator can enroll recovery codes. Store those codes privately. In a fresh session, use **Try another way** on the OTP screen and choose the recovery code option to verify the fallback with the next unused code.

## Check the account console

With a disposable test account, save a personal info change and refresh to confirm it persisted. Open the password and authenticator setup screens from **Sign-in methods**. Verify the workspace return link and repeat the check at a narrow browser width.

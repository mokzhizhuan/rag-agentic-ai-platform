# Registration and password recovery

RAG Workspace users can sign in and request a password reset with their username or their registered email. New users choose and confirm a password at registration, then verify their email before signing in. Resetting a password preserves an enrolled authenticator and takes the user back to sign-in.

## New Keycloak realm

The bundled realm template configures the registration and password reset flows for a fresh `rag-app` realm. Configure SMTP in **Realm settings → Email** and confirm **Test connection** works before trying registration. SMTP credentials belong in Keycloak.

The post-reset redirect uses the `rag-workspace` login theme and the `rag-frontend` client’s **Home URL**, which defaults to `http://localhost:5174/`. If you use a different app URL, set the Home URL to your actual app entry point. Keycloak must be started with the theme mounted and selected under **Realm settings → Themes → Login theme**.

## Existing Keycloak realm

Open [Keycloak Admin Console](http://localhost:8180/admin/) and select `rag-app`. The existing realm keeps its saved configuration when Keycloak restarts.

1. Under **Realm settings → Login**, enable **User registration**, **Verify email**, **Forgot password**, and **Login with email**. Leave **Email as username** and **Duplicate emails** off to support both a distinct username and a unique email address.
2. Under **Authentication → Flows**, open the bound **Registration** flow. On the **Password Validation** row, open **Settings**, set the alias to `workspace-password-at-registration` if creating the configuration, enable **Always set password on register form**, and save.
3. Open the bound **Reset credentials** flow. Set the parent **Reset - Conditional OTP** row to **Disabled** if present. On **Send Reset Email**, set the alias to `workspace-password-reset-email` if creating the configuration, set **Force login after reset** to `true`, and save.
4. Under **Clients → rag-frontend → Settings**, set **Home URL** to `http://localhost:5174/` or your local app URL and save.
5. With the updated login theme mounted and selected, run `docker compose restart keycloak` from the local repo to reload its files. If the theme is missing from the dropdown, include `-f docker-compose.login-theme.yml` with your usual Compose files and run `up -d --no-deps keycloak` to apply the mount.

## Check the flow

Register a test user in a private window. Confirm that **Password** and **Confirm password** are on the registration form, that Keycloak prompts for verification after submission, and that following the email link allows sign-in. Assign the application roles needed by the test user according to your local access policy.

Sign out, then use **Forgot password?** with the user’s registered email or username. Follow the email link on the computer running RAG Workspace. After setting a new password, confirm that the app returns to sign-in and that a user who already enrolled an authenticator can sign in with their new password and existing code.

import { useState } from 'react';
import type Keycloak from 'keycloak-js';
import { configureAuthenticatorAction, removeAuthenticatorAction, type AuthenticatorStatus } from './useAuthenticators';
import './accountPage.css';

export function AccountPage({ keycloak, authenticators }: {
  keycloak: Keycloak;
  authenticators: AuthenticatorStatus;
}) {
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(false);
  const accountUrl = new URL('/account', window.location.origin);
  const signInMethods = new URL(keycloak.createAccountUrl({ redirectUri: accountUrl.href }));
  signInMethods.pathname = signInMethods.pathname.replace(/\/$/, '') + '/account-security/signing-in';

  const { preferred_username, given_name, family_name, email, email_verified } = {
    ...keycloak.tokenParsed,
    ...keycloak.idTokenParsed,
  };
  const fields = [
    ['Username', preferred_username],
    ['First name', given_name],
    ['Last name', family_name],
    ['Email address', email],
    ['Email verification', email_verified === true ? 'Verified' : email_verified === false ? 'Unverified' : 'Unavailable'],
  ];

  async function startAction(action: string) {
    setBusy(true);
    setActionError(false);
    try {
      await keycloak.login({ action, redirectUri: accountUrl.href });
    } catch {
      setActionError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="workspace-account" aria-labelledby="account-title">
      <header className="workspace-account-heading">
        <h1 id="account-title">Account</h1>
        <a className="workspace-account-button" href="/">Back to workspace</a>
      </header>

      {actionError && <p className="workspace-account-error" role="alert">Could not open the account action. Try again.</p>}

      <section className="workspace-account-card" aria-labelledby="account-profile-title">
        <h2 id="account-profile-title">Personal information</h2>
        <dl className="workspace-account-fields">
          {fields.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{typeof value === 'string' && value ? value : 'Not provided'}</dd>
            </div>
          ))}
        </dl>
        <div className="workspace-account-profile-action">
          <button className="workspace-account-button" type="button" disabled={busy} onClick={() => void startAction('UPDATE_PROFILE')}>Edit profile</button>
        </div>
      </section>

      <section className="workspace-account-card workspace-account-security" aria-labelledby="account-security-title">
        <div>
          <h2 id="account-security-title">Sign-in methods</h2>
          <p>Manage your password and authenticator app.</p>
        </div>
        <div className="workspace-account-actions">
          <button className="workspace-account-button" type="button" disabled={busy} onClick={() => void startAction('UPDATE_PASSWORD')}>Change password</button>
          {authenticators === undefined && <p role="status">Checking authenticator status…</p>}
          {authenticators === null && <p role="status">Authenticator status is unavailable. Open sign-in settings to manage it.</p>}
          {authenticators?.length === 0 && (
            <button className="workspace-account-button" type="button" disabled={busy} onClick={() => void startAction(configureAuthenticatorAction)}>Set up authenticator</button>
          )}
          {authenticators && authenticators.length > 0 && (
            <ul className="workspace-account-authenticators" aria-label="Enrolled authenticators">
              {authenticators.map(({ id, label }) => (
                <li key={id}>
                  <span>{label}</span>
                  <button className="workspace-account-button" type="button" disabled={busy} aria-label={`Remove authenticator: ${label}`} onClick={() => void startAction(`${removeAuthenticatorAction}:${id}`)}>Remove authenticator</button>
                </li>
              ))}
            </ul>
          )}
          <a className="workspace-account-link" href={signInMethods.href}>Manage authenticators and backup codes</a>
        </div>
      </section>
    </main>
  );
}

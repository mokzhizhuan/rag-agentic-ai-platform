import { ragText } from './../../ragLanguage';
import { useState, type ReactNode } from 'react';
import type Keycloak from 'keycloak-js';
import { authenticatorPreferenceKey, configureAuthenticatorAction, type AuthenticatorStatus } from './useAuthenticators';
import './authenticatorPrompt.css';
import { workspaceName } from '../../workspace';

export function rememberAuthenticatorSetup(subject: string) {
  try {
    window.localStorage.setItem(authenticatorPreferenceKey(subject), 'complete');
  } catch {
    // Storage is optional. Keycloak still retains the actual credential.
  }
}

export function AuthenticatorPrompt({ keycloak, authenticators, children }: {
  keycloak: Keycloak;
  authenticators: AuthenticatorStatus;
  children: ReactNode;
}) {
  const subject = keycloak.subject;
  const session = keycloak.sessionId ?? 'current';
  const [visible, setVisible] = useState(() => {
    if (!subject) return false;
    try {
      return window.sessionStorage.getItem(authenticatorPreferenceKey(subject)) !== session;
    } catch {
      return true;
    }
  });
  const [opening, setOpening] = useState(false);
  const [failed, setFailed] = useState(false);

  if (authenticators === undefined && visible) {
    return <main className="authenticator-screen"><p role="status">{ragText("Checking sign-in methods…")}</p></main>;
  }
  if (!visible || authenticators?.length) return children;

  if (authenticators === null && subject) {
    try {
      if (window.localStorage.getItem(authenticatorPreferenceKey(subject)) === 'complete') return children;
    } catch {
      // A browser without storage can still offer setup.
    }
  }

  function skip() {
    setVisible(false);
    if (!subject) return;
    try {
      window.sessionStorage.setItem(authenticatorPreferenceKey(subject), session);
    } catch {
      // Hiding the prompt also works when browser storage is unavailable.
    }
  }

  async function setUp() {
    setOpening(true);
    setFailed(false);
    try {
      await keycloak.login({ action: configureAuthenticatorAction, redirectUri: `${window.location.origin}/` });
    } catch {
      setFailed(true);
    } finally {
      setOpening(false);
    }
  }

  return (
    <main className="authenticator-screen">
      <section className="authenticator-card" aria-labelledby="authenticator-title">
        <p className="authenticator-brand">{workspaceName}</p>
        <h1 id="authenticator-title">{ragText("Set up an authenticator app")}</h1>
        <p>{ragText("Add a verification code to future sign-ins. You can also set this up later from your account menu.")}</p>
        <div className="authenticator-actions">
          <button type="button" disabled={opening} onClick={() => void setUp()}>{ragText("Set up authenticator")}</button>
          <button type="button" className="authenticator-skip" disabled={opening} onClick={skip}>{ragText("Skip for now")}</button>
        </div>
        {failed && <p role="alert">{ragText("Could not open authenticator setup. Try again.")}</p>}
      </section>
    </main>
  );
}

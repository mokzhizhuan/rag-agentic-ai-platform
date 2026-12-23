import React from 'react';
import { createRoot } from 'react-dom/client';
import Keycloak from 'keycloak-js';
import App from './App';
import { ragText } from './ragLanguage';
import { rememberAuthenticatorSetup } from './features/account/AuthenticatorPrompt';
import { authenticatorPreferenceKey, configureAuthenticatorAction, removeAuthenticatorAction } from './features/account/useAuthenticators';
import { identityUrl, workspaceName } from './workspace';
import './fonts/fonts.css';
import './tokens.css';
import './style.css';
import './workspace-theme.css';
import './r7-frontend-refinement.css';
import './features/shell/pages.css';
import { startTheme } from './theme';

document.title = workspaceName;
startTheme();

const keycloak = new Keycloak({
  url: identityUrl, realm: 'rag-app', clientId: 'rag-frontend'
});

let authenticatorSetupComplete = false;
let authenticatorRemoved = false;
keycloak.onActionUpdate = (status, action) => {
  if (status !== 'success') return;
  authenticatorSetupComplete = action === configureAuthenticatorAction;
  authenticatorRemoved = action?.split(':')[0] === removeAuthenticatorAction;
};

keycloak.init({ onLoad: 'login-required', pkceMethod: 'S256', checkLoginIframe: false })
  .then(() => {
    if (authenticatorSetupComplete && keycloak.subject) {
      rememberAuthenticatorSetup(keycloak.subject);
    }
    if (authenticatorRemoved) {
      if (keycloak.subject) {
        try {
          const preference = authenticatorPreferenceKey(keycloak.subject);
          window.localStorage.removeItem(preference);
          window.sessionStorage.removeItem(preference);
        } catch {
          // The live credential check still determines whether to show setup.
        }
      }
      window.history.replaceState(window.history.state, '', '/');
    }
    createRoot(document.getElementById('root')!).render(
      <React.StrictMode><App keycloak={keycloak} /></React.StrictMode>
    );
  }).catch(() => {
    console.error('Keycloak authentication failed');
    createRoot(document.getElementById('root')!).render(
      <main className="app-gate"><h1>{workspaceName}</h1><p role="alert">{ragText('The sign-in service cannot be reached. Check that this address is running, then try again.')} <code>{identityUrl}</code></p><button type="button" className="primary" onClick={() => window.location.reload()}>{ragText('Try again')}</button></main>
    );
  });

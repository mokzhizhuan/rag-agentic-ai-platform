import React from 'react';
import { createRoot } from 'react-dom/client';
import Keycloak from 'keycloak-js';
import App from './App';
import { identityUrl, workspaceName } from './workspace';
import './style.css';
import './workspace-theme.css';
import './r7-frontend-refinement.css';

document.title = workspaceName;

const keycloak = new Keycloak({
  url: identityUrl, realm: 'rag-app', clientId: 'rag-frontend'
});

keycloak.init({ onLoad: 'login-required', pkceMethod: 'S256', checkLoginIframe: false })
  .then(() => {
    createRoot(document.getElementById('root')!).render(
      <React.StrictMode><App keycloak={keycloak} /></React.StrictMode>
    );
  }).catch(() => {
    console.error('Keycloak authentication failed');
    createRoot(document.getElementById('root')!).render(
      <div style={{padding:32}}>Cannot connect to Keycloak. Check whether {identityUrl} is reachable, then refresh.</div>
    );
  });

/// <reference types="vite/client" />

const isCedar = import.meta.env.VITE_WORKSPACE_EDITION === 'cedar';
// Behind a gateway, the app, API and sign-in share one address.
const sameOrigin = isCedar || import.meta.env.VITE_SAME_ORIGIN === '1';
export const isNetworkCopy = sameOrigin && !isCedar;

export const workspaceName = isCedar ? 'Cedar Workspace' : 'RAG Workspace';
export const apiOrigin = sameOrigin ? window.location.origin : 'http://localhost:8200';
export const identityUrl = sameOrigin ? window.location.origin + '/auth' : 'http://localhost:8180';

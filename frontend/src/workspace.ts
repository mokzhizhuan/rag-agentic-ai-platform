/// <reference types="vite/client" />

const isCedar = import.meta.env.VITE_WORKSPACE_EDITION === 'cedar';

export const workspaceName = isCedar ? 'Cedar Workspace' : 'RAG Workspace';
export const apiOrigin = isCedar ? window.location.origin : 'http://localhost:8200';
export const identityUrl = isCedar ? window.location.origin + '/auth' : 'http://localhost:8180';

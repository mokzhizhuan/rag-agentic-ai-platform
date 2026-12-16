import { useMemo } from 'react';
import { permits, type RbacProfile } from '../services/rbacCandidate';
import type Keycloak from 'keycloak-js';
import { createApi } from '../services/api';
import { useWorkspaceState } from './useWorkspaceState';
import { useWorkspaceRefresh } from './useWorkspaceRefresh';
import { useArtifactActions } from './useArtifactActions';
import { useChatActions } from './useChatActions';
import { useKnowledgeActions } from './useKnowledgeActions';
export function useWorkspace(keycloak: Keycloak, profile?: RbacProfile) {
    const state = useWorkspaceState();
    const api = useMemo(() => createApi(keycloak), [keycloak]);
    const refresh = useWorkspaceRefresh({...state, ...state.messageSetters.chat}, api, profile);
    const artifacts = useArtifactActions({...state, ...state.messageSetters.create}, api, keycloak, permits(profile, 'artifact.read'));
    const chat = useChatActions({...state, ...state.messageSetters.chat}, api, keycloak, refresh.refresh);
    const knowledge = useKnowledgeActions({...state, ...state.messageSetters.documents}, api, refresh.refresh);
    return { api, ...state, ...refresh, ...artifacts, ...chat, ...knowledge };
}
export type Workspace = ReturnType<typeof useWorkspace>;

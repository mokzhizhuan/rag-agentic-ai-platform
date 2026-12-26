import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { useEffect } from 'react';
import { permits, type RbacProfile } from '../services/rbacCandidate';
export function useWorkspaceRefresh(state: WorkspaceState, api: Api, profile?: RbacProfile) {
    const { setConversations, setDocs, setDocsLoaded, setError, setMemories, setMemoryMode } = state;
    async function refresh() {
        const pending: Promise<void>[] = [];
        if (permits(profile,'knowledge.read')) pending.push(api('/api/knowledge/documents/').then(list => {setDocs(list.documents); setDocsLoaded(true);}, error => {setDocsLoaded(false); throw error;}));
        else setDocs([]);
        if (permits(profile,'chat')) {
            pending.push(api('/api/chat/conversations/').then(chats => setConversations(chats.conversations)));
            pending.push(api('/api/chat/memories/').then(personal => {setMemories(personal.memories); setMemoryMode(personal.mode === 'auto' ? 'auto' : 'manual');}));
        } else {setConversations([]);setMemories([]);setMemoryMode('manual');}
        const result = await Promise.allSettled(pending);
        if (result.some(row=>row.status==='rejected')) setError('Some authorized workspace data could not be refreshed.');
    }
    useEffect(() => { void refresh().catch(e => setError(String(e))); }, [api,profile]);
    return { refresh };
}

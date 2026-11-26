import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { useEffect } from 'react';
export function useWorkspaceRefresh(state: WorkspaceState, api: Api) {
    const { setConversations, setDocs, setError, setMemories, setMemoryMode } = state;
    async function refresh() {
        const [list, chats, personal] = await Promise.all([api('/api/knowledge/documents/'), api('/api/chat/conversations/'), api('/api/chat/memories/')]);
        setDocs(list.documents);
        setConversations(chats.conversations);
        setMemories(personal.memories);
        setMemoryMode(personal.mode === 'auto' ? 'auto' : 'manual');
    }
    useEffect(() => { void refresh().catch(e => setError(String(e))); }, []);
    return { refresh };
}

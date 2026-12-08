import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { effectiveChunking } from '../services/retrievalComparison';
import type { useWorkspaceRefresh } from './useWorkspaceRefresh';
export function useKnowledgeActions(state: WorkspaceState, api: Api, refresh: ReturnType<typeof useWorkspaceRefresh>['refresh']) {
    const {
        busy,
        file,
        query,
        ingestionEngine,
        chunkingStrategy,
        setBusy,
        setError,
        setFile,
        setNotice,
        setResults,
        setUploadFeedback
    } = state;
    async function upload() {
        if (!file || busy)
            return;
        setBusy(true);
        setError('');
        setNotice('');
        setUploadFeedback({ kind: 'info', message: `Uploading and indexing ${file.name}...` });
        try {
            const form = new FormData();
            form.append('file', file);
            form.append(
                'ingestion_engine',
                ingestionEngine
            );
            form.append('chunking_strategy', effectiveChunking(ingestionEngine, chunkingStrategy));
            const result = await api('/api/knowledge/documents/', { method: 'POST', body: form });
            if (result.status === 'ready') {
                setUploadFeedback({ kind: 'success', message: `${result.filename || file.name} uploaded and indexed successfully (${result.chunk_count} chunk${result.chunk_count === 1 ? '' : 's'}).` });
            }
            else {
                setUploadFeedback({ kind: 'error', message: `Indexing failed: ${result.error || 'Check the backend logs for details.'}` });
            }
            setFile(null);
            const input = document.getElementById('doc-file') as HTMLInputElement | null;
            if (input)
                input.value = '';
            await refresh();
        }
        catch (e) {
            const raw = e instanceof Error ? e.message : String(e);
            const statusMatch = raw.match(/(?:^|\s)(409|400|413):\s*(.*)/);
            const detail = statusMatch ? statusMatch[2] : (raw.replace(/^Error:\s*/, ''));
            const isDuplicate = statusMatch?.[1] === '409';
            setUploadFeedback({ kind: 'error', message: isDuplicate ? `Duplicate document: ${detail || 'This document already exists in your Knowledge Base.'}` : detail });
        }
        finally {
            setBusy(false);
        }
    }
    async function removeDoc(id: number) {
        if (!window.confirm('Delete this document and its chunks?'))
            return;
        try {
            await api(`/api/knowledge/documents/${id}/`, { method: 'DELETE' });
            await refresh();
            setResults([]);
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function search() {
        if (query.trim().length < 2)
            return;
        setBusy(true);
        setError('');
        try {
            const result = await api('/api/knowledge/search/', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query }) });
            setResults(result.results);
        }
        catch (e) {
            setError(String(e));
        }
        finally {
            setBusy(false);
        }
    }
    return { upload, removeDoc, search };
}

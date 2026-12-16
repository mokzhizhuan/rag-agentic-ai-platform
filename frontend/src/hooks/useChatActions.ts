import { useEffect, useRef, useState } from 'react';
import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { API, askLangflowRag } from '../services/api';
import { agentHttpError, chatSelectionError, retrievalProfileError, quotaHttpError } from '../services/integration';
import type Keycloak from 'keycloak-js';
import type { useWorkspaceRefresh } from './useWorkspaceRefresh';
import type { Memory } from '../types';
import { safeApiError } from '../services/requestPolling';
import { readChatStream } from '../services/chatStream';
import { validateChatAttachments } from '../services/chatAttachmentValidation';
export function useChatActions(state: WorkspaceState, api: Api, keycloak: Keycloak, refresh: ReturnType<typeof useWorkspaceRefresh>['refresh']) {
    const { 
        activeId, 
        busy, 
        chatFiles, 
        engine, 
        memoryDraft, 
        mode, 
        provider, 
        retrievalProfile,
        question, 
        setGraphExecution,
        setLangflowResult,
        setActiveId, 
        setBusy, 
        setChatFiles, 
        setError, 
        setMemories, 
        setMemoryDraft, 
        setMemoryFeedback, 
        setMemoryMode, 
        setMessages, 
        setNotice, 
        setPendingQuestion, 
        setQuestion, 
        setStreamSources, 
        setStreamStatus, 
        setStreamText, 
        setToolStatus 
    } = state;
    const activeRequest = useRef<AbortController | null>(null);
    const [canStopChat, setCanStopChat] = useState(false);
    const stoppable = useRef(false);
    useEffect(() => () => {
        const controller = activeRequest.current;
        activeRequest.current = null;
        controller?.abort();
    }, []);
    function stopChat() {
        const controller = activeRequest.current;
        if (!controller || !stoppable.current || controller.signal.aborted) return;
        controller.abort();
        stoppable.current = false;
        setCanStopChat(false);
        setStreamStatus('Stopping...');
    }
    async function selectConversation(id: number) {
        if (busy)
            return;
        setError('');
        setActiveId(id);
        setMessages([]);
        setStreamText('');
        setPendingQuestion('');
        setChatFiles([]);
        setStreamSources([]);
        setStreamStatus('');
        setToolStatus('');
        setGraphExecution({ route: null, nodes: [], error: '' });
        try {
            const result = await api(`/api/chat/conversations/${id}/`);
            setMessages(result.messages);
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function send() {

        if (activeRequest.current || busy) return;
        const selectionError = chatSelectionError(engine, mode, chatFiles.length) || retrievalProfileError(retrievalProfile, engine, mode, provider, chatFiles.length);
        if (selectionError) { setError(selectionError); return; }
        if (engine === 'langflow') {

            await sendLangflow();

            return;
        }
        if (busy || (question.trim().length < 2 && !chatFiles.length))
            return;
        const text = question.trim() || 'Please analyze the selected file(s).';
        const requestFiles = [...chatFiles];
        const attachmentError = validateChatAttachments(requestFiles);
        if (attachmentError) {
            setError(attachmentError);
            return;
        }
        const controller = new AbortController();
        activeRequest.current = controller;
        stoppable.current = true;
        setCanStopChat(true);
        setBusy(true);
        setError('');
        setNotice('');
        setMemoryFeedback('');
        setPendingQuestion(text + ((requestFiles.length) ? '\n[Files: ' + requestFiles.map(f => f.name).join(', ') + ']' : ''));
        setStreamText('');
        setStreamSources([]);
        setStreamStatus('Connecting...');
        setToolStatus('');
        setGraphExecution({ route: null, nodes: [], error: '' });
        setQuestion('');
        let completed = false;
        try {
            try { await keycloak.updateToken(30); } catch { throw new Error(safeApiError(401)); }
            if (!keycloak.token) throw new Error(safeApiError(401));
            controller.signal.throwIfAborted();
            const form = new FormData();
            const effectiveProvider =
                engine === 'llamaindex' || mode === 'advanced'
                    ? 'ollama'
                    : provider;

            form.append('question', text);
            form.append('provider', effectiveProvider);
            form.append('mode', mode);
            form.append('engine', engine);
            if (retrievalProfile !== 'standard') form.append('retrieval_profile', retrievalProfile);
            if (activeId !== null)
                form.append('conversation_id', String(activeId));
            requestFiles.forEach(f => form.append('files', f));
            const response = await fetch(API + '/api/chat/ask-stream/', {
                method: 'POST', headers: { 'Accept': 'text/event-stream', 'Authorization': `Bearer ${keycloak.token}` },
                body: form, signal: controller.signal, redirect: 'error', cache: 'no-store'
            });
            if (!response.ok) {
                if (response.status === 429) throw new Error(quotaHttpError(response.headers.get('Retry-After')));
                if (mode === 'advanced' && response.status < 500) {
                    const body = await response.json().catch(() => ({}));
                    throw new Error(agentHttpError(response.status, body));
                }
                throw new Error(safeApiError(response.status));
            }
            if (response.headers.get('Content-Type')?.toLowerCase().split(';')[0].trim() !== 'text/event-stream')
                throw new Error('Invalid chat streaming response');
            if (!response.body)
                throw new Error('Browser did not provide a streaming response');
            await readChatStream(response.body, ({ event, payload: validatedPayload }) => {
                controller.signal.throwIfAborted();
                // Known event fields have been checked by the stream parser.
                const payload = validatedPayload as any;
                if (event === 'graph_node')
                    setGraphExecution(v => ({ ...v, nodes: [...v.nodes, payload] }));
                if (event === 'graph_route')
                    setGraphExecution(v => ({ ...v, route: payload.route }));
                if (event === 'graph_tool_error')
                    setGraphExecution(v => ({ ...v, error: payload.message }));
                if (event === 'status')
                    setStreamStatus(payload.message || 'Working...');
                if (event === 'tool')
                    setToolStatus(`${payload.name}: ${payload.status}`);
                if (event === 'sources')
                    setStreamSources(payload.sources || []);
                if (event === 'token')
                    setStreamText(v => v + (payload.text || ''));
                if (event === 'memory_saved') {
                    const saved = Array.isArray(payload.memories) ? payload.memories : [];
                    if (saved.length) {
                        setMemories(previous => { const seen = new Set(previous.map(m => m.id)); return [...saved.filter((m: Memory) => !seen.has(m.id)), ...previous]; });
                        setMemoryFeedback(`${saved.length} new memor${saved.length === 1 ? 'y' : 'ies'} saved automatically.`);
                    }
                }
                if (event === 'error')
                    throw new Error(payload.detail || 'Chat streaming failed');
                if (event === 'done') {
                    setActiveId(payload.conversation.id);
                    setMessages(v => [...v, payload.user_message, payload.assistant_message]);
                    setStreamText('');
                    setStreamSources([]);
                    setPendingQuestion('');
                    setStreamStatus('');
                    setChatFiles([]);
                    completed = true;
                    stoppable.current = false;
        setCanStopChat(false);
                }
            }, controller.signal);
            if (activeRequest.current === controller) await refresh();
        }
        catch (e) {
            if (activeRequest.current !== controller) return;
            if (!completed) setQuestion(text);
            if (controller.signal.aborted && !completed) {
                setNotice('Response stopped in browser. Server may still finish; check history before retrying.');
                setGraphExecution({ route: null, nodes: [], error: '' });
            } else {
                setError(String(e));
                if (!completed && engine === 'langgraph') setGraphExecution(v => ({ ...v, error: String(e) }));
            }
        }
        finally {
            if (activeRequest.current === controller) {
            activeRequest.current = null;
            stoppable.current = false;
        setCanStopChat(false);
            setBusy(false);
            setStreamStatus('');
            setToolStatus('');
            if (!completed) {
                setStreamText('');
                setStreamSources([]);
                setPendingQuestion('');
            }
            }
        }
    }

    async function sendLangflow() {

        if (busy || activeRequest.current) {
            return;
        }

        const text = question.trim();
        const length = Array.from(text).length;

        if (length < 2 || length > 1000) {

            setError(
                'Question must contain 2-1000 characters.'
            );

            return;
        }

        if (chatFiles.length > 0) {

            setError(
                'Langflow supports indexed Knowledge Base documents only.'
            );

            return;
        }

        const controller = new AbortController();
        activeRequest.current = controller;
        stoppable.current = true;
        setCanStopChat(true);
        setBusy(true);
        setError('');
        setNotice('');
        setMemoryFeedback('');

        setLangflowResult(null);

        setPendingQuestion(text);
        setStreamText('');
        setStreamSources([]);
        setToolStatus('');

        setStreamStatus(
            'Executing Langflow RAG workflow...'
        );

        setGraphExecution({
            route: null,
            nodes: [],
            error: '',
        });

        setQuestion('');

        try {

            const result = await askLangflowRag(
                api,
                text,
                controller.signal
            );

            controller.signal.throwIfAborted();
            if (activeRequest.current !== controller) return;
            stoppable.current = false;
            setCanStopChat(false);
            setLangflowResult({
                question: text,
                response: result,
            });

        } catch (e) {
            if (activeRequest.current !== controller) return;
            setQuestion(text);
            if (controller.signal.aborted) {
                setNotice('Langflow response stopped in browser. Server may still be running; avoid immediately retrying.');
            } else {
                setError(e instanceof Error ? e.message : String(e));
            }
        } finally {
            if (activeRequest.current === controller) {
                activeRequest.current = null;
                stoppable.current = false;
                setCanStopChat(false);
                setBusy(false);
                setPendingQuestion('');
                setStreamStatus('');
                setStreamText('');
                setStreamSources([]);
                setToolStatus('');
            }
        }
    }

    async function removeChat(id: number) {
        if (!window.confirm('Delete this conversation?'))
            return;
        try {
            await api(`/api/chat/conversations/${id}/`, { method: 'DELETE' });
            if (activeId === id) {
                setGraphExecution({ route: null, nodes: [], error: '' });
                setActiveId(null);
                setMessages([]);
            }
            await refresh();
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function changeMemoryMode(next: 'manual' | 'auto') {
        try {
            await api('/api/chat/memories/', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: next }) });
            setMemoryMode(next);
            setMemoryFeedback(next === 'auto' ? 'Auto memory is enabled for future messages.' : 'Manual memory is enabled.');
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function saveMemory() {
        if (!memoryDraft.trim())
            return;
        try {
            await api('/api/chat/memories/', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content: memoryDraft }) });
            setMemoryDraft('');
            setMemoryFeedback('Memory saved manually.');
            await refresh();
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function deleteMemory(id: number) {
        if (!window.confirm('Delete this saved memory?'))
            return;
        try {
            await api(`/api/chat/memories/${id}/`, { method: 'DELETE' });
            await refresh();
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function fetchGraphCheckpoints(id: number) {
        return api(`/api/chat/conversations/${id}/checkpoints/`);
    }
    async function resetGraphCheckpoints(id: number) {
        await api(`/api/chat/conversations/${id}/checkpoints/`, { method: 'DELETE' });
    }
    return { canStopChat, stopChat, selectConversation, send, removeChat, changeMemoryMode, saveMemory, deleteMemory, fetchGraphCheckpoints, resetGraphCheckpoints };
}

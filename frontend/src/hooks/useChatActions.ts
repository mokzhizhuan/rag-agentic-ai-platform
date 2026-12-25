import { ragText } from '../ragLanguage';
import { useEffect, useRef, useState } from 'react';
import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { API, askLangflowRag } from '../services/api';
import { agentHttpError, chatSelectionError, retrievalProfileError, quotaHttpError } from '../services/integration';
import type Keycloak from 'keycloak-js';
import type { useWorkspaceRefresh } from './useWorkspaceRefresh';
import type { Memory } from '../types';
import { safeApiError } from '../services/requestPolling';
import { freshToken, sendRequest } from '../services/connection';
import { PartialAnswerError, readChatStream } from '../services/chatStream';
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
        memoryOff,
        setMemoriesUsed,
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
    const [chatRequestError, setChatRequestError] = useState('');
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
        setChatRequestError('');
        setError('');
        setActiveId(id);
        setMessages([]);
        setStreamText('');
        setPendingQuestion('');
        setMemoriesUsed([]);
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
    function send() {
        return sendMessage();
    }

    function editChatMessage(text: string, messageId?: number) {
        return sendMessage({ text, messageId });
    }

    async function sendMessage(edit?: { text: string; messageId?: number }): Promise<boolean> {
        if (activeRequest.current || busy) return false;
        if (edit && (engine === 'langflow' ? edit.messageId !== undefined : activeId === null || edit.messageId === undefined))
            return false;
        setChatRequestError('');
        const selectionError = chatSelectionError(engine, mode, chatFiles.length) || retrievalProfileError(retrievalProfile, engine, mode, provider, chatFiles.length);
        if (selectionError) { setChatRequestError(selectionError); return false; }
        if (engine === 'langflow') {
            return sendLangflow(edit?.text);
        }
        const draft = (edit?.text ?? question).trim();
        if (draft.length < 2 && (edit || !chatFiles.length))
            return false;
        const text = draft || 'Please analyze the selected file(s).';
        const requestFiles = [...chatFiles];
        const attachmentError = validateChatAttachments(requestFiles);
        if (attachmentError) {
            setChatRequestError(attachmentError);
            return false;
        }
        const controller = new AbortController();
        activeRequest.current = controller;
        stoppable.current = true;
        setCanStopChat(true);
        setBusy(true);
        setError('');
        setNotice('');
        setMemoryFeedback('');
        setMemoriesUsed([]);
        setPendingQuestion(text + ((requestFiles.length) ? '\n[Files: ' + requestFiles.map(f => f.name).join(', ') + ']' : ''));
        setStreamText('');
        setStreamSources([]);
        setStreamStatus('Connecting...');
        setToolStatus('');
        setGraphExecution({ route: null, nodes: [], error: '' });
        if (!edit) setQuestion('');
        let completed = false, partial = false;
        try {
            const token = await freshToken(keycloak);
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
            if (memoryOff) form.append('memory', 'off');
            if (activeId !== null)
                form.append('conversation_id', String(activeId));
            if (edit?.messageId !== undefined)
                form.append('edit_message_id', String(edit.messageId));
            requestFiles.forEach(f => form.append('files', f));
            const response = await sendRequest(API + '/api/chat/ask-stream/', {
                method: 'POST', headers: { 'Accept': 'text/event-stream', 'Authorization': `Bearer ${token}` },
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
                if (event === 'memory_used') setMemoriesUsed(payload.memories);
                if (event === 'memory_saved') {
                    const saved = Array.isArray(payload.memories) ? payload.memories : [];
                    if (saved.length) {
                        setMemories(previous => { const seen = new Set(previous.map(m => m.id)); return [...saved.filter((m: Memory) => !seen.has(m.id)), ...previous]; });
                        setMemoryFeedback(`${saved.length} new memor${saved.length === 1 ? 'y' : 'ies'} saved automatically.`);
                    }
                }
                if (event === 'done') {
                    const { user_message: userMessage, assistant_message: assistantMessage } = payload;
                    if (edit) {
                        setMessages(previous => {
                            const hasReply = previous.some(message => message.id === assistantMessage.id);
                            return previous.flatMap(message => {
                                if (message.id === userMessage.id)
                                    return hasReply ? [userMessage] : [userMessage, assistantMessage];
                                return [message.id === assistantMessage.id ? assistantMessage : message];
                            });
                        });
                    } else {
                        setActiveId(payload.conversation.id);
                        setMessages(v => [...v, userMessage, assistantMessage]);
                    }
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
            if (activeRequest.current !== controller) return false;
            if (!completed && !edit) setQuestion(text);
            if (controller.signal.aborted && !completed) {
                setNotice('Response stopped in browser. Server may still finish; check history before retrying.');
                setGraphExecution({ route: null, nodes: [], error: '' });
            } else {
                partial = e instanceof PartialAnswerError;
                setChatRequestError(e instanceof Error ? e.message : String(e));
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
                if (!completed && !partial) {
                    setStreamText('');
                    setStreamSources([]);
                    setPendingQuestion('');
                }
            }
        }
        return completed;
    }

    async function sendLangflow(revisedText?: string): Promise<boolean> {

        if (busy || activeRequest.current) {
            return false;
        }

        const text = (revisedText ?? question).trim();
        const length = Array.from(text).length;

        if (length < 2 || length > 1000) {

            setChatRequestError(
                'Question must contain 2-1000 characters.'
            );

            return false;
        }

        if (chatFiles.length > 0) {

            setChatRequestError(
                'Langflow supports indexed Knowledge Base documents only.'
            );

            return false;
        }

        const controller = new AbortController();
        activeRequest.current = controller;
        stoppable.current = true;
        setCanStopChat(true);
        setBusy(true);
        setError('');
        setNotice('');
        setMemoryFeedback('');

        if (revisedText === undefined) setLangflowResult(null);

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

        if (revisedText === undefined) setQuestion('');

        try {

            const result = await askLangflowRag(
                api,
                text,
                controller.signal
            );

            controller.signal.throwIfAborted();
            if (activeRequest.current !== controller) return false;
            stoppable.current = false;
            setCanStopChat(false);
            setLangflowResult({
                question: text,
                response: result,
            });
            return true;

        } catch (e) {
            if (activeRequest.current !== controller) return false;
            if (revisedText === undefined) setQuestion(text);
            if (controller.signal.aborted) {
                setNotice('Langflow response stopped in browser. Server may still be running; avoid immediately retrying.');
            } else {
                setChatRequestError(e instanceof Error ? e.message : String(e));
            }
            return false;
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
                setPendingQuestion('');
                setStreamText('');
                setStreamSources([]);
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
    async function memoryRequest(path: string, method: string, body: object | undefined, done: string) {
        try {
            await api('/api/chat/memories/' + path, { method, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
            setMemoryFeedback(done);
            await refresh();
            return true;
        }
        catch (e) {
            setError(e instanceof Error ? e.message : String(e));
            return false;
        }
    }
    async function saveMemory(options: { expires_in_days?: number; conversation_id?: number } = {}) {
        if (memoryDraft.trim() && await memoryRequest('', 'POST', { content: memoryDraft, ...options }, 'Memory saved manually.'))
            setMemoryDraft('');
    }
    async function updateMemory(memory: Memory, content: string) {
        return memoryRequest(`${memory.id}/`, 'PATCH', { version: memory.version, content }, 'Memory updated.');
    }
    async function deleteMemory(id: number) {
        if (window.confirm(ragText('Delete this saved memory?'))) await memoryRequest(`${id}/`, 'DELETE', undefined, 'Memory deleted.');
    }
    async function forgetMemories() {
        if (window.confirm(ragText('Delete every saved memory? This cannot be undone.'))) await memoryRequest('', 'DELETE', undefined, 'All memories deleted.');
    }
    async function fetchGraphCheckpoints(id: number) {
        return api(`/api/chat/conversations/${id}/checkpoints/`);
    }
    async function resetGraphCheckpoints(id: number) {
        await api(`/api/chat/conversations/${id}/checkpoints/`, { method: 'DELETE' });
    }
    return { canStopChat, stopChat, selectConversation, send, editChatMessage, chatRequestError, removeChat, changeMemoryMode, saveMemory, updateMemory, deleteMemory, forgetMemories, fetchGraphCheckpoints, resetGraphCheckpoints };
}

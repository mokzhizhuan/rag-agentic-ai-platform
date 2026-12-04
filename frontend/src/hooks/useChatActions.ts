import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import { API, askLangflowRag } from '../services/api';
import type Keycloak from 'keycloak-js';
import type { useWorkspaceRefresh } from './useWorkspaceRefresh';
import type { Memory } from '../types';
export function useChatActions(state: WorkspaceState, api: Api, keycloak: Keycloak, refresh: ReturnType<typeof useWorkspaceRefresh>['refresh']) {
    const { 
        activeId, 
        busy, 
        chatFiles, 
        engine, 
        memoryDraft, 
        mode, 
        provider, 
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

        if (engine === 'langflow') {

            await sendLangflow();

            return;
        }
        if (busy || (question.trim().length < 2 && !chatFiles.length))
            return;
        const text = question.trim() || 'Please analyze the selected file(s).';
        const requestFiles = [...chatFiles];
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
            await keycloak.updateToken(30);
            const form = new FormData();
            const effectiveProvider =
                engine === 'llamaindex'
                    ? 'ollama'
                    : provider;

            form.append('question', text);
            form.append('provider', effectiveProvider);
            form.append('mode', mode);
            form.append('engine', engine);
            if (activeId !== null)
                form.append('conversation_id', String(activeId));
            requestFiles.forEach(f => form.append('files', f));
            const response = await fetch(API + '/api/chat/ask-stream/', {
                method: 'POST', headers: { 'Accept': 'text/event-stream', 'Authorization': `Bearer ${keycloak.token}` },
                body: form
            });
            if (!response.ok) {
                const body = await response.json().catch(() => ({}));
                throw new Error(`${response.status}: ${typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body)}`);
            }
            if (!response.body)
                throw new Error('Browser did not provide a streaming response');
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';
            const handleEvent = (frame: string) => {
                let event = 'message';
                const dataLines: string[] = [];
                for (const line of frame.split('\n')) {
                    if (line.startsWith('event:'))
                        event = line.slice(6).trim();
                    if (line.startsWith('data:'))
                        dataLines.push(line.slice(5).trimStart());
                }
                if (!dataLines.length)
                    return;
                const payload = JSON.parse(dataLines.join('\n'));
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
                    completed = true;
                    setActiveId(payload.conversation.id);
                    setMessages(v => [...v, payload.user_message, payload.assistant_message]);
                    setStreamText('');
                    setStreamSources([]);
                    setPendingQuestion('');
                    setStreamStatus('');
                    setChatFiles([]);
                }
            };
            try {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done)
                        break;
                    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
                    let index;
                    while ((index = buffer.indexOf('\n\n')) !== -1) {
                        const frame = buffer.slice(0, index);
                        buffer = buffer.slice(index + 2);
                        if (frame.trim())
                            handleEvent(frame);
                    }
                }
                buffer += decoder.decode();
                if (buffer.trim())
                    handleEvent(buffer);
            }
            finally {
                reader.releaseLock();
            }
            if (!completed)
                throw new Error('Connection closed before the answer was saved');
            await refresh();
        }
        catch (e) {
            setError(String(e));
            setQuestion(text);
            if (engine === 'langgraph') setGraphExecution(v => ({ ...v, error: String(e) }));
        }
        finally {
            setBusy(false);
            setStreamStatus('');
            if (!completed) {
                setStreamText('');
                setStreamSources([]);
                setPendingQuestion('');
            }
        }
    }

    async function sendLangflow() {

        if (busy) {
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
                text
            );

            setLangflowResult({
                question: text,
                response: result,
            });

        } catch (e) {

            setError(
                e instanceof Error
                    ? e.message
                    : String(e)
            );

            setQuestion(text);

        } finally {

            setBusy(false);
            setPendingQuestion('');
            setStreamStatus('');
            setStreamText('');
            setStreamSources([]);
            setToolStatus('');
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
    return { selectConversation, send, removeChat, changeMemoryMode, saveMemory, deleteMemory, fetchGraphCheckpoints, resetGraphCheckpoints };
}

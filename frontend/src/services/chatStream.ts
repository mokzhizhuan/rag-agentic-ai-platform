/** Incremental SSE parser for the authenticated chat endpoint. */
export type ChatStreamEvent = { event: string; payload: Record<string, unknown> };
const object = (value: unknown): value is Record<string, unknown> =>
    typeof value === 'object' && value !== null && !Array.isArray(value);
const id = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value > 0;

export function validateChatEvent(event: string, payload: unknown): ChatStreamEvent {
    if (!object(payload)) throw new Error(`Invalid ${event} event payload`);
    const str = (key: string) => typeof payload[key] === 'string';
    let valid = true;
    switch (event) {
        case 'token': valid = str('text'); break;
        case 'status': valid = str('message'); break;
        case 'tool': valid = str('name') && str('status'); break;
        case 'sources': case 'web_sources': valid = Array.isArray(payload.sources) && payload.sources.every(object); break;
        case 'graph_route': valid = str('route'); break;
        case 'graph_node': {
            valid = str('node');
            if (valid && (payload.node as string).startsWith('advanced_')) {
                const count = (key: string, maximum: number) => typeof payload[key] === 'number' && Number.isInteger(payload[key]) && (payload[key] as number) >= 0 && (payload[key] as number) <= maximum;
                valid = ['advanced_initialize','advanced_plan','advanced_tool','advanced_observe','advanced_finalize'].includes(payload.node as string) && payload.status === 'completed' && count('iteration_count',5) && count('tool_call_count',5) && count('model_call_count',6);
                if ('tool' in payload || 'tool_status' in payload) valid = valid && payload.node === 'advanced_tool' && ['calculator','knowledge_search'].includes(payload.tool as string) && ['success','error'].includes(payload.tool_status as string);
                if ('tool_transport' in payload || 'tool_error_code' in payload) valid = valid && payload.node === 'advanced_tool' && ['calculator','knowledge_search'].includes(payload.tool as string) && ['success','error'].includes(payload.tool_status as string) && payload.tool_transport === 'mcp';
                if ('tool_error_code' in payload) valid = valid && payload.tool_status === 'error' && ['mcp_timeout','mcp_cancelled','mcp_protocol_error','mcp_tool_error','mcp_unavailable','mcp_discovery_error','mcp_invalid_output','mcp_config_error','mcp_scope_error'].includes(payload.tool_error_code as string);
            }
            break;
        }
        case 'graph_tool_error': valid = str('message'); break;
        case 'memory_saved': case 'memory_used': valid = Array.isArray(payload.memories) && payload.memories.every(m => object(m) && id(m.id) && typeof m.content === 'string'); break;
        case 'error': valid = str('detail'); break;
        case 'done': {
            const message = (m: unknown, role: string) => object(m) && id(m.id) && m.role === role && typeof m.content === 'string' && Array.isArray(m.sources);
            valid = object(payload.conversation) && id(payload.conversation.id) && message(payload.user_message, 'user') && message(payload.assistant_message, 'assistant');
            break;
        }
    }
    if (!valid) throw new Error(`Invalid ${event} event payload`);
    return { event, payload };
}

export class ChatSseParser {
    private decoder = new TextDecoder('utf-8', { fatal: true });
    private line = '';
    private skipLF = false;
    private event = 'message';
    private data: string[] = [];
    private size = 0;
    private ended = false;
    constructor(private emit: (event: ChatStreamEvent) => void, private maxFrame = 2 * 1024 * 1024) {}
    push(bytes: Uint8Array) {
        if (this.ended) throw new Error('Stream already ended');
        this.consume(this.decoder.decode(bytes, { stream: true }));
    }
    finish() {
        if (this.ended) return;
        this.ended = true;
        this.consume(this.decoder.decode());
        // An unterminated SSE event is not a committed message.
        if (this.line || this.data.length) throw new Error('Incomplete chat stream event');
    }
    private consume(text: string) {
        for (const char of text) {
            if (this.skipLF) {
                this.skipLF = false;
                if (char === '\n') continue;
            }
            if (char === '\r' || char === '\n') {
                this.processLine(this.line);
                this.line = '';
                this.skipLF = char === '\r';
            } else {
                this.line += char;
                this.size += char.length;
                if (this.size > this.maxFrame) throw new Error('Chat stream event exceeds size limit');
            }
        }
    }
    private processLine(line: string) {
        if (!line) {
            const event = this.event;
            const data = this.data;
            this.event = 'message'; this.data = []; this.size = 0;
            if (!data.length) return;
            let payload: unknown;
            try { payload = JSON.parse(data.join('\n')); }
            catch { throw new Error(`Invalid JSON in ${event} event`); }
            this.emit(validateChatEvent(event, payload));
            return;
        }
        if (line.startsWith(':')) return;
        const colon = line.indexOf(':');
        const field = colon < 0 ? line : line.slice(0, colon);
        let value = colon < 0 ? '' : line.slice(colon + 1);
        if (value.startsWith(' ')) value = value.slice(1);
        if (field === 'event') this.event = value || 'message';
        if (field === 'data') {
            if (++this.size > this.maxFrame) throw new Error('Chat stream event exceeds size limit');
            this.data.push(value);
        }
    }
}

/** Completion is authoritative only after a validated done event. */
/** The provider stopped after text was shown. The text is kept on screen but was not saved. */
export class PartialAnswerError extends Error {
    constructor() { super('The provider stopped partway. This part was not saved. Send the question again to get a full answer.'); }
}

export async function readChatStream(body: ReadableStream<Uint8Array>, onEvent: (event: ChatStreamEvent) => void, signal?: AbortSignal): Promise<void> {
    const reader = body.getReader();
    const abort = () => { void reader.cancel().catch(() => {}); };
    signal?.addEventListener('abort', abort, { once: true });
    let completed = false;
    let eof = false;
    let totalBytes = 0;
    const parser = new ChatSseParser(event => {
        if (completed) return;
        signal?.throwIfAborted();
        if (event.event === 'error') {
            if (event.payload.code === 'provider_unavailable')
                throw new Error('The selected AI provider could not respond. Try again or choose another provider.');
            if (event.payload.code === 'partial_answer') throw new PartialAnswerError();
            if (event.payload.code === 'invalid_calculation')
                throw new Error('Unable to calculate this expression. Check the numbers and operators.');
            if (event.payload.code === 'conversation_busy')
                throw new Error('This conversation is still generating. Try again after it finishes.');
            if (event.payload.code === 'edit_unavailable')
                throw new Error('This message no longer has a reply to replace.');
            throw new Error('Chat streaming failed. Check service availability.');
        }
        onEvent(event);
        if (event.event === 'done') completed = true;
    });
    try {
        signal?.throwIfAborted();
        while (!completed) {
            const { done, value } = await reader.read();
            signal?.throwIfAborted();
            if (done) { eof = true; parser.finish(); break; }
            totalBytes += value.byteLength;
            if (totalBytes > 32 * 1024 * 1024) throw new Error('Chat stream exceeds size limit');
            parser.push(value);
        }
        if (!completed) throw new Error('Connection closed before the answer was saved');
    } catch (error) {
        if (!completed) throw error;
    } finally {
        signal?.removeEventListener('abort', abort);
        if (!eof) { try { await reader.cancel(); } catch { /* original outcome retained */ } }
        reader.releaseLock();
    }
}

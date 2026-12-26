import type Keycloak from 'keycloak-js';
import { apiOrigin } from '../workspace';
import { agentHttpError, quotaHttpError, toolHttpError } from './integration';
import { safeApiError, retryDelay } from './requestPolling';
import { freshToken, sendRequest } from './connection';

import type {
    LangflowRagRequest,
    LangflowRagResponse,
} from '../types';

export const API = apiOrigin;

export function createApi(keycloak: Keycloak) {

    async function api(
        path: string,
        options: RequestInit = {},
        responseKind: 'json' | 'blob' = 'json',
        blobLimit = 1048576
    ) {

        if (!Number.isSafeInteger(blobLimit) || blobLimit < 1 || blobLimit > 128 * 1024 * 1024) throw new Error('Invalid download limit.');
        const url = new URL(API + path);
        if (!path.startsWith('/api/') || path.includes('\\') || url.origin !== API || !url.pathname.startsWith('/api/')) throw new Error('Invalid API path.');
        options.signal?.throwIfAborted();
        const token = await freshToken(keycloak);
        options.signal?.throwIfAborted();

        const headers = new Headers(options.headers);

        headers.set(
            'Authorization',
            `Bearer ${token}`
        );

        const response = await sendRequest(
            API + path,
            {
                ...options,
                redirect: 'error',
                cache: 'no-store',
                headers,
            }
        );

        if (!response.ok) {
            if (response.status === 429) {
                const retry = response.headers.get('Retry-After');
                throw Object.assign(new Error(quotaHttpError(retry)), {retryAfterMs: retryDelay(retry)});
            }
            if (response.status >= 500) throw new Error(safeApiError(response.status));

            if (path.startsWith('/api/chat/agent-runs/')) {
                const body = await response.json().catch(() => ({}));
                throw new Error(agentHttpError(response.status, body));
            }
            if (path.startsWith('/api/workflows/tools/')) throw new Error(toolHttpError(response.status, await response.json().catch(() => ({}))));
            throw new Error(safeApiError(response.status));
        }

        if (responseKind === 'blob') {
            if (response.status !== 200) throw new Error('Invalid artifact response.');
            const reader = response.body?.getReader();
            if (!reader) throw new Error('Invalid artifact response.');
            const chunks: Uint8Array<ArrayBuffer>[] = [];
            let total = 0;
            try {
                while (true) {
                    const {done,value} = await reader.read();
                    if (done) break;
                    total += value.byteLength;
                    if (total > blobLimit) { await reader.cancel(); throw new Error('Artifact exceeds the allowed size.'); }
                    chunks.push(new Uint8Array(value));
                }
            } finally { reader.releaseLock(); }
            return new Blob(chunks, {type: response.headers.get('Content-Type') ?? 'application/octet-stream'});
        }
        return response.status === 204
            ? null
            : response.json().catch(() => { throw new Error('Invalid API response.'); });
    }

    return api;
}

export type Api = ReturnType<typeof createApi>;

// ==================================================
// Phase 10.9.6 - Protected Langflow RAG API
// ==================================================

export async function askLangflowRag(
    api: Api,
    question: string,
    signal?: AbortSignal
): Promise<LangflowRagResponse> {

    const text = question.trim();

    const length = Array.from(text).length;

    if (length < 2 || length > 1000) {

        throw new Error(
            'Question must contain 2-1000 characters.'
        );
    }

    const request: LangflowRagRequest = {
        question: text,
    };

    const result = await api(
        '/api/langflow/rag/',
        {
            method: 'POST',

            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },

            body: JSON.stringify(request),

            signal,
        }
    );

    if (
        !result ||
        result.engine !== 'langflow' ||
        result.provider !== 'ollama' ||
        result.mode !== 'rag' ||
        typeof result.answer !== 'string' ||
        !Array.isArray(result.sources) ||
        typeof result.generation_performed !== 'boolean' ||
        !result.citations ||
        !result.metrics
    ) {

        throw new Error(
            'Invalid Langflow RAG response.'
        );
    }

    return result as LangflowRagResponse;
}

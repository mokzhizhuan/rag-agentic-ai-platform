
import type Keycloak from 'keycloak-js';
import { agentHttpError, quotaHttpError } from './integration';

import type {
    LangflowRagRequest,
    LangflowRagResponse,
} from '../types';

export const API = 'http://localhost:8200';

export function createApi(keycloak: Keycloak) {

    async function api(
        path: string,
        options: RequestInit = {}
    ) {

        await keycloak.updateToken(30);

        const headers = new Headers(options.headers);

        headers.set(
            'Authorization',
            `Bearer ${keycloak.token}`
        );

        const response = await fetch(
            API + path,
            {
                ...options,
                headers,
            }
        );

        if (!response.ok) {
            if (response.status === 429) throw new Error(quotaHttpError(response.headers.get('Retry-After')));

            const body = await response.json()
                .catch(() => ({}));

            if (path.startsWith('/api/chat/agent-runs/')) {
                throw new Error(agentHttpError(response.status, body));
            }
            throw new Error(
                `${response.status}: ${
                    typeof body.detail === 'string'
                        ? body.detail
                        : JSON.stringify(body.detail ?? body)
                }`
            );
        }

        return response.status === 204
            ? null
            : response.json();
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

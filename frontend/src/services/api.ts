import type Keycloak from 'keycloak-js';
export const API = 'http://localhost:8200';
export function createApi(keycloak: Keycloak) {
    async function api(path: string, options: RequestInit = {}) {
        await keycloak.updateToken(30);
        const headers = new Headers(options.headers);
        headers.set('Authorization', `Bearer ${keycloak.token}`);
        const response = await fetch(API + path, { ...options, headers });
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(`${response.status}: ${typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body)}`);
        }
        return response.status === 204 ? null : response.json();
    }
    return api;
}
export type Api = ReturnType<typeof createApi>;

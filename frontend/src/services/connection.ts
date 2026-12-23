import { safeApiError } from './requestPolling';

/** Keeps the browser and the Django REST API in step through short outages.
 * Reads are repeated a few times; changes are sent exactly once, because a lost
 * reply does not mean the server did not act on it. */
const READ_ATTEMPTS = 3;
const READ_LIMIT = 60_000;
// Local models can take minutes on a CPU, so changes get a generous ceiling.
const CHANGE_LIMIT = 15 * 60_000;
const RETRYABLE = [502, 503, 504];

type Reply = Pick<Response, 'status' | 'headers' | 'body'>;
type Environment<R extends Reply> = {
    fetch: (url: string, init: RequestInit) => Promise<R>;
    wait: (ms: number) => Promise<void>;
    random: () => number;
    monitor: ConnectionMonitor;
    timeout?: number;
};
type Timers = {
    schedule: (run: () => void | Promise<void>, ms: number) => number;
    cancel: (timer: number) => void;
    hidden: () => boolean;
};

export class ConnectionMonitor {
    online = true;
    /** Increases each time the server becomes reachable again. */
    recoveries = 0;
    private listeners = new Set<() => void>();
    subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
    report(online: boolean): void {
        if (online === this.online) return;
        this.online = online;
        if (online) this.recoveries++;
        this.listeners.forEach(listener => listener());
    }
    /** Checks a lightweight address while offline, more slowly each time. */
    watch(probe: () => Promise<boolean>, timers: Timers = browserTimers): () => void {
        let stopped = false, attempt = 0;
        let timer: number | undefined;
        const next = () => { if (!stopped) timer = timers.schedule(check, Math.min(30_000, 2000 * 2 ** attempt)); };
        const check = async () => {
            timer = undefined;
            if (stopped || this.online) return;
            if (!timers.hidden()) { attempt++; if (await probe().catch(() => false)) this.report(true); }
            if (!this.online && timer === undefined) next();
        };
        const changed = () => {
            if (timer !== undefined) { timers.cancel(timer); timer = undefined; }
            if (!this.online) { attempt = 0; next(); }
        };
        const unsubscribe = this.subscribe(changed);
        if (!this.online) changed();
        return () => { stopped = true; unsubscribe(); if (timer !== undefined) timers.cancel(timer); };
    }
}
const browserTimers: Timers = {
    schedule: (run, ms) => window.setTimeout(() => void run(), ms),
    cancel: timer => window.clearTimeout(timer),
    hidden: () => document.hidden,
};
export const connection = new ConnectionMonitor();

const browser: Environment<Response> = {
    fetch: (url, init) => fetch(url, init),
    wait: ms => new Promise(resolve => setTimeout(resolve, ms)),
    random: Math.random,
    monitor: connection,
};

export function sendRequest(url: string, init: RequestInit): Promise<Response>;
export function sendRequest<R extends Reply>(url: string, init: RequestInit, env: Environment<R>): Promise<R>;
export async function sendRequest(url: string, init: RequestInit, env: Environment<any> = browser): Promise<any> {
    const read = (init.method ?? 'GET').toUpperCase() === 'GET';
    const attempts = read ? READ_ATTEMPTS : 1;
    const limit = env.timeout ?? (read ? READ_LIMIT : CHANGE_LIMIT);
    for (let attempt = 1; ; attempt++) {
        init.signal?.throwIfAborted();
        const timer = new AbortController();
        const timeout = setTimeout(() => timer.abort(), limit);
        const signal = init.signal ? AbortSignal.any([init.signal, timer.signal]) : timer.signal;
        let lost = false;
        try {
            const response = await env.fetch(url, { ...init, signal });
            const last = attempt === attempts || !RETRYABLE.includes(response.status) || Number(response.headers.get('Retry-After')) > 5;
            if (last) { env.monitor.report(![502, 504].includes(response.status)); return response; }
            await response.body?.cancel().catch(() => undefined);
        } catch (error) {
            init.signal?.throwIfAborted();
            if (timer.signal.aborted) throw new Error('The server took too long to answer. Try again.');
            lost = true;
        } finally { clearTimeout(timeout); }
        if (lost && attempt === attempts) {
            env.monitor.report(false);
            throw new Error(read ? 'Cannot reach the server. Check your connection and that the backend is running.'
                : 'Cannot reach the server. Check whether your change was saved before trying again.');
        }
        // Spread retries out so that several open panels do not return together.
        await env.wait(400 * 3 ** (attempt - 1) * (0.75 + env.random() / 2));
    }
}

type Session = { token?: string; updateToken: (seconds: number) => Promise<boolean>; isTokenExpired: () => boolean };
/** Renews the session, but keeps a still-valid one when the identity server is briefly away. */
export async function freshToken(session: Session): Promise<string> {
    try { await session.updateToken(30); }
    catch { if (!session.token || session.isTokenExpired()) throw new Error(safeApiError(401)); }
    if (!session.token) throw new Error(safeApiError(401));
    return session.token;
}

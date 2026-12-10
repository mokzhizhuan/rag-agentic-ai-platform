// Bounded, single-flight reads. Invalidated results cannot publish stale state.
export class ReadGate {
    private revision = 0;
    private pending: {revision: number; controller: AbortController; promise: Promise<void>} | null = null;
    invalidate() { this.revision++; this.pending?.controller.abort(); }
    async run(read: (signal: AbortSignal, current: () => boolean) => Promise<void>): Promise<void> {
        const revision = this.revision;
        if (this.pending) {
            if (this.pending.revision === revision) return this.pending.promise;
            await this.pending.promise.catch(() => {});
            if (revision !== this.revision) return;
            return this.run(read);
        }
        const controller = new AbortController();
        const current = () => revision === this.revision && !controller.signal.aborted;
        let timedOut = false;
        const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 20000);
        const promise = Promise.resolve().then(() => current() ? read(controller.signal, current) : undefined)
            .then(() => { if (timedOut && revision === this.revision) throw new Error('Request timed out.'); })
            .catch(error => { if (revision === this.revision) throw timedOut ? new Error('Request timed out.') : error; })
            .finally(() => clearTimeout(timeout));
        this.pending = {revision, controller, promise};
        try { await promise; } finally { if (this.pending?.promise === promise) this.pending = null; }
    }
}
export function pollDelay(visible: boolean, relevant: boolean, active: boolean, failures = 0, retryAfterMs = 0): number | null {
    if (!visible) return null;
    const base = active ? 3000 : relevant ? 30000 : 60000;
    return Math.max(base, Math.min(60000, 3000 * 2 ** Math.min(5, Math.max(0, failures))), retryAfterMs);
}
export function completionChanged(previous: ReadonlySet<number>, next: ReadonlySet<number>): boolean {
    return [...next].some(id => !previous.has(id));
}
export function safeApiError(status: number): string {
    const messages: Record<number,string> = {400:'Invalid request. Check the submitted values.',401:'Authentication required. Sign in again.',403:'Access denied.',404:'Resource not found.',409:'Resource state changed or conflicts with the request. Refresh and retry.',413:'Request exceeds the allowed size.',415:'Unsupported content type.',422:'Invalid request content.',503:'Service temporarily unavailable.'};
    return `${status}: ${messages[status] ?? 'Request failed. Check service availability.'}`;
}
export function retryDelay(value: string | null): number {
    return value !== null && /^[0-9]{1,5}$/.test(value) && Number(value) >= 1 && Number(value) <= 86400 ? Number(value) * 1000 : 60000;
}

export type VisiblePollEnvironment = {
    hidden: () => boolean;
    now: () => number;
    schedule: (callback: () => void, delay: number) => unknown;
    cancel: (handle: unknown) => void;
    subscribe: (wake: () => void) => () => void;
};
function browserEnvironment(): VisiblePollEnvironment {
    return {
        hidden: () => document.hidden,
        now: () => Date.now(),
        schedule: (callback, delay) => window.setTimeout(callback, delay),
        cancel: handle => window.clearTimeout(handle as number),
        subscribe: wake => {
            document.addEventListener('visibilitychange', wake); window.addEventListener('focus', wake);
            return () => { document.removeEventListener('visibilitychange', wake); window.removeEventListener('focus', wake); };
        },
    };
}
export function startVisiblePoll(options: {read: () => Promise<void>; active: () => boolean; busy: () => boolean; activeMs: number; onError: (error: unknown) => void}, env = browserEnvironment()) {
    let stopped = false, pending = false, failures = 0, retryUntil = 0;
    let timer: unknown;
    const clear = () => { if (timer !== undefined) env.cancel(timer); timer = undefined; };
    const schedule = () => {
        clear();
        if (stopped || pending || env.hidden()) return;
        const base = options.active() ? options.activeMs : 30000;
        const delay = Math.max(base, Math.min(60000, 3000 * 2 ** Math.min(failures, 5)), retryUntil - env.now());
        timer = env.schedule(() => { timer = undefined; void poll(); }, delay);
    };
    const poll = async () => {
        if (stopped || pending || env.hidden()) return;
        if (options.busy() || env.now() < retryUntil) { schedule(); return; }
        pending = true;
        try { await options.read(); failures = 0; }
        catch (error) {
            failures++;
            const retry = (error as {retryAfterMs?: number})?.retryAfterMs;
            if (typeof retry === 'number' && Number.isFinite(retry) && retry >= 0 && retry <= 86400000) retryUntil = env.now() + retry;
            if (!stopped) options.onError(error);
        } finally { pending = false; schedule(); }
    };
    const wake = () => { clear(); if (!env.hidden()) void poll(); };
    const unsubscribe = env.subscribe(wake);
    void poll();
    return () => { stopped = true; clear(); unsubscribe(); };
}

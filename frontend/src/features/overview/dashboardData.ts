import { permits, type RbacProfile } from '../../services/rbacCandidate';
/** Read-only overview snapshot. Existing authenticated API transport remains authoritative. */
export type Metric = { count: number; matched: number | null };
export type Provider = { provider: string; model: string; status: string };
export type OverviewSnapshot = {
  documents: Metric | null; conversations: Metric | null; artifacts: Metric | null;
  workflows: Metric | null; jobs: Metric | null; provider: Provider | null; refreshedAt: string;
};
type ReadApi = (path: string, options: RequestInit) => Promise<unknown>;
const record = (value: unknown): Record<string, unknown> => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid overview response.');
  return value as Record<string, unknown>;
};
export function metric(value: unknown, key: string, matching?: readonly string[]): Metric {
  const raw = record(value)[key];
  if (!Array.isArray(raw)) throw new Error('Invalid overview collection.');
  const rows = raw.map(record);
  return { count: rows.length, matched: matching && rows.every(row => typeof row.status === 'string')
    ? rows.filter(row => matching.includes(row.status as string)).length : null };
}
export function providerInfo(value: unknown): Provider {
  const row = record(value);
  if ((row.provider !== 'ollama' && row.provider !== 'openai') || typeof row.model !== 'string' || row.model.length > 200 || row.status !== 'configured_not_connected') throw new Error('Invalid provider response.');
  return { provider: row.provider, model: row.model, status: row.status };
}
async function read<T>(api: ReadApi, path: string, signal: AbortSignal, parse: (value: unknown) => T): Promise<T | null> {
  signal.throwIfAborted();
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, 15000);
  try {
    const cancelled = new Promise<never>((_, reject) => controller.signal.addEventListener('abort', () => reject(new Error('Overview request stopped.')), { once: true }));
    const result = await Promise.race([cancelled, api(path, {method:'GET', signal:controller.signal})]);
    signal.throwIfAborted();
    return parse(result);
  } catch {
    signal.throwIfAborted();
    return null;
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', abort);
  }
}
export async function readOverview(api: ReadApi, signal: AbortSignal, profile?: RbacProfile): Promise<OverviewSnapshot> {
  // Sequential reads avoid a burst of concurrent requests on the local installation.
  const documents = permits(profile,'knowledge.read') ? await read(api, '/api/knowledge/documents/', signal, value => metric(value, 'documents', ['ready'])) : null;
  const conversations = permits(profile,'chat') ? await read(api, '/api/chat/conversations/', signal, value => metric(value, 'conversations')) : null;
  const artifacts = permits(profile,'artifact.read') ? await read(api, '/api/artifacts/', signal, value => metric(value, 'artifacts')) : null;
  const workflows = permits(profile,'workflow') ? await read(api, '/api/workflows/runs/', signal, value => metric(value, 'runs', ['queued','running','awaiting_approval'])) : null;
  const jobs = permits(profile,'artifact.read') ? await read(api, '/api/artifacts/jobs/', signal, value => metric(value, 'jobs', ['queued','running'])) : null;
  const provider = await read(api, '/api/ai/provider/', signal, providerInfo);
  signal.throwIfAborted();
  return {documents, conversations, artifacts, workflows, jobs, provider, refreshedAt: new Date().toISOString()};
}

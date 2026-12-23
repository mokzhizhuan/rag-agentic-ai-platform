import { permits, type RbacProfile } from '../../services/rbacCandidate';
import { parseRuns, type Run } from './activity';
/** Read-only dashboard snapshot. A value is null when its request failed or is not permitted. */
export type Tally = { count: number; statuses: Record<string, number> };
export type DashboardSnapshot = {
  runs: Run[] | null; artifacts: Tally | null; jobs: Tally | null; workflows: Tally | null;
  outdated: number | null; model: string | null; refreshedAt: string;
};
type ReadApi = (path: string, options: RequestInit) => Promise<unknown>;
const record = (value: unknown): Record<string, unknown> => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid dashboard response.');
  return value as Record<string, unknown>;
};
export function tally(value: unknown, key: string): Tally {
  const rows = record(value)[key];
  if (!Array.isArray(rows)) throw new Error('Invalid dashboard collection.');
  const statuses: Record<string, number> = {};
  for (const row of rows.map(record)) if (typeof row.status === 'string') statuses[row.status] = (statuses[row.status] ?? 0) + 1;
  return { count: rows.length, statuses };
}
export const countOf = (value: Tally | null | undefined, ...statuses: string[]) => statuses.reduce((sum, status) => sum + (value?.statuses[status] ?? 0), 0);
async function read<T>(api: ReadApi, path: string, signal: AbortSignal, parse: (value: unknown) => T): Promise<T | null> {
  signal.throwIfAborted();
  try {
    const value = await api(path, { method: 'GET', signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) });
    signal.throwIfAborted();
    return parse(value);
  } catch {
    signal.throwIfAborted();
    return null;
  }
}
export async function readDashboard(api: ReadApi, signal: AbortSignal, profile?: RbacProfile): Promise<DashboardSnapshot> {
  // Sequential reads avoid a burst of concurrent requests on the local installation.
  const runs = permits(profile, 'observability.read') ? await read(api, '/api/observability/', signal, parseRuns) : null;
  const outdated = permits(profile, 'knowledge.write') ? await read(api, '/api/knowledge/reindex/', signal, value => { const n = record(value).outdated; if (!Number.isSafeInteger(n)) throw new Error('Invalid count.'); return n as number; }) : null;
  const workflows = permits(profile, 'workflow') ? await read(api, '/api/workflows/runs/', signal, value => tally(value, 'runs')) : null;
  const artifacts = permits(profile, 'artifact.read') ? await read(api, '/api/artifacts/', signal, value => tally(value, 'artifacts')) : null;
  const jobs = permits(profile, 'artifact.read') ? await read(api, '/api/artifacts/jobs/', signal, value => tally(value, 'jobs')) : null;
  const model = await read(api, '/api/ai/provider/', signal, value => { const name = record(value).model; if (typeof name !== 'string') throw new Error('Invalid model.'); return name.slice(0, 200); });
  return { runs, outdated, workflows, artifacts, jobs, model, refreshedAt: new Date().toISOString() };
}

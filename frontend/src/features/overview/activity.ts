/** Dashboard figures from recorded chat runs. The API returns at most the latest 100. */
export type Outcome = 'answered' | 'failed' | 'cancelled' | 'interrupted' | 'pending' | 'unknown';
export type Run = { id: number; source: string; startedAt: string; status: string; durationMs: number | null; engine: string; provider: string; reason: string };
export type Day = { date: Date } & Record<Outcome, number>;
export type Activity = { days: Day[]; medianMs: number | null; measured: number; truncated: boolean; errors: Run[] } & Record<Outcome, number>;
export const runLimit = 100;
export const outcomes: Outcome[] = ['answered', 'failed', 'cancelled', 'interrupted', 'pending', 'unknown'];
const statuses: Record<string, Outcome> = { success: 'answered', error: 'failed', cancelled: 'cancelled', interrupted: 'interrupted', queued: 'pending', running: 'pending' };
/** Only an explicit success counts as answered; anything unrecognised stays unknown. */
export const outcomeOf = (status: string): Outcome => Object.hasOwn(statuses, status) ? statuses[status] : 'unknown';

export function parseRuns(value: unknown): Run[] {
  const rows = (value as { runs?: unknown })?.runs;
  if (!Array.isArray(rows)) throw new Error('Invalid runs response.');
  return rows.map(row => {
    const metadata = row?.metadata ?? {};
    if (typeof row?.started_at !== 'string' || Number.isNaN(Date.parse(row.started_at))) throw new Error('Invalid run.');
    const text = (name: string) => typeof metadata[name] === 'string' ? metadata[name] : '';
    const duration = metadata.duration_ms;
    return { id: Number(row.id) || 0, source: typeof row.source === 'string' ? row.source : '', startedAt: row.started_at, status: text('status'),
      durationMs: typeof duration === 'number' && Number.isFinite(duration) && duration >= 0 ? duration : null,
      engine: text('engine'), provider: text('provider'), reason: text('reason') };
  });
}
const startOfDay = (date: Date, offset = 0) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + offset);
const none = (): Record<Outcome, number> => ({ answered: 0, failed: 0, cancelled: 0, interrupted: 0, pending: 0, unknown: 0 });
/** Groups questions into local calendar days, ending today. Benchmark runs are not questions. */
export function summarise(runs: Run[], now: Date, length: number): Activity {
  const days: Day[] = Array.from({ length }, (_, index) => ({ date: startOfDay(now, index - length + 1), ...none() }));
  const slots = new Map(days.map(day => [day.date.getTime(), day]));
  const total = none(), durations: number[] = [], errors: Run[] = [];
  for (const run of runs) {
    const day = slots.get(startOfDay(new Date(run.startedAt)).getTime());
    if (!day || run.source === 'benchmark') continue;
    const outcome = outcomeOf(run.status);
    day[outcome]++; total[outcome]++;
    if (outcome === 'answered' && run.durationMs !== null) durations.push(run.durationMs);
    if (outcome === 'failed') errors.push(run);
  }
  durations.sort((a, b) => a - b);
  const middle = durations.length >> 1;
  const oldest = Math.min(...runs.map(run => Date.parse(run.startedAt)));
  return {
    days, ...total, errors, measured: durations.length,
    medianMs: !durations.length ? null : durations.length % 2 ? durations[middle] : (durations[middle - 1] + durations[middle]) / 2,
    // With a full page of runs, earlier days in the range may be missing some.
    truncated: runs.length >= runLimit && oldest > days[0].date.getTime(),
  };
}
/** Stopped, unfinished or unrecognised: neither an answer nor a confirmed error. */
export const otherOf = (row: Record<Outcome, number>) => row.cancelled + row.interrupted + row.pending + row.unknown;
export const totalOf = (row: Record<Outcome, number>) => row.answered + row.failed + otherOf(row);
/** A whole-number axis top that splits evenly in two. */
export function axisTop(highest: number): number {
  for (let scale = 1; ; scale *= 10) for (const step of [2, 4, 6, 8, 10, 12, 16]) if (step * scale >= highest) return step * scale;
}

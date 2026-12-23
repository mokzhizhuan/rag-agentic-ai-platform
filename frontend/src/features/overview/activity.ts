/** Dashboard figures from recorded chat runs. The API returns at most the latest 100. */
export type Run = { startedAt: string; status: string; durationMs: number | null };
export type Day = { date: Date; answered: number; failed: number };
export type Activity = { days: Day[]; answered: number; failed: number; medianMs: number | null; truncated: boolean };
export const runLimit = 100;

export function parseRuns(value: unknown): Run[] {
  const rows = (value as { runs?: unknown })?.runs;
  if (!Array.isArray(rows)) throw new Error('Invalid runs response.');
  return rows.map(row => {
    const metadata = row?.metadata ?? {};
    if (typeof row?.started_at !== 'string' || Number.isNaN(Date.parse(row.started_at))) throw new Error('Invalid run.');
    return { startedAt: row.started_at, status: typeof metadata.status === 'string' ? metadata.status : '',
      durationMs: typeof metadata.duration_ms === 'number' ? metadata.duration_ms : null };
  });
}
const startOfDay = (date: Date, offset = 0) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + offset);
/** Groups runs into local calendar days, ending today. Interrupted and failed runs count as not completed. */
export function summarise(runs: Run[], now: Date, length: number): Activity {
  const days: Day[] = Array.from({ length }, (_, index) => ({ date: startOfDay(now, index - length + 1), answered: 0, failed: 0 }));
  const slots = new Map(days.map(day => [day.date.getTime(), day]));
  const durations: number[] = [];
  for (const run of runs) {
    const day = slots.get(startOfDay(new Date(run.startedAt)).getTime());
    if (!day) continue;
    if (run.status === 'error' || run.status === 'interrupted') day.failed++;
    else { day.answered++; if (run.durationMs !== null) durations.push(run.durationMs); }
  }
  durations.sort((a, b) => a - b);
  const middle = durations.length >> 1;
  const oldest = Math.min(...runs.map(run => Date.parse(run.startedAt)));
  return {
    days, answered: days.reduce((sum, day) => sum + day.answered, 0), failed: days.reduce((sum, day) => sum + day.failed, 0),
    medianMs: !durations.length ? null : durations.length % 2 ? durations[middle] : (durations[middle - 1] + durations[middle]) / 2,
    // With a full page of runs, earlier days in the range may be missing some.
    truncated: runs.length >= runLimit && oldest > days[0].date.getTime(),
  };
}
/** A whole-number axis top that splits evenly in two. */
export function axisTop(highest: number): number {
  for (let scale = 1; ; scale *= 10) for (const step of [2, 4, 6, 8, 10, 12, 16]) if (step * scale >= highest) return step * scale;
}

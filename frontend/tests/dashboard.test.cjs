const { test } = require('node:test');
const assert = require('node:assert/strict');
const { parseRuns, summarise, axisTop, totalOf } = require('/tmp/dashboard-contracts/features/overview/activity.js');
const { readDashboard, tally, countOf } = require('/tmp/dashboard-contracts/features/overview/dashboardData.js');

const now = new Date(2026, 11, 23, 9, 0);
const at = (daysAgo, hour = 8) => new Date(2026, 11, 23 - daysAgo, hour).toISOString();
const run = (daysAgo, status = 'success', durationMs = 1000) => ({ id: 1, source: 'chat', startedAt: at(daysAgo), status, durationMs, engine: '', provider: '', reason: '' });

test('groups runs into local days ending today', () => {
  const result = summarise([run(0), run(0, 'error'), run(6), run(7)], now, 7);
  assert.equal(result.days.length, 7);
  assert.deepEqual([result.days[6].answered, result.days[6].failed, result.days[0].answered], [1, 1, 1]);
  assert.deepEqual([result.answered, result.failed], [2, 1]);
});
test('only an explicit success is answered; stopped, pending and unknown runs are separate', () => {
  const rows = ['success', 'error', 'cancelled', 'interrupted', 'running', '', 'constructor', 'completed'].map(status => run(0, status));
  const result = summarise(rows, now, 7);
  assert.deepEqual(['answered', 'failed', 'cancelled', 'interrupted', 'pending', 'unknown'].map(name => result[name]), [1, 1, 1, 1, 1, 3]);
  assert.equal(totalOf(result), rows.length);
  assert.equal(result.errors.length, 1);
});
test('benchmark runs are not questions', () => {
  assert.equal(totalOf(summarise([{ ...run(0), source: 'benchmark' }], now, 7)), 0);
});
test('invalid durations are dropped', () => {
  const rows = [-5, Infinity, NaN, '3', 0, 40].map((duration_ms, id) => ({ id, source: 'chat', started_at: at(0), metadata: { status: 'success', duration_ms } }));
  const result = summarise(parseRuns({ runs: rows }), now, 7);
  assert.deepEqual([result.medianMs, result.measured, result.answered], [20, 2, 6]);
});
test('a run just before midnight stays on its own day', () => {
  const result = summarise([{ startedAt: new Date(2026, 11, 22, 23, 59, 59).toISOString(), status: 'success', durationMs: 1 }], now, 7);
  assert.deepEqual(result.days.slice(-2).map(day => day.answered), [1, 0]);
});
test('median covers answered runs only and is absent without data', () => {
  assert.equal(summarise([run(0, 'success', 1000), run(1, 'success', 3000), run(1, 'error', 99999)], now, 7).medianMs, 2000);
  assert.equal(summarise([run(0, 'success', null)], now, 7).medianMs, null);
  assert.equal(summarise([], now, 7).medianMs, null);
});
test('reports incomplete history only when the page is full and starts inside the range', () => {
  const full = Array.from({ length: 100 }, () => run(2));
  assert.equal(summarise(full, now, 7).truncated, true);
  assert.equal(summarise(full.slice(1), now, 7).truncated, false);
  assert.equal(summarise([...full.slice(1), run(20)], now, 7).truncated, false);
});
test('axis tops halve to whole numbers and cover the data', () => {
  for (const value of [0, 1, 2, 3, 5, 11, 41, 99, 100]) { const top = axisTop(value); assert.ok(top >= value && Number.isInteger(top / 2), `${value} -> ${top}`); }
});
test('rejects malformed runs', () => {
  assert.throws(() => parseRuns({}));
  assert.throws(() => parseRuns({ runs: [{ started_at: 'yesterday' }] }));
});
test('counts statuses', () => {
  const value = tally({ jobs: [{ status: 'failed' }, { status: 'queued' }, { status: 'failed' }] }, 'jobs');
  assert.deepEqual([value.count, countOf(value, 'failed'), countOf(value, 'running'), countOf(null, 'failed')], [3, 2, 0, 0]);
});
test('one failed source leaves the others, and only permitted sources are read', async () => {
  const paths = [];
  const api = async path => { paths.push(path); if (path === '/api/workflows/runs/') return { runs: [{ status: 'running' }] }; if (path === '/api/ai/provider/') return { model: 'llama3.2' }; throw new Error('down'); };
  const all = await readDashboard(api, new AbortController().signal);
  assert.deepEqual([all.runs, all.jobs, all.workflows.count, all.model], [null, null, 1, 'llama3.2']);
  paths.length = 0;
  await readDashboard(api, new AbortController().signal, { mode: 'isolated-test', live_enforcement: false, roles: [], permissions: ['workflow'] });
  assert.deepEqual(paths, ['/api/workflows/runs/', '/api/ai/provider/']);
});
test('leaving the page stops the remaining reads', async () => {
  const controller = new AbortController(); let calls = 0;
  await assert.rejects(readDashboard(async () => { calls++; controller.abort(); return { runs: [] }; }, controller.signal));
  assert.equal(calls, 1);
});

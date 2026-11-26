import type { Workspace } from '../../hooks/useWorkspace';
export function GenerationJobs({ workspace }: {
    workspace: Workspace;
}) {
    const { cancelGenerationJob, displayElapsed, generationJobs } = workspace;
    return (<div style={{ marginTop: 12 }} aria-live="polite">
            <strong>Generation progress &amp; recent jobs</strong>
            {generationJobs.length === 0 && <p className="muted">No generation jobs yet.</p>}
            {generationJobs.slice(0, 8).map(job => <div key={job.id} style={{ border: '1px solid #dbe5f2', borderRadius: 8, padding: 10, marginTop: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <strong>#{job.id} — {job.status}</strong>
            <span>Elapsed {displayElapsed(job.started_at || job.created_at, job.finished_at)}</span>
              </div>
              <div style={{ fontSize: 13, marginTop: 4 }}>{job.stage}</div>
              {job.status === 'running' && <progress style={{ width: '100%', marginTop: 6 }} value={job.percent ?? 0} max={100} aria-label="Completed workflow milestones"/>}
              {job.status !== 'running' && <progress style={{ width: '100%', marginTop: 6 }} value={job.percent ?? 0} max={100}/>}
              <div style={{ fontSize: 12 }}>{job.status === 'running' ? `${job.percent ?? 0}% — completed workflow milestones (not model thinking)` : `${job.percent ?? 0}%`}</div>
              {job.error && <div style={{ color: '#ba2525', overflowWrap: 'anywhere' }}>Error: {job.error}</div>}
              {['queued', 'running'].includes(job.status) && <button type="button" onClick={() => void cancelGenerationJob(job.id)}>Request cancel</button>}
              {job.status === 'completed' && <span> File ready in My generated files.</span>}
            </div>)}
          </div>);
}

import { useEffect, useState } from 'react';
import type { Workspace } from '../../hooks/useWorkspace';
export function GenerationJobs({ workspace }: {
    workspace: Workspace;
}) {
    const { cancelGenerationJob, generationJobs } = workspace;
    const active = generationJobs.some(j => j.status === 'queued' || j.status === 'running');
    const [clockNow,setClockNow] = useState(Date.now());
    useEffect(() => {
        let timer: ReturnType<typeof setInterval> | undefined;
        const sync = () => { clearInterval(timer); if (active && !document.hidden) { setClockNow(Date.now()); timer = setInterval(() => setClockNow(Date.now()),1000); } };
        sync(); document.addEventListener('visibilitychange',sync);
        return () => { clearInterval(timer); document.removeEventListener('visibilitychange',sync); };
    }, [active]);
    const displayElapsed = (start: string | null, end: string | null): string => {
        if (!start) return '00:00';
        const seconds = Math.max(0, Math.floor(((end ? Date.parse(end) : clockNow) - Date.parse(start))/1000));
        if (!Number.isFinite(seconds)) return '00:00';
        const parts = [Math.floor(seconds/3600),Math.floor(seconds%3600/60),seconds%60];
        return (parts[0] ? parts : parts.slice(1)).map(n=>String(n).padStart(2,'0')).join(':');
    };
    return (<div style={{ marginTop: 12 }} aria-live="polite">
            <strong>Generation progress &amp; recent jobs</strong>
            {generationJobs.length === 0 && <p className="muted">No generation jobs yet.</p>}
            {generationJobs.slice(0, 8).map(job => {
              const percent = typeof job.percent === "number" && Number.isFinite(job.percent) ? Math.max(0, Math.min(job.status === "completed" ? 100 : 99, job.percent)) : undefined;
              return <div className="generation-job-progress" key={job.id} style={{ border: '1px solid #dbe5f2', borderRadius: 8, padding: 10, marginTop: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <strong className="generation-job-title">#{job.id} — {job.title || 'Generated artifact'}</strong>
            <span>Elapsed {displayElapsed(job.started_at || job.created_at, job.finished_at)}</span>
              </div>
              <div className="generation-job-stage">{job.status} · {job.stage}</div>
              <progress className="generation-job-bar" value={percent} max={100} aria-label={`Generation job ${job.id} completed milestones`}/>
              <div className="generation-job-percent">{percent === undefined ? 'Progress unavailable' : `${percent}%`}{job.status === 'running' ? ' — completed generation milestones' : ''}</div>
              {job.error && <div style={{ color: '#fca5a5', overflowWrap: 'anywhere' }}>Error: {job.error}</div>}
              {['queued', 'running'].includes(job.status) && <button type="button" onClick={() => void cancelGenerationJob(job.id)}>Request cancel</button>}
              {job.status === 'completed' && <span> File ready in My generated files.</span>}
            </div>})}
          </div>);
}

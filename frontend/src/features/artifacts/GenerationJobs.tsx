import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import { useEffect, useState } from 'react';
import { Pagination, usePagination } from '../shared/Pagination';
import type { Workspace } from '../../hooks/useWorkspace';
export function GenerationJobs({ workspace }: {
    workspace: Workspace;
}) {
    const { cancelGenerationJob, generationJobs } = workspace;
    const activeJobs = generationJobs.filter(j => j.status === 'queued' || j.status === 'running');
    const history = generationJobs.filter(j => j.status !== 'queued' && j.status !== 'running');
    const [historyStatus, setHistoryStatus] = useState('all');
    const filtered = history.filter(j => historyStatus === 'all' || j.status === historyStatus);
    const pagination = usePagination(filtered);
    const active = activeJobs.length > 0;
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
    const renderJob = (job: typeof generationJobs[number]) => {
              const percent = typeof job.percent === "number" && Number.isFinite(job.percent) ? Math.max(0, Math.min(job.status === "completed" ? 100 : 99, job.percent)) : undefined;
              return <div className="generation-job-progress" key={job.id} style={{ border: '1px solid var(--line)', borderRadius: 8, padding: 10, marginTop: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <strong className="generation-job-title">#{job.id} — {job.title || 'Generated artifact'}</strong>
            <span>{ragText("Elapsed")} {displayElapsed(job.started_at || job.created_at, job.finished_at)}</span>
              </div>
              <div className="generation-job-stage">{ragText(String(job.status ?? ""))} · {ragText(String(job.stage ?? ""))}</div>
              <progress className="generation-job-bar" value={percent} max={100} aria-label={`Generation job ${job.id} completed milestones`}/>
              <div className="generation-job-percent">{percent === undefined ? ragText("Progress unavailable") : `${percent}%`}{job.status === 'running' ? ragText(" — completed generation milestones") : ''}</div>
              {job.error && <div style={{ color: 'var(--bad-ink)', overflowWrap: 'anywhere' }}>{ragText("Error:")} {ragDisplay(job.error)}</div>}
              {['queued', 'running'].includes(job.status) && <button type="button" onClick={() => void cancelGenerationJob(job.id)}>{ragText("Request cancel")}</button>}
              {job.status === 'completed' && <span> {ragText("File ready in My generated files.")}</span>}
            </div>;
    };
    return <div className="rag-generation-jobs" style={{ marginTop: 12 }}>
        {active && <section aria-label={ragText("Active generation jobs")} aria-live="polite"><strong>{ragText("Active generation (")}{activeJobs.length})</strong>{activeJobs.map(renderJob)}</section>}
        <details className="rag-technical-details rag-overview-toggle">
            <summary>{ragText("Generation history (")}{history.length}) · {activeJobs.length} {ragText("active ·")} {history.filter(j => j.status === 'failed').length} {ragText("failed")}</summary>
            <label>{ragText("Job status")} <select value={historyStatus} onChange={e => {setHistoryStatus(e.target.value); pagination.setPage(1);}}>
                <option value="all">{ragText("All history")}</option>
                {Array.from(new Set(history.map(j => j.status))).sort().map(status => <option key={status} value={status}>{status}</option>)}
            </select></label>
            <Pagination label="Generation history" pagination={pagination}/>
            {pagination.rows.length === 0 && <p className="muted">{ragText("No matching generation jobs.")}</p>}
            {pagination.rows.map(renderJob)}
        </details>
    </div>;
}

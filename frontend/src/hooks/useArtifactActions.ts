import type { WorkspaceState } from './useWorkspaceState';
import type { Api } from '../services/api';
import type Keycloak from 'keycloak-js';
import { useEffect, useRef, useState } from 'react';
import { ReadGate, pollDelay, completionChanged } from '../services/requestPolling';
import type { GenerationJob, ZipValidationReport, Artifact } from '../types';
export function useArtifactActions(state: WorkspaceState, api: Api, _keycloak: Keycloak, allowReads = true) {
    const { activeId, artifactBusy, artifactFiles, artifactFormat, artifactPrompt, artifactFilename, setArtifactFilename, characterLock, newCharacterDescription, newCharacterImage, newCharacterName, presetWeights, previewArtifactId, previewSrc, artifactProvider, referenceHandling, referencePreset, referenceWeights, selectedCharacter, setArtifactBusy, setArtifactStatus, setArtifacts, setCharacterBusy, setCharacters, setError, setGenerationJobs, setNewCharacterDescription, setNewCharacterImage, setNewCharacterName, setNotice, setPreviewArtifactId, setPreviewLoading, setPreviewNote, setPreviewSrc, setPreviewText, setPreviewType, setSelectedCharacter, setZipReports, setZipValidating, setZipValidationErrors, videoDuration, zipValidating } = state;
    const jobsGate = useRef(new ReadGate()).current;
    const artifactsGate = useRef(new ReadGate()).current;
    const activeJobs = useRef(false);
    const [generationSubmissionError, setGenerationSubmissionError] = useState('');
    const mutation = useRef(false);
    const completed = useRef<Set<number> | null>(null);
    const artifactsDirty = useRef(false);
    const retryUntil = useRef(0);
    const mounted = useRef(false);
    const reschedule = useRef<() => void>(() => {});
    const page = useRef(state.tab); page.current = state.tab;
    const relevant = () => page.current === 'create' || page.current === 'diagnostics';
    async function refreshCharacters() {
        if (!allowReads) return;
        const response = await api('/api/artifacts/characters/');
        setCharacters(response.profiles || []);
    }
    async function saveCharacter() {
        if (!newCharacterImage || !newCharacterName.trim())
            return;
        setCharacterBusy(true);
        setError('');
        try {
            const body = new FormData();
            body.append('name', newCharacterName.trim());
            body.append('description', newCharacterDescription.trim());
            body.append('image', newCharacterImage);
            const response = await api('/api/artifacts/characters/', { method: 'POST', body });
            await refreshCharacters();
            setSelectedCharacter(String(response.profile.id));
            setNewCharacterName('');
            setNewCharacterDescription('');
            setNewCharacterImage(null);
            setArtifactStatus('Character anchor saved privately.');
        }
        catch (e) {
            setError(String(e));
        }
        finally {
            setCharacterBusy(false);
        }
    }
    async function deleteCharacter(id: number) {
        try {
            await api(`/api/artifacts/characters/${id}/`, { method: 'DELETE' });
            if (selectedCharacter === String(id))
                setSelectedCharacter('');
            await refreshCharacters();
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function refreshArtifacts(): Promise<boolean> {
        if (!allowReads) return false;
        let committed = false;
        await artifactsGate.run(async (signal, current) => {
            const response = await api('/api/artifacts/', {signal});
            if (current()) {
                setArtifacts(response.artifacts || []);
                committed = true;
            }
        });
        return committed;
    }
    async function refreshGenerationJobs() {
        if (!allowReads) return;
        await jobsGate.run(async (signal, current) => {
            const result = await api('/api/artifacts/jobs/', {signal});
            if (!current() || mutation.current) return;
            const jobs: GenerationJob[] = result.jobs || [];
            const wasActive = activeJobs.current;
            const active = result.has_active_jobs === true || jobs.some(j => j.status === 'queued' || j.status === 'running');
            activeJobs.current = active;
            setGenerationJobs(jobs);
            setArtifactBusy(active);
            const latest = jobs.find(j => j.status === 'queued' || j.status === 'running') || jobs[0];
            if (latest?.status === 'completed') setArtifactStatus('Completed — artifact available below.');
            else if (latest?.status === 'failed') setArtifactStatus('Generation failed: ' + latest.error);
            else if (latest?.status === 'running' || latest?.status === 'queued') setArtifactStatus(latest.stage);
            else setArtifactStatus('');
            const next = new Set(jobs.filter(j => j.status === 'completed').map(j => j.id));
            if ((completed.current && completionChanged(completed.current, next)) || (wasActive && !active)) artifactsDirty.current = true;
            completed.current = next;
            if (artifactsDirty.current) {
                const committed = await refreshArtifacts();
                if (committed && current()) artifactsDirty.current = false;
            }
        });
    }
    function beginMutation(): boolean {
        if (mutation.current) return false;
        mutation.current = true;
        jobsGate.invalidate();
        return true;
    }
    async function finishMutation() {
        jobsGate.invalidate(); mutation.current = false;
        try { if (mounted.current) await refreshGenerationJobs(); }
        catch (e) {
            const retry = (e as {retryAfterMs?: number})?.retryAfterMs;
            if (typeof retry === 'number') retryUntil.current = Date.now() + retry;
            throw e;
        } finally { reschedule.current(); }
    }
    async function removeFailedGenerationJob(id: number, origin: 'create' | 'diagnostics' = 'create') {
        const {setError} = state.messageSetters[origin];
        if (!window.confirm(`Remove failed generation job #${id}? This removes its failed-job history and uploaded inputs, not generated files.`))
            return;
        if (!beginMutation()) return;
        try {
            await api(`/api/artifacts/jobs/${id}/remove-failed/`, { method: 'DELETE' });
        }
        catch (e) {
            setError(String(e));
        }
        finally {
            await finishMutation().catch(e => setError(String(e)));
        }
    }
    async function removeAllFailedGenerationJobs(origin: 'create' | 'diagnostics' = 'create') {
        const {setError, setNotice} = state.messageSetters[origin];
        if (!window.confirm('Remove ALL failed generation jobs belonging to your account, including older jobs not displayed here? Generated files and completed jobs will be kept.'))
            return;
        if (!beginMutation()) return;
        try {
            const result = await api('/api/artifacts/jobs/failed/', { method: 'DELETE' });
            setNotice(`Removed ${result.deleted} failed generation job(s).`);
        }
        catch (e) {
            setError(String(e));
        }
        finally {
            await finishMutation().catch(e => setError(String(e)));
        }
    }
    async function generateArtifact() {
        if (artifactBusy || artifactPrompt.trim().length < 5 || !beginMutation())
            return;
        setArtifactBusy(true);
        setArtifactStatus('Queuing generation...');
        setGenerationSubmissionError('');
        setError('');
        try {
            const body = new FormData();
            body.append('prompt', artifactPrompt.trim());
            body.append('provider', artifactProvider);
            body.append('format', artifactFormat);
            if (artifactFilename.trim()) body.append('filename', artifactFilename.trim());
            body.append('reference_handling', referenceHandling);
            body.append('reference_controls', JSON.stringify({ preset: referencePreset, references: artifactFiles.map((f, i) => ({ name: f.name, roles: referenceWeights[i] ?? presetWeights[referencePreset] })) }));
            body.append('character_lock', String(characterLock));
            if (selectedCharacter)
                body.append('character_id', selectedCharacter);
            if (artifactFormat === 'video_clip' || artifactFormat === 'video_reel')
                body.append('duration', (artifactFormat === 'video_reel' && !['30', '60'].includes(videoDuration)) ? '30' : (artifactFormat === 'video_clip' && !['5', '8', '10', '15'].includes(videoDuration)) ? '8' : videoDuration);
            if (activeId !== null)
                body.append('conversation_id', String(activeId));
            for (const file of artifactFiles)
                body.append('files', file);
            await api('/api/artifacts/jobs/', { method: 'POST', body });
            setArtifactFilename('');
            setArtifactStatus('Queued — waiting for the generation worker.');
            activeJobs.current = true;
        }
        catch (e) {
            setArtifactStatus('');
            setGenerationSubmissionError(e instanceof Error ? e.message : String(e));
            setArtifactBusy(false);
        }
        finally {
            await finishMutation().catch(e => setError(String(e)));
        }
    }
    async function cancelGenerationJob(id: number) {
        if (!beginMutation()) return;
        try {
            await api(`/api/artifacts/jobs/${id}/`, { method: 'DELETE' });
        }
        catch (e) {
            setError(String(e));
        }
        finally {
            await finishMutation().catch(e => setError(String(e)));
        }
    }
    async function validateZipProject(a: Artifact) {
        if (zipValidating !== null)
            return;
        setZipValidating(a.id);
        setZipValidationErrors(v => ({ ...v, [a.id]: '' }));
        try {
            const result = await api(`/api/artifacts/${a.id}/validate-project/`, { method: 'POST' });
            setZipReports(v => ({ ...v, [a.id]: result.report as ZipValidationReport }));
        }
        catch (e) {
            setZipValidationErrors(v => ({ ...v, [a.id]: String(e) }));
        }
        finally {
            setZipValidating(null);
        }
    }
    const artifactDownloadPath = (a: Artifact) => {
        if (!Number.isSafeInteger(a.id) || a.id <= 0) throw new Error('Invalid artifact identifier.');
        return `/api/artifacts/${a.id}/download/`;
    };
    const artifactBlob = (a: Artifact): Promise<Blob> => api(artifactDownloadPath(a), {signal: AbortSignal.timeout(120000)}, 'blob', 128 * 1024 * 1024);
    async function downloadZipReport(a: Artifact) {
        try {
            if (!Number.isSafeInteger(a.id) || a.id <= 0) throw new Error('Invalid artifact identifier.');
            const blob: Blob = await api(`/api/artifacts/${a.id}/validate-project/`, {signal: AbortSignal.timeout(30000)}, 'blob', 4 * 1024 * 1024);
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = a.filename.replace(/\.zip$/i, '') + '.validation.md';
            try {
                document.body.append(link);
                link.click();
            } finally {
                link.remove();
                setTimeout(() => URL.revokeObjectURL(url), 30000);
            }
        }
        catch (e) {
            setZipValidationErrors(v => ({ ...v, [a.id]: String(e) }));
        }
    }
    async function downloadArtifact(a: Artifact) {
        try {
            const blob = await artifactBlob(a);
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = a.filename;
            try {
                document.body.append(link);
                link.click();
            } finally {
                link.remove();
                setTimeout(() => URL.revokeObjectURL(url), 30000);
            }
        }
        catch (e) {
            setError(String(e));
        }
    }
    async function closePreview() {
        if (previewSrc)
            URL.revokeObjectURL(previewSrc);
        setPreviewArtifactId(null);
        setPreviewType(null);
        setPreviewSrc('');
        setPreviewText('');
        setPreviewNote('');
    }
    async function openPreview(a: Artifact) {
        if (previewArtifactId === a.id) {
            void closePreview();
            return;
        }
        await closePreview();
        setPreviewArtifactId(a.id);
        setPreviewLoading(true);
        setError('');
        try {
            if (['word', 'excel', 'powerpoint'].includes(a.format)) {
                const p = await api(`/api/artifacts/${a.id}/preview/`);
                setPreviewType('text');
                setPreviewText(p.text || '(No extractable text)');
                setPreviewNote(p.note + (p.truncated ? ' Preview truncated.' : ''));
            }
            else {
                const blob = await artifactBlob(a);
                if (a.format === 'image') {
                    setPreviewSrc(URL.createObjectURL(new Blob([blob], { type: 'image/png' })));
                    setPreviewType('image');
                }
                else if (a.format === 'video') {
                    setPreviewSrc(URL.createObjectURL(new Blob([blob], { type: 'video/mp4' })));
                    setPreviewType('video');
                }
                else if (a.format === 'pdf') {
                    setPreviewSrc(URL.createObjectURL(new Blob([blob], { type: 'application/pdf' })));
                    setPreviewType('pdf');
                }
                else if (['python', 'typescript', 'javascript', 'html', 'css', 'sql', 'json', 'yaml', 'markdown', 'text', 'csv'].includes(a.format)) {
                    const t = await blob.text();
                    setPreviewText(t.slice(0, 60000));
                    setPreviewType('text');
                    if (t.length > 60000)
                        setPreviewNote('Preview truncated to 60,000 characters. Download the complete file.');
                }
                else {
                    setPreviewNote('No built-in preview for this format. Download to open it.');
                }
            }
        }
        catch (e) {
            setError(String(e));
            setPreviewArtifactId(null);
        }
        finally {
            setPreviewLoading(false);
        }
    }
    async function renameArtifact(id: number, filename: string): Promise<boolean> {
        const value = filename.trim();
        if (!value || value.length > 160) return false;
        artifactsGate.invalidate();
        setError('');
        try {
            const response = await api(`/api/artifacts/${id}/`, {
                method: 'PATCH', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({filename: value}),
            });
            if (response?.artifact?.id !== id || typeof response.artifact.filename !== 'string') {
                throw new Error('Invalid rename response.');
            }
            artifactsGate.invalidate();
            setArtifacts(items => items.map(a => a.id === id ? {...a, filename: response.artifact.filename} : a));
            setNotice('Filename updated.');
            return true;
        } catch (e) {
            setError(String(e));
            return false;
        }
    }
    async function deleteArtifact(id: number) {
        if (!window.confirm('Delete this generated file?'))
            return;
        artifactsGate.invalidate();
        try {
            if (previewArtifactId === id)
                await closePreview();
            await api(`/api/artifacts/${id}/`, { method: 'DELETE' });
            artifactsGate.invalidate();
            await refreshArtifacts();
        }
        catch (e) {
            setError(String(e));
        }
    }
    // Root lifecycle: invalidate reads on logout/unmount. No global clock updates.
    useEffect(() => {
        mounted.current = true;
        return () => { mounted.current = false; jobsGate.invalidate(); artifactsGate.invalidate(); };
    }, [api, jobsGate, artifactsGate]);
    useEffect(() => {
        if (allowReads && (state.tab === 'create' || state.tab === 'diagnostics')) {
            void refreshArtifacts().catch(e => setError(String(e)));
            if (state.tab === 'create') void refreshCharacters().catch(e => setError(String(e)));
        }
    }, [api, state.tab, allowReads]);
    useEffect(() => {
        if (!allowReads) return;
        let disposed = false, pending = false, failures = 0;
        let timer: ReturnType<typeof setTimeout> | undefined;
        const schedule = () => {
            clearTimeout(timer);
            if (pending) return;
            const delay = pollDelay(!document.hidden, relevant(), activeJobs.current, failures, Math.max(0, retryUntil.current - Date.now()));
            if (!disposed && delay !== null) timer = setTimeout(poll, delay);
        };
        const poll = async () => {
            if (disposed || document.hidden || pending) return;
            if (mutation.current || Date.now() < retryUntil.current) { schedule(); return; }
            pending = true;
            try { await refreshGenerationJobs(); failures = 0; }
            catch (e) {
                failures++;
                const retry = (e as {retryAfterMs?: number})?.retryAfterMs;
                if (typeof retry === 'number') retryUntil.current = Date.now() + retry;
                if (!disposed && relevant()) setError(String(e));
            } finally { pending = false; schedule(); }
        };
        const wake = () => { clearTimeout(timer); if (!document.hidden) void poll(); };
        document.addEventListener('visibilitychange', wake);
        window.addEventListener('focus', wake);
        reschedule.current = schedule;
        void poll();
        return () => { disposed = true; reschedule.current = () => {}; clearTimeout(timer); document.removeEventListener('visibilitychange', wake); window.removeEventListener('focus', wake); };
    }, [api, state.tab, allowReads]);
    return { refreshCharacters, saveCharacter, deleteCharacter, refreshArtifacts, refreshGenerationJobs, removeFailedGenerationJob, removeAllFailedGenerationJobs, generateArtifact, generationSubmissionError, cancelGenerationJob, validateZipProject, downloadZipReport, downloadArtifact, closePreview, openPreview, renameArtifact, deleteArtifact };
}

import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function ArtifactAttachments({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        artifactBusy, 
        artifactFiles, 
        presetWeights, 
        referencePreset, 
        referenceWeights, 
        roles, 
        setArtifactFiles, 
        setError, 
        setReferenceWeights 
    } = workspace;
    return (<div style={{ marginTop: 12, marginBottom: 12, padding: 12, background: 'var(--raised)', borderRadius: 8 }}>
            <label htmlFor="artifact-reference-files" style={{ display: 'block', fontWeight: 600, marginBottom: 7 }}>{ragText("📎 Reference attachments (optional)")}</label>
            <span className="rag-file-local"><span className="rag-file-trigger"><span aria-hidden="true">{ragText("Choose Files")}</span><input id="artifact-reference-files" aria-label={ragText("Attach reference documents")} type="file" multiple disabled={artifactBusy} accept=".txt,.md,.csv,.json,.yaml,.yml,.py,.js,.ts,.tsx,.html,.css,.sql,.pdf,.docx,.pptx,.xlsx,.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.flac,.ogg,.mp4,.mov,.webm" onChange={e => {
            const added = Array.from(e.target.files || []);
            if (added.some(f => f.size > (/\.(mp3|wav|m4a|flac|ogg|mp4|mov|webm)$/i.test(f.name) ? 20 : /\.(png|jpg|jpeg|webp)$/i.test(f.name) ? 8 : 5) * 1024 * 1024)) {
                setError('Attachment exceeds its size limit: documents 5 MB, images 8 MB, audio/video 20 MB.');
                e.target.value = '';
                return;
            }
            if (artifactFiles.length + added.length > 3) {
                setError('You can attach up to 3 reference files.');
                e.target.value = '';
                return;
            }
            setArtifactFiles(old => [...old, ...added]);
            setReferenceWeights(old => [...old, ...added.map(() => ({ ...presetWeights[referencePreset] }))]);
            setError('');
            e.target.value = '';
        }}/></span><span className="rag-file-names" aria-live="polite">{artifactFiles.map(f=>f.name).join(", ") || ragText("No file chosen")}</span></span>
            {artifactFiles.length > 0 && <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 9 }}>{artifactFiles.map((f, i) => <span key={`${f.name}-${i}`} style={{ background: 'var(--raised-2)', padding: '5px 9px', borderRadius: 6, fontSize: 12 }}>
            {f.name} ({(f.size / 1024).toFixed(1)} KB) <button type="button" disabled={artifactBusy} onClick={() => { setArtifactFiles(old => old.filter((_, j) => i !== j)); setReferenceWeights(old => old.filter((_, j) => i !== j)); }}>×</button>
          </span>)}</div>}
            {artifactFiles.map((f, i) => /\.(png|jpg|jpeg|webp)$/i.test(f.name) && <div key={`roles-${i}`} style={{ marginTop: 10, padding: 10, background: 'var(--raised)', borderRadius: 8, border: '1px solid var(--line)' }}>
              <strong>{f.name} {ragText("— blended guidance")}</strong>
              {roles.map(role => <label key={role} style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 7 }}>
                <span style={{ minWidth: 102, textTransform: 'capitalize' }}>{role}</span>
                <input type="range" min="0" max="100" step="5" value={(referenceWeights[i] ?? presetWeights[referencePreset])[role] ?? 0} onChange={e => setReferenceWeights(old => artifactFiles.map((_, j) => j === i ? { ...(old[j] ?? presetWeights[referencePreset]), [role]: Number(e.target.value) } : (old[j] ?? { ...presetWeights[referencePreset] })))}/>
                <span>{(referenceWeights[i] ?? presetWeights[referencePreset])[role] ?? 0}%</span>
              </label>)}
            </div>)}
            <small style={{ display: 'block', marginTop: 7, color: 'var(--ink-2)' }}>{ragText("Up to 3 files: documents 5 MB, images 8 MB, audio/video 20 MB each. OpenAI supports reference images, speech transcription and video frame analysis. Motion clips/reels use uploaded still images (or one AI-generated still) and require FFmpeg in Docker. Originals are not stored.")}</small>
          </div>);
}

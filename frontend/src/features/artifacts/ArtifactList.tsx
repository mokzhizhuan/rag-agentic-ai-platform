import { OptionalTranslation } from './../../OptionalTranslation';
import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import { useState } from 'react';
import { Pagination, usePagination } from '../shared/Pagination';
import type { Workspace } from '../../hooks/useWorkspace';
export function ArtifactList({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        artifacts, 
        deleteArtifact,
        renameArtifact,
        downloadArtifact, 
        downloadZipReport, 
        openPreview, 
        previewArtifactId, 
        previewLoading, 
        previewNote, 
        previewSrc, 
        previewText, 
        previewType, 
        validateZipProject, 
        zipReports, 
        zipValidating, 
        zipValidationErrors 
    } = workspace;
    const [editing, setEditing] = useState<{id: number; filename: string} | null>(null);
    const [saving, setSaving] = useState(false);
    const [search, setSearch] = useState('');
    const [format, setFormat] = useState('');
    const visible = artifacts.filter(a => (a.id === editing?.id || a.id === previewArtifactId) || ((!format || a.format === format) && a.filename.toLowerCase().includes(search.trim().toLowerCase())));
    const pagination = usePagination(visible);
    async function saveRename() {
        if (!editing || saving || !editing.filename.trim()) return;
        setSaving(true);
        try {
            if (await renameArtifact(editing.id, editing.filename)) setEditing(null);
        } finally {
            setSaving(false);
        }
    }
    return (<article className="rag-file-library">
        <details open className="rag-generated-files-toggle">
          <summary>{ragText("Generated files (")}{artifacts.length})</summary>
          <div className="rag-generated-files-content">
        <div className="rag-library-tools"><label>{ragText("Search files")}<input type="search" value={search} onChange={e => {setSearch(e.target.value); pagination.setPage(1);}} placeholder={ragText("Find by filename")}/></label><label>{ragText("Format")}<select value={format} onChange={e => {setFormat(e.target.value); pagination.setPage(1);}}><option value="">{ragText("All formats")}</option>{Array.from(new Set(artifacts.map(a => a.format))).sort().map(f => <option key={f} value={f}>{f}</option>)}</select></label></div>
        <p className="muted">{visible.length} {ragText("matching of")} {artifacts.length} {ragText("loaded files")}</p>
        <Pagination label={ragText("Generated files")} pagination={pagination}/>
        {visible.length === 0 && <p className="muted">{artifacts.length ? ragText("No matching files.") : ragText("No artifacts yet.")}</p>}
        {pagination.rows.map(a => <div className="doc" key={a.id}>
          <div>
            {editing?.id === a.id ? <form className="artifact-rename-form" onSubmit={e => {e.preventDefault(); void saveRename();}}>
              <label htmlFor={`rename-artifact-${a.id}`}>{ragText("New filename")}</label>
              <input id={`rename-artifact-${a.id}`} value={editing.filename} maxLength={160} disabled={saving}
                onChange={e => setEditing({id: a.id, filename: e.target.value})} required autoFocus/>
              <small className="muted">{ragText("Keep the same extension; file contents and storage stay unchanged.")}</small>
              <div className="action">
                <button type="submit" disabled={saving || !editing.filename.trim()}>{saving ? ragText("Saving…") : ragText("Save name")}</button>
                <button type="button" disabled={saving} onClick={() => setEditing(null)}>{ragText("Cancel")}</button>
              </div>
            </form> : <><strong className="artifact-file-title">{a.filename}</strong><OptionalTranslation text={a.filename} file /></>}
            <p className="muted">{ragDisplay(a.format)} · {(a.byte_size / 1024).toFixed(1)} KB · {new Date(a.created_at).toLocaleString(document.documentElement.lang || undefined)}</p>
          </div>
          <div className="action">
            <button type="button" onClick={() => void openPreview(a)}>{previewArtifactId === a.id ? ragText("Hide preview") : ragText('Preview')}</button>
            {(a.format === 'zip' || a.filename.toLowerCase().endsWith('.zip')) && <button type="button" disabled={zipValidating !== null} onClick={() => void validateZipProject(a)}>{zipValidating === a.id ? ragText("Validating...") : ragText("Validate Project")}</button>}
            <button type="button" disabled={saving || editing?.id === a.id} onClick={() => setEditing({id: a.id, filename: a.filename})}>{ragText("Rename")}</button>
            <button onClick={() => void downloadArtifact(a)}>{ragText("Download")}</button>
            <button disabled={saving || editing?.id === a.id} onClick={() => void deleteArtifact(a.id)}>{ragText("Delete")}</button>
          </div>
          {zipValidationErrors[a.id] && <div role="alert" style={{ flexBasis: '100%', color: 'var(--bad-ink)', overflowWrap: 'anywhere' }}>{zipValidationErrors[a.id]}</div>}
            {zipReports[a.id] && <div style={{ flexBasis: '100%', padding: 12, marginTop: 8, background: 'var(--raised)', border: '1px solid var(--line)', borderRadius: 8 }}>
              <strong>{ragText("Project validation:")} {zipReports[a.id].summary.error} {ragText("errors ·")} {zipReports[a.id].summary.warning} {ragText("warnings ·")} {zipReports[a.id].summary.info} {ragText("info")}</strong>
              <p className="muted">{zipReports[a.id].files_analyzed} {ragText("files checked · Static analysis only; project code was not executed.")}</p>
              {zipReports[a.id].findings.length === 0 ? <p>{ragText("No findings from the implemented checks.")}</p> : <ul>{zipReports[a.id].findings.map((f, i) => <li key={i}>
                <strong>{f.severity.toUpperCase()}</strong> · {f.file || '(project)'} · {f.message}
              </li>)}</ul>}
              <details>
              <summary>{ragText("Validation limitations")}</summary>
              <ul>{zipReports[a.id].limitations.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </details>
              <button type="button" onClick={() => void downloadZipReport(a)}>{ragText("Download report (.md)")}</button>
            </div>}
            {previewArtifactId === a.id && <div style={{ flexBasis: '100%', width: '100%', marginTop: 12, padding: 14, background: 'var(--raised)', border: '1px solid var(--line)', borderRadius: 8, boxSizing: 'border-box' }}>
            <strong>{ragText("Preview:")} {a.filename}</strong><OptionalTranslation text={a.filename} file />
            {previewLoading && <p className="muted">{ragText("Loading preview...")}</p>}
            {previewType === 'image' && previewSrc && <img src={previewSrc} alt={`Preview of ${a.filename}`} style={{ display: 'block', width: '100%', maxHeight: 620, objectFit: 'contain', marginTop: 10 }}/>}
            {previewType === 'video' && previewSrc && <video controls playsInline src={previewSrc} style={{ width: '100%', maxHeight: 540, marginTop: 10 }}/>}
            {previewType === 'pdf' && previewSrc && <iframe title={`PDF preview of ${a.filename}`} src={previewSrc} style={{ width: '100%', height: 560, border: '1px solid var(--line)', marginTop: 10 }}/>}
            {previewType === 'text' && <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 520, overflow: 'auto', fontSize: 13, lineHeight: 1.5, background: 'var(--raised)', padding: 12, border: '1px solid var(--line)', borderRadius: 6 }}>{previewText}</pre>}
            {previewNote && <p className="muted">{previewNote}</p>}
          </div>}
        </div>)}
        <Pagination label={ragText("Generated files")} pagination={pagination}/>
          </div>
        </details>
      </article>);
}

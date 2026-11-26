import type { Workspace } from '../../hooks/useWorkspace';
import { MemoryPanel } from './MemoryPanel';
export function ChatAttachments({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, setChatFiles } = workspace;
    return (<div style={{ padding: '8px 14px', borderTop: '1px solid #dce7f0' }}>
           <label style={{ display: 'inline-flex', gap: 8, alignItems: 'center', fontSize: 13 }}>📎 Attach files (max 3 × 5 MB)
             <input aria-label="Attach chat files" type="file" multiple disabled={busy} onChange={e => {
            const selected = Array.from(e.target.files || []);
            setChatFiles(selected);
            e.target.value = '';
        }}/>
           </label>
           {chatFiles.length > 0 && <div style={{ fontSize: 12, marginTop: 5 }}>{chatFiles.map((f, i) => <span key={i} style={{ display: 'inline-block', padding: 5, marginRight: 6, background: '#edf2f8', borderRadius: 5 }}>
            {f.name} ({(f.size / 1024).toFixed(0)} KB) <button disabled={busy} type="button" onClick={() => setChatFiles(v => v.filter((_, j) => j !== i))}>×</button>
          </span>)}</div>}
           <small style={{ display: 'block', marginTop: 5, color: '#64748b' }}>Chat attachments are temporary. Original uploaded files are not stored; source excerpts may remain in saved messages. Use Knowledge Base for persistent document indexing.</small>
           <MemoryPanel workspace={workspace}/>
         </div>);
}

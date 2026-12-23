import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function MemoryPanel({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        busy, 
        changeMemoryMode, 
        deleteMemory, 
        memories, 
        memoryDraft, 
        memoryFeedback, 
        memoryMode, 
        saveMemory, 
        setMemoryDraft 
    } = workspace;
    return (<div style={{ marginTop: 10, background: 'var(--raised)', padding: 8, borderRadius: 6 }}>
             <strong>{ragText("AI Memory (")}{memories.length})</strong> <small>{ragText("· private to your account")}</small>
             <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 7, marginBottom: 5 }}>
               <label htmlFor="memory-mode">{ragText("Memory mode")}</label>
               <select id="memory-mode" value={memoryMode} disabled={busy} onChange={e => void changeMemoryMode(e.target.value as 'manual' | 'auto')}>
                 <option value="manual">{ragText("Manual")}</option>
            <option value="auto">{ragText("Auto")}</option>
               </select>
             </div>
             <small style={{ display: 'block', color: 'var(--ink-2)', marginBottom: 6 }}>{memoryMode === 'auto' ? ragText('Auto saves clear, non-sensitive facts explicitly stated in your messages. Temporary files and AI replies are excluded. Review or delete memories below.') : ragText('Manual only saves memories when you click Remember.')}</small>
             {memoryMode === 'manual' && <div style={{ display: 'flex', gap: 5, marginTop: 5 }}>
          <input aria-label={ragText("New memory")} style={{ flex: 1, minWidth: 0 }} value={memoryDraft} onChange={e => setMemoryDraft(e.target.value)} placeholder={ragText("Remember: My project uses Keycloak...")} maxLength={1200}/>
          <button disabled={busy || memoryDraft.trim().length < 3} onClick={() => void saveMemory()}>{ragText("Remember")}</button>
        </div>}
             {memoryMode === 'auto' && <small style={{ display: 'block', color: 'var(--ok-ink)', marginTop: 5 }}>{ragText("✓ Auto memory enabled — no manual entry needed. New memories are created only when a message clearly states a reusable fact.")}</small>}
             {memoryFeedback && <div role="status" aria-live="polite" style={{ fontSize: 12, color: 'var(--ok-ink)', marginTop: 6 }}>{memoryFeedback}</div>}
             <details style={{ marginTop: 8 }}>
          <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>{ragText("Saved memories (")}{memories.length})</summary>
               <div style={{ maxHeight: 140, overflowY: 'auto', marginTop: 5 }}>{memories.length === 0 && <small>{ragText("No long-term memories saved yet.")}</small>}{memories.map(m => <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 5, fontSize: 12, marginBottom: 5 }}>
              <span style={{ overflowWrap: 'anywhere' }}>{m.content}</span>
              <button type="button" title={ragText("Delete memory")} aria-label={`Delete memory ${m.id}`} disabled={busy} onClick={() => void deleteMemory(m.id)}>×</button>
            </div>)}</div>
             </details>
           </div>);
}

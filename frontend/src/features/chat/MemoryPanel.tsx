import { ragText } from './../../ragLanguage';
import { useState } from 'react';
import type { Memory } from '../../types';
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
        setMemoryDraft,
        activeId,
        forgetMemories,
        memoryOff,
        setMemoryOff,
        updateMemory
    } = workspace;
    const [days, setDays] = useState('');
    const [thisChat, setThisChat] = useState(false);
    const [editing, setEditing] = useState<{ memory: Memory; text: string } | null>(null);
    const origin = { manual: ragText('Saved by you'), auto: ragText('Saved automatically'), research: ragText('Saved from research') };
    const details = (m: Memory) => [origin[m.source], m.conversation_id !== null && ragText('One conversation only'),
        m.expires_at && `${ragText('Expires')} ${new Date(m.expires_at).toLocaleDateString()}`, m.version > 1 && ragText('Edited')].filter(Boolean).join(', ');
    return (<div style={{ marginTop: 10, background: 'var(--raised)', padding: 8, borderRadius: 6 }}>
             <strong>{ragText("AI Memory (")}{memories.length})</strong> <small>{ragText("· private to your account")}</small>
             <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 7, marginBottom: 5 }}>
               <label htmlFor="memory-mode">{ragText("Memory mode")}</label>
               <select id="memory-mode" value={memoryMode} disabled={busy} onChange={e => void changeMemoryMode(e.target.value as 'manual' | 'auto')}>
                 <option value="manual">{ragText("Manual")}</option>
            <option value="auto">{ragText("Auto")}</option>
               </select>
             </div>
             <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 6 }}><input type="checkbox" checked={memoryOff} disabled={busy} onChange={e => setMemoryOff(e.target.checked)}/>{ragText("Pause memory until I close this page")}</label>
             <small style={{ display: 'block', color: 'var(--ink-2)', marginBottom: 6 }}>{memoryMode === 'auto' ? ragText('Auto saves clear, non-sensitive facts explicitly stated in your messages. Temporary files and AI replies are excluded. Review or delete memories below.') : ragText('Manual only saves memories when you click Remember.') + ' ' + ragText('Passwords and keys are never saved.')}</small>
             {memoryMode === 'manual' && <div style={{ display: 'flex', gap: 5, marginTop: 5 }}>
          <input aria-label={ragText("New memory")} style={{ flex: 1, minWidth: 0 }} value={memoryDraft} onChange={e => setMemoryDraft(e.target.value)} placeholder={ragText("Remember: My project uses Keycloak...")} maxLength={1200}/>
          <button disabled={busy || memoryDraft.trim().length < 3} onClick={() => void saveMemory({ ...(days && { expires_in_days: Number(days) }), ...(thisChat && activeId !== null && { conversation_id: activeId }) })}>{ragText("Remember")}</button>
        </div>}
             {memoryMode === 'manual' && <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginTop: 5, fontSize: 12 }}>
          <label>{ragText("Keep for")} <select value={days} disabled={busy} onChange={e => setDays(e.target.value)}><option value="">{ragText("Until I delete it")}</option><option value="7">{ragText("7 days")}</option><option value="30">{ragText("30 days")}</option><option value="365">{ragText("1 year")}</option></select></label>
          <label><input type="checkbox" checked={thisChat && activeId !== null} disabled={busy || activeId === null} onChange={e => setThisChat(e.target.checked)}/> {ragText("Only in this conversation")}</label>
        </div>}
             {memoryMode === 'auto' && <small style={{ display: 'block', color: 'var(--ok-ink)', marginTop: 5 }}>{ragText("✓ Auto memory enabled — no manual entry needed. New memories are created only when a message clearly states a reusable fact.")}</small>}
             {memoryFeedback && <div role="status" aria-live="polite" style={{ fontSize: 12, color: 'var(--ok-ink)', marginTop: 6 }}>{ragText(memoryFeedback)}</div>}
             <details style={{ marginTop: 8 }}>
          <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>{ragText("Saved memories (")}{memories.length})</summary>
               <div style={{ maxHeight: 220, overflowY: 'auto', marginTop: 5 }}>{memories.length === 0 && <small>{ragText("No long-term memories saved yet.")}</small>}{memories.map(m => <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 5, fontSize: 12, marginBottom: 8 }}>
              {editing?.memory.id === m.id ? <form style={{ display: 'flex', gap: 5, flex: 1 }} onSubmit={e => { e.preventDefault(); void updateMemory(editing.memory, editing.text).then(done => done && setEditing(null)); }}>
                <input autoFocus aria-label={ragText("Edit memory")} style={{ flex: 1, minWidth: 0 }} value={editing.text} maxLength={1200} onChange={e => setEditing({ ...editing, text: e.target.value })}/>
                <button disabled={busy || editing.text.trim().length < 3}>{ragText("Save")}</button>
                <button type="button" onClick={() => setEditing(null)}>{ragText("Cancel")}</button>
              </form> : <>
                <span style={{ overflowWrap: 'anywhere', flex: 1 }}>{m.content}<small style={{ display: 'block', color: 'var(--ink-2)' }}>{details(m)}</small></span>
                <button type="button" aria-label={`${ragText("Edit memory")}: ${m.content.slice(0, 40)}`} disabled={busy} onClick={() => setEditing({ memory: m, text: m.content })}>{ragText("Edit")}</button>
                <button type="button" title={ragText("Delete memory")} aria-label={`${ragText("Delete memory")}: ${m.content.slice(0, 40)}`} disabled={busy} onClick={() => void deleteMemory(m.id)}>×</button>
              </>}
            </div>)}</div>
               {memories.length > 0 && <button type="button" style={{ marginTop: 5 }} disabled={busy} onClick={() => void forgetMemories()}>{ragText("Forget everything")}</button>}
             </details>
           </div>);
}

import type { Workspace } from '../../hooks/useWorkspace';
export function ConversationSidebar({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        activeId, 
        busy, 
        conversations, 
        removeChat, 
        selectConversation, 
        setGraphExecution,
        setActiveId, 
        setChatFiles, 
        setError, 
        setMessages, 
        setPendingQuestion, 
        setStreamSources, 
        setStreamStatus, 
        setStreamText, 
        setToolStatus 
    } = workspace;
    return (<aside className="sidebar">
        <div className="action">
          <h3>Conversations</h3>
          <button disabled={busy} onClick={() => { setGraphExecution({ route: null, nodes: [], error: '' }); setActiveId(null); setMessages([]); setChatFiles([]); setStreamSources([]); setStreamStatus(''); setToolStatus(''); setStreamText(''); setPendingQuestion(''); setError(''); }}>+ New</button>
        </div>
      {conversations.map(c => <div className={`chat-row ${activeId === c.id ? 'active' : ''}`} key={c.id}>
          <button className="chat-link" disabled={busy} onClick={() => void selectConversation(c.id)}>{c.title}</button>
          <button className="delete-small" disabled={busy} title="Delete conversation" onClick={() => void removeChat(c.id)}>×</button>
        </div>)}
      {!conversations.length && <p className="muted">No previous conversations</p>}
      </aside>);
}

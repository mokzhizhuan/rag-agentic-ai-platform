import type { Workspace } from '../../hooks/useWorkspace';
export function ChatEntry({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, question, send, setQuestion } = workspace;
    return (<div className="chat-entry">
        <textarea aria-label="Your question" rows={3} value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        void send();
    } }} placeholder="Ask a general question or about your documents..."/>
        <button disabled={busy || (question.trim().length < 2 && !chatFiles.length)} onClick={() => void send()}>{busy ? 'Streaming...' : 'Send'}</button>
      </div>);
}

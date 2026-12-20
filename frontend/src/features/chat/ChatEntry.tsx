import type { Workspace } from '../../hooks/useWorkspace';
export function ChatEntry({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, question, send, setQuestion, canStopChat, stopChat, chatRequestError } = workspace;
    return (<>
      {chatRequestError && <p role="alert">{chatRequestError}</p>}
      <div className="chat-entry">
        <textarea aria-label="Your question" rows={3} disabled={busy} value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        void send();
    } }} placeholder="Ask a general question or about your documents..."/>
        {busy && canStopChat ? <button type="button" onClick={stopChat}>Stop generation</button> :
        <button type="button" disabled={busy || (question.trim().length < 2 && !chatFiles.length)} onClick={() => void send()}>{busy ? 'Working...' : 'Send'}</button>}
      </div>
    </>);
}

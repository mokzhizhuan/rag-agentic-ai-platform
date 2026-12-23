import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function ChatEntry({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, question, send, setQuestion, canStopChat, stopChat, chatRequestError } = workspace;
    return (<>
      {chatRequestError && <p role="alert">{chatRequestError}</p>}
      <div className="chat-entry">
        <textarea aria-label={ragText("Your question")} rows={3} disabled={busy} value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (!e.nativeEvent.isComposing && e.nativeEvent.keyCode !== 229 && e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        void send();
    } }} placeholder={ragText("Ask a general question or about your documents...")}/>
        {busy && canStopChat ? <button type="button" onClick={stopChat}>{ragText("Stop generation")}</button> :
        <button type="button" className="primary" disabled={busy || (question.trim().length < 2 && !chatFiles.length)} onClick={() => void send()}>{busy ? ragText('Working...') : ragText('Send')}</button>}
      </div>
    </>);
}

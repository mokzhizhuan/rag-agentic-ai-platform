import type { Workspace } from '../../hooks/useWorkspace';
import { MessageList } from './MessageList';
import { ConversationSidebar } from './ConversationSidebar';
import { ChatAttachments } from './ChatAttachments';
import { ChatEntry } from './ChatEntry';
import { ChatToolbar } from './ChatToolbar';

export function ChatPage({ workspace }: { workspace: Workspace }) {
  const { mode, engine } = workspace;

  const modeDescription = engine === 'langgraph' && mode === 'auto'
    ? 'LangGraph uses rule-based routing between documents, calculator and general AI. Web search is disabled.'
    : mode === 'auto'
    ? 'Auto chooses between general AI knowledge and your indexed documents. Web search is disabled; document citations appear when used.'
    : mode === 'rag'
      ? 'Answers use only authorized uploaded documents, with source citations.'
      : 'Agentic mode chooses a read-only tool: knowledge search or calculator.';

  return (
    <div className="chat-layout">
      <ConversationSidebar workspace={workspace} />
      <section className="chat-panel">
        <h2>Conversation History & AI Memory</h2>
        <ChatToolbar workspace={workspace} />
        <p className="muted">{modeDescription}</p>
        <MessageList workspace={workspace} />
        <ChatAttachments workspace={workspace} />
        <ChatEntry workspace={workspace} />
      </section>
    </div>
  );
}

import { ragText } from './../../ragLanguage';

import type { Workspace } from '../../hooks/useWorkspace';

import { MessageList } from './MessageList';
import { LangflowMessageList } from './LangflowMessageList';
import { ConversationSidebar } from './ConversationSidebar';
import { ChatAttachments } from './ChatAttachments';
import { ChatEntry } from './ChatEntry';
import { ChatToolbar } from './ChatToolbar';
import { DurableAgentPanel } from './DurableAgentPanel';

export function ChatPage({
    workspace
}: {
    workspace: Workspace;
}) {

    const {
        mode,
        engine,
        busy,
        setLangflowResult,
        setQuestion,
        setError,
    } = workspace;

    const isLangflow = engine === 'langflow';

    const modeDescription =
        isLangflow
            ? 'Langflow answers using only your authorized Knowledge Base documents. Responses are temporary and are not saved to conversation history.'
            : mode === 'advanced'
            ? 'Experimental local agent: bounded calculator and knowledge tools, no attachments or conversation memory. Progress streams; the final answer arrives together.'
            : engine === 'langgraph' && mode === 'auto'
            ? 'LangGraph uses rule-based routing between documents, calculator and general AI. Web search is disabled.'
            : mode === 'auto'
            ? 'Auto chooses between general AI knowledge and your indexed documents. Web search is disabled; document citations appear when used.'
            : mode === 'rag'
            ? 'Answers use only authorized uploaded documents, with source citations.'
            : 'Agentic mode chooses a read-only tool: knowledge search or calculator.';

    return (

        <div className="chat-layout">

            {isLangflow ? (

                <aside className="sidebar">

                    <h3>{ragText("Langflow Session")}</h3>

                    <button
                        disabled={busy}
                        onClick={() => {
                            setLangflowResult(null);
                            setQuestion('');
                            setError('');
                        }}
                    >
                        {ragText("+ New Session")}
                    </button>

                    <p className="muted">
                        {ragText("Temporary RAG session.")}
                    </p>

                    <p className="muted">
                        {ragText("Conversation history and AI memory are not enabled for Langflow.")}
                    </p>

                </aside>

            ) : (

                <ConversationSidebar
                    workspace={workspace}
                />
            )}

            <section className="chat-panel">

                <h2>
                    {isLangflow
                        ? ragText("Langflow Knowledge Chat")
                        : ragText('AI Assistant')}
                </h2>

                <ChatToolbar
                    workspace={workspace}
                />

                <p className="muted">
                    {ragText(modeDescription)}
                </p>

                {isLangflow ? (

                    <LangflowMessageList
                        workspace={workspace}
                    />

                ) : (

                    <MessageList
                        workspace={workspace}
                    />
                )}

                {mode === 'advanced' && engine === 'langgraph' && <DurableAgentPanel api={workspace.api}/> }

                <ChatEntry
                    workspace={workspace}
                />

                {!isLangflow && mode !== 'advanced' && (

                    <details className="chat-extras" open={workspace.chatFiles.length > 0 || undefined}>
                        <summary>{ragText('Files and memory')}{workspace.chatFiles.length > 0 && ` (${workspace.chatFiles.length})`}</summary>
                        <ChatAttachments
                            workspace={workspace}
                        />
                    </details>
                )}

            </section>

        </div>
    );
}

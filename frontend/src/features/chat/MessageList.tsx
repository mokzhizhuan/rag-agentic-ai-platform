import { OptionalTranslation } from './../../OptionalTranslation';
import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
import { AgentWorkflowPanel } from './AgentWorkflowPanel';
import { PipelinePanel } from './PipelinePanel';
import { GraphMemoryPanel } from './GraphMemoryPanel';
import { AdvancedWorkflowPanel } from './AdvancedWorkflowPanel';
import { SourceView } from '../shared/SourceView';
import { CitedText } from './CitedText';
import { sourceNote } from '../shared/runErrors';
import { EditableChatPrompt } from './EditableChatPrompt';
export function MessageList({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, messages, pendingQuestion, streamSources, streamStatus, streamText, toolStatus } = workspace;
    return (<div className="message-list">
        <details className="rag-chat-inspector">
          <summary>{ragText("AI details")} {busy ? ragText("· Working") : ''}</summary>
        {workspace.mode !== 'advanced' && <PipelinePanel workspace={workspace}/>}
        {workspace.engine === 'langgraph' && workspace.mode !== 'advanced' && <GraphMemoryPanel key={workspace.activeId ?? 'new'} workspace={workspace} />}
        {workspace.engine === 'langgraph' && workspace.mode !== 'advanced' && <AgentWorkflowPanel execution={workspace.graphExecution} running={busy && !!pendingQuestion} />}
        {workspace.engine === 'langgraph' && workspace.mode === 'advanced' && <AdvancedWorkflowPanel execution={workspace.graphExecution} running={busy && !!pendingQuestion} />}
        </details>
    {messages.length ? messages.map(m => <div className={`message ${m.role}`} key={m.id}>
          <div className="message-label">{m.role === 'assistant' ? ragText('AI Assistant') : ragText('You')}{m.model && <small> · {m.model}</small>}</div>
          {m.role === 'user'
            ? <EditableChatPrompt content={m.content} busy={busy} onResend={text => workspace.editChatMessage(text, m.id)} />
            : <><CitedText text={m.content}/><OptionalTranslation text={m.content} disabled={busy} /></>}
          {m.sources?.length > 0 && <details>
            <summary>{ragText("Sources (")}{m.sources.length})</summary>
            {m.sources.map((s, i) => <div className="source" key={`${s.document_id}-${s.chunk_index}-${i}`}>
              <strong><mark>[{s.citation_id ?? i + 1}]</mark> {s.filename}</strong><OptionalTranslation text={s.filename} file />
              <small> {ragText("· chunk")} {s.chunk_index}{s.page ? ` · page ${s.page}` : ''} · {s.rerank_score !== undefined ? `rerank ${s.rerank_score.toFixed(4)}` : `similarity ${s.similarity ?? 'N/A'}`}</small>
              {s.source && <small>{Object.entries(s.source).map(([key,value]) => `${key}: ${value}`).join(' · ')}</small>}
              {s.availability && <p><strong>{sourceNote(s.availability)}</strong></p>}
              {s.conflict && <p><strong>{ragText('Another document disagrees with this source')}</strong></p>}
              {!!s.path?.length && <small> · {ragText('Found through')}: {s.path.map(step => `${step.filename} (${step.entity})`).join(', ')}</small>}
              {s.excerpt && <p>{s.excerpt}</p>}
              {!s.availability && s.chunk_id !== undefined && s.document_id > 0 && <SourceView api={workspace.api} documentId={s.document_id} chunkId={s.chunk_id} />}
            </div>)}
          </details>}
        </div>) : !busy ? <div className="chat-empty"><strong>{ragText("What would you like to explore?")}</strong><p>{ragText("Ask a question about your knowledge or get general AI help.")}</p>
        </div> : null}
        {pendingQuestion && <div className="message user">
          <div className="message-label">{ragText("You")}</div>
          <p>{pendingQuestion}</p>
        </div>}
        {workspace.memoriesUsed.length > 0 && <small className="muted">{ragText("Used your saved memories")}: {workspace.memoriesUsed.map(m => m.content.slice(0, 80)).join('; ')}</small>}
        {!busy && pendingQuestion && streamText && <div className="message assistant">
          <div className="message-label">{ragText("Incomplete answer, not saved")}</div>
          <p>{streamText}</p>
        </div>}
        {busy && <div className="message assistant" aria-live="polite">
          <div className="message-label">{ragText("AI Assistant ·")} {ragText(streamStatus || 'Working...')}</div>
          <p>{streamText || ragText('Please wait...')}{toolStatus && <small> {ragText("· Tool:")} {toolStatus}</small>}</p>
          {streamSources.length > 0 && <details>
            <summary>{ragText("Sources (")}{streamSources.length})</summary>
            {streamSources.map((src, i) => <div className="source" key={i}>
              <strong>[{src.citation_id ?? i + 1}] {src.filename}</strong><OptionalTranslation text={src.filename} file />
              <small> {ragText("· chunk")} {src.chunk_index} · {src.rerank_score !== undefined ? `rerank ${src.rerank_score.toFixed(4)}` : `similarity ${src.similarity ?? 'N/A'}`}</small>
              <p>{src.excerpt}</p>
            </div>)}
          </details>}
        </div>}
      </div>);
}

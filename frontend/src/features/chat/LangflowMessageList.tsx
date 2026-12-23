import { OptionalTranslation } from './../../OptionalTranslation';
import { ragText } from './../../ragLanguage';

import type { Workspace } from '../../hooks/useWorkspace';

import { PipelinePanel } from './PipelinePanel';
import { EditableChatPrompt } from './EditableChatPrompt';

export function LangflowMessageList({
    workspace
}: {
    workspace: Workspace;
}) {

    const {
        busy,
        pendingQuestion,
        streamStatus,
        langflowResult,
    } = workspace;

    const result = langflowResult?.response;

    function formatDuration(value: number | null) {

        if (value === null) {
            return 'Not performed';
        }

        return value >= 1000
            ? `${(value / 1000).toFixed(2)} s`
            : `${value.toFixed(2)} ms`;
    }

    return (

        <div className="message-list">

            <PipelinePanel workspace={workspace} />

            {!langflowResult && !busy && (

                <div className="chat-empty">

                    {ragText("Ask a question about your authorized Knowledge Base documents.")}

                    <br />

                    <em>
                        {ragText("Which database does Project Bluebird use?")}
                    </em>

                </div>
            )}

            {langflowResult && result && (

                <>

                    <div className="message user">

                        <div className="message-label">
                            {ragText("You")} </div>

                        <EditableChatPrompt key={langflowResult.question} content={langflowResult.question}
                            busy={busy} maxLength={1000} onResend={text => workspace.editChatMessage(text)} />

                    </div>

                    <div className="message assistant">

                        <div className="message-label">
                            {ragText("Langflow Assistant")}
                            <small> &middot; Ollama RAG</small>
                        </div>

                        <p>{result.answer}</p><OptionalTranslation text={result.answer} disabled={busy} />

                        {!result.generation_performed && (

                            <p className="muted">
                                {ragText("Model generation was skipped because no usable document evidence was available.")}
                            </p>
                        )}

                        {result.sources.length > 0 && (

                            <details>

                                <summary>
                                    {ragText("Sources (")}{result.sources.length})
                                </summary>

                                {result.sources.map(source => (

                                    <div
                                        className="source"
                                        key={`${source.document_id}-${source.chunk_index}-${source.citation}`}
                                    >

                                        <strong>
                                            [{source.citation}]
                                            {' '}
                                            {source.filename}
                                        </strong><OptionalTranslation text={source.filename} file />

                                        <small>
                                            {' '}{ragText("· chunk")}
                                            {' '}{source.chunk_index}

                                            {source.page !== null
                                                ? ` · page ${source.page}`
                                                : ''}

                                            {' '}{ragText("· similarity")}
                                            {' '}
                                            {source.similarity.toFixed(4)}
                                        </small>

                                        <p>{source.excerpt}</p>

                                    </div>
                                ))}

                            </details>
                        )}

                        {result.generation_performed && (

                            <p className="muted">

                                {ragText("Citation indices:")}
                                {' '}

                                {result.citations.all_citations_valid
                                    ? ragText("Valid")
                                    : ragText("Missing or invalid citations")}

                            </p>
                        )}

                        {result.citations.invalid_indices.length > 0 && (

                            <p className="muted">

                                {ragText("Invalid citation references:")}
                                {' '}
                                {result.citations.invalid_indices.join(', ')}

                            </p>
                        )}

                        <div className="ai-pipeline-panel">

                            <div className="ai-pipeline-title">
                                {ragText("Langflow Execution Metrics")}
                            </div>

                            <div className="ai-pipeline-grid">

                                <div>
                                    <small>{ragText("Retrieval")}</small>

                                    <strong>
                                        {formatDuration(
                                            result.metrics.retrieval_ms
                                        )}
                                    </strong>
                                </div>

                                <div>
                                    <small>{ragText("Generation")}</small>

                                    <strong>
                                        {formatDuration(
                                            result.metrics.generation_ms
                                        )}
                                    </strong>
                                </div>

                                <div>
                                    <small>{ragText("Total execution")}</small>

                                    <strong>
                                        {formatDuration(
                                            result.metrics.total_ms
                                        )}
                                    </strong>
                                </div>

                                <div>
                                    <small>{ragText("Retrieved chunks")}</small>

                                    <strong>
                                        {result.metrics.retrieved_chunks}
                                    </strong>
                                </div>

                                <div>
                                    <small>{ragText("Supplied chunks")}</small>

                                    <strong>
                                        {result.metrics.supplied_chunks}
                                    </strong>
                                </div>

                                <div>
                                    <small>{ragText("Generation performed")}</small>

                                    <strong>
                                        {result.generation_performed
                                            ? ragText("Yes")
                                            : ragText("No")}
                                    </strong>
                                </div>

                            </div>

                        </div>

                        <small className="muted">

                            {ragText("Temporary response. Not saved to conversation history.")}

                        </small>

                    </div>

                </>
            )}

            {busy && pendingQuestion && (

                <div className="message user">

                    <div className="message-label">
                        {ragText("You")} </div>

                    <p>{pendingQuestion}</p>

                </div>
            )}

            {busy && (

                <div
                    className="message assistant"
                    aria-live="polite"
                >

                    <div className="message-label">
                        {ragText("Langflow Assistant")}
                    </div>

                    <p>
                        {streamStatus || 'Working...'}
                    </p>

                    <small className="muted">
                        {ragText("The first request may take longer while Ollama loads its models.")}
                    </small>

                </div>
            )}

        </div>
    );
}

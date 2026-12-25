import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function PipelinePanel({ workspace }: {
    workspace: Workspace;
}) {
    const { engine, provider } = workspace;

    if (workspace.retrievalProfile !== 'standard') return <div className="ai-pipeline-panel">
        <div className="ai-pipeline-title">{workspace.retrievalProfile === 'research' ? ragText('Research') : workspace.retrievalProfile === 'deep' ? ragText('Deep') : ragText('Advanced')} {ragText("RAG · Shared retrieval")}</div>
        <div className="ai-pipeline-flow"><span>JWT</span><b>→</b><span>{ragText("Owner-filtered hybrid retrieval")}</span><b>→</b><span>{ragText("Rerank / compress")}</span><b>→</b><span>{engine} {ragText("generation")}</span><b>→</b><span>{ragText("Buffered citation check")}</span></div>
        <small className="ai-pipeline-note">{ragText("Local Ollama only; lexical sufficiency and literal citation checks are not semantic verification.")}</small>
    </div>;

    if (engine === 'langflow') return (

        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                {ragText("Selected AI Pipeline · Langflow")}
            </div>

            <div className="ai-pipeline-grid">

                <div>
                    <small>{ragText("Framework")}</small>
                    <strong>Langflow</strong>
                </div>

                <div>
                    <small>{ragText("Generation provider")}</small>
                    <strong>Ollama</strong>
                </div>

                <div>
                    <small>{ragText("Knowledge retriever")}</small>
                    <strong>Django ORM</strong>
                </div>

                <div>
                    <small>{ragText("Vector database")}</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>

            </div>

            <div className="ai-pipeline-flow">

                <span>{ragText("Query")}</span>
                <b>&rarr;</b>

                <span>{ragText("JWT Authentication")}</span>
                <b>&rarr;</b>

                <span>{ragText("Embedding")}</span>
                <b>&rarr;</b>

                <span>{ragText("Owner-filtered Retrieval")}</span>
                <b>&rarr;</b>

                <span>{ragText("Secure Context")}</span>
                <b>&rarr;</b>

                <span>{ragText("Langflow Workflow")}</span>
                <b>&rarr;</b>

                <span>{ragText("Ollama Generation")}</span>
                <b>&rarr;</b>

                <span>{ragText("Citation Validation")}</span>

            </div>

            <small className="ai-pipeline-note">
                {ragText("Django authenticates the user and retrieves authorized passages. Langflow orchestrates local AI generation. Generation is skipped when no usable evidence is available.")}
            </small>

        </div>
    );

    if (engine === 'llamaindex') return (
        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                {ragText("Selected AI Pipeline · LlamaIndex")}
            </div>

            <div className="ai-pipeline-grid">

                <div>
                    <small>{ragText("Framework")}</small>
                    <strong>LlamaIndex Core</strong>
                </div>

                <div>
                    <small>{ragText("Generation provider")}</small>
                    <strong>Ollama</strong>
                </div>

                <div>
                    <small>{ragText("Knowledge retriever")}</small>
                    <strong>LlamaIndex BaseRetriever</strong>
                </div>

                <div>
                    <small>{ragText("Vector database")}</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>

            </div>

            <div className="ai-pipeline-flow">

                <span>{ragText("Query")}</span>
                <b>&rarr;</b>

                <span>{ragText("Embedding")}</span>
                <b>&rarr;</b>

                <span>{ragText("Retrieval")}</span>
                <b>&rarr;</b>

                <span>TextNode</span>
                <b>&rarr;</b>

                <span>ChatMessage</span>
                <b>&rarr;</b>

                <span>{ragText("Ollama Generation")}</span>
                <b>&rarr;</b>

                <span>{ragText("Stream")}</span>

            </div>

            <small className="ai-pipeline-note">
                {ragText("Owner-filtered retrieval using LlamaIndex BaseRetriever and NodeWithScore. Retrieval is used when the selected mode and request require it.")}
            </small>

        </div>
    );

    if (engine === 'langgraph') return (
        <div className="ai-pipeline-panel">
            <div className="ai-pipeline-title">{ragText("Selected AI Pipeline · LangGraph")}</div>
            <div className="ai-pipeline-grid">
                <div><small>{ragText("Framework")}</small><strong>{ragText("LangGraph StateGraph")}</strong></div>
                <div><small>{ragText("Generation provider")}</small><strong>{provider === 'ollama' ? 'Ollama' : 'OpenAI'}</strong></div>
                <div><small>{ragText("Knowledge retriever")}</small><strong>{ragText("LangChain BaseRetriever")}</strong></div>
                <div><small>{ragText("Vector database")}</small><strong>PostgreSQL + pgvector</strong></div>
            </div>
            <div className="ai-pipeline-flow"><span>{ragText("Initialize")}</span><b>→</b><span>{ragText("Router")}</span><b>→</b><span>{ragText("Selected tool")}</span><b>→</b><span>{ragText("Finalize")}</span></div>
            <small className="ai-pipeline-note">{ragText("Rule-based routing; only the selected branch runs.")}</small>
        </div>
    );
    return (<div className="ai-pipeline-panel">

          <div className="ai-pipeline-title">
            {ragText("Selected AI Pipeline")}
          </div>

          <div className="ai-pipeline-grid">

            <div>
              <small>{ragText("Framework")}</small>
              <strong>
                {engine === 'langchain'
            ? 'LangChain'
            : engine === 'haystack' ? ragText("Haystack") : ragText('Custom Python')}
              </strong>
            </div>

            <div>
              <small>{ragText("Generation provider")}</small>
              <strong>
                {provider === 'ollama'
            ? 'Ollama'
            : 'OpenAI'}
              </strong>
            </div>

            <div>
              <small>{ragText("Knowledge retriever")}</small>
              <strong>
                {engine === 'langchain'
            ? ragText("LangChain BaseRetriever")
            : 'Django ORM'}
              </strong>
            </div>

            <div>
              <small>{ragText("Vector database")}</small>
              <strong>PostgreSQL + pgvector</strong>
            </div>

          </div>

          
          <div className="ai-pipeline-flow">

            <span>{ragText("Query")}</span>
            <b>→</b>

            <span>{ragText("Embedding")}</span>
            <b>→</b>

            <span>{ragText("Retrieval")}</span>
            <b>→</b>

            <span>
              {engine === 'langchain'
                ? 'ChatPromptTemplate'
                : ragText("Context")}
            </span>

            <b>→</b>

            <span>
              {engine === 'langchain'
                ? ragText("LCEL Generation")
                : ragText("Custom Generation")}
            </span>

            {engine === 'langchain' && (
              <>
                <b>→</b>
                <span>StrOutputParser</span>
              </>
            )}

          </div>


          <small className="ai-pipeline-note">
            {ragText("Retrieval is used when the selected mode and request require it.")}
          </small>

        </div>);
}

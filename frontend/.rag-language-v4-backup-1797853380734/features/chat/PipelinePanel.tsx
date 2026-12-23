import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function PipelinePanel({ workspace }: {
    workspace: Workspace;
}) {
    const { engine, provider } = workspace;

    if (workspace.retrievalProfile !== 'standard') return <div className="ai-pipeline-panel">
        <div className="ai-pipeline-title">{workspace.retrievalProfile === 'deep' ? ragText('Deep') : ragText('Advanced')} RAG · Shared retrieval</div>
        <div className="ai-pipeline-flow"><span>JWT</span><b>→</b><span>Owner-filtered hybrid retrieval</span><b>→</b><span>Rerank / compress</span><b>→</b><span>{engine} generation</span><b>→</b><span>Buffered citation check</span></div>
        <small className="ai-pipeline-note">Local Ollama only; lexical sufficiency and literal citation checks are not semantic verification.</small>
    </div>;

    if (engine === 'langflow') return (

        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                Selected AI Pipeline &middot; Langflow
            </div>

            <div className="ai-pipeline-grid">

                <div>
                    <small>{ragText("Framework")}</small>
                    <strong>Langflow</strong>
                </div>

                <div>
                    <small>Generation provider</small>
                    <strong>Ollama</strong>
                </div>

                <div>
                    <small>Knowledge retriever</small>
                    <strong>Django ORM</strong>
                </div>

                <div>
                    <small>{ragText("Vector database")}</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>

            </div>

            <div className="ai-pipeline-flow">

                <span>Query</span>
                <b>&rarr;</b>

                <span>JWT Authentication</span>
                <b>&rarr;</b>

                <span>Embedding</span>
                <b>&rarr;</b>

                <span>Owner-filtered Retrieval</span>
                <b>&rarr;</b>

                <span>Secure Context</span>
                <b>&rarr;</b>

                <span>Langflow Workflow</span>
                <b>&rarr;</b>

                <span>Ollama Generation</span>
                <b>&rarr;</b>

                <span>Citation Validation</span>

            </div>

            <small className="ai-pipeline-note">
                Django authenticates the user and retrieves
                authorized passages. Langflow orchestrates
                local AI generation. Generation is skipped
                when no usable evidence is available.
            </small>

        </div>
    );

    if (engine === 'llamaindex') return (
        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                Selected AI Pipeline &middot; LlamaIndex
            </div>

            <div className="ai-pipeline-grid">

                <div>
                    <small>{ragText("Framework")}</small>
                    <strong>LlamaIndex Core</strong>
                </div>

                <div>
                    <small>Generation provider</small>
                    <strong>Ollama</strong>
                </div>

                <div>
                    <small>Knowledge retriever</small>
                    <strong>LlamaIndex BaseRetriever</strong>
                </div>

                <div>
                    <small>{ragText("Vector database")}</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>

            </div>

            <div className="ai-pipeline-flow">

                <span>Query</span>
                <b>&rarr;</b>

                <span>Embedding</span>
                <b>&rarr;</b>

                <span>{ragText("Retrieval")}</span>
                <b>&rarr;</b>

                <span>TextNode</span>
                <b>&rarr;</b>

                <span>ChatMessage</span>
                <b>&rarr;</b>

                <span>Ollama Generation</span>
                <b>&rarr;</b>

                <span>Stream</span>

            </div>

            <small className="ai-pipeline-note">
                Owner-filtered retrieval using LlamaIndex
                BaseRetriever and NodeWithScore.
                Retrieval is used when the selected mode
                and request require it.
            </small>

        </div>
    );

    if (engine === 'langgraph') return (
        <div className="ai-pipeline-panel">
            <div className="ai-pipeline-title">Selected AI Pipeline · LangGraph</div>
            <div className="ai-pipeline-grid">
                <div><small>{ragText("Framework")}</small><strong>LangGraph StateGraph</strong></div>
                <div><small>Generation provider</small><strong>{provider === 'ollama' ? 'Ollama' : 'OpenAI'}</strong></div>
                <div><small>Knowledge retriever</small><strong>LangChain BaseRetriever</strong></div>
                <div><small>{ragText("Vector database")}</small><strong>PostgreSQL + pgvector</strong></div>
            </div>
            <div className="ai-pipeline-flow"><span>Initialize</span><b>→</b><span>Router</span><b>→</b><span>Selected tool</span><b>→</b><span>Finalize</span></div>
            <small className="ai-pipeline-note">Rule-based routing; only the selected branch runs.</small>
        </div>
    );
    return (<div className="ai-pipeline-panel">

          <div className="ai-pipeline-title">
            Selected AI Pipeline
          </div>

          <div className="ai-pipeline-grid">

            <div>
              <small>{ragText("Framework")}</small>
              <strong>
                {engine === 'langchain'
            ? 'LangChain'
            : ragText('Custom Python')}
              </strong>
            </div>

            <div>
              <small>Generation provider</small>
              <strong>
                {provider === 'ollama'
            ? 'Ollama'
            : 'OpenAI'}
              </strong>
            </div>

            <div>
              <small>Knowledge retriever</small>
              <strong>
                {engine === 'langchain'
            ? 'LangChain BaseRetriever'
            : 'Django ORM'}
              </strong>
            </div>

            <div>
              <small>{ragText("Vector database")}</small>
              <strong>PostgreSQL + pgvector</strong>
            </div>

          </div>

          
          <div className="ai-pipeline-flow">

            <span>Query</span>
            <b>→</b>

            <span>Embedding</span>
            <b>→</b>

            <span>{ragText("Retrieval")}</span>
            <b>→</b>

            <span>
              {engine === 'langchain'
                ? 'ChatPromptTemplate'
                : 'Context'}
            </span>

            <b>→</b>

            <span>
              {engine === 'langchain'
                ? 'LCEL Generation'
                : 'Custom Generation'}
            </span>

            {engine === 'langchain' && (
              <>
                <b>→</b>
                <span>StrOutputParser</span>
              </>
            )}

          </div>


          <small className="ai-pipeline-note">
            Retrieval is used when the selected mode
            and request require it.
          </small>

        </div>);
}

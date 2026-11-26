import type { Workspace } from '../../hooks/useWorkspace';
export function PipelinePanel({ workspace }: {
    workspace: Workspace;
}) {
    const { engine, provider } = workspace;
    return (<div className="ai-pipeline-panel">

          <div className="ai-pipeline-title">
            Selected AI Pipeline
          </div>

          <div className="ai-pipeline-grid">

            <div>
              <small>Framework</small>
              <strong>
                {engine === 'langchain'
            ? 'LangChain'
            : 'Custom Python'}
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
              <small>Vector database</small>
              <strong>PostgreSQL + pgvector</strong>
            </div>

          </div>

          
          <div className="ai-pipeline-flow">

            <span>Query</span>
            <b>→</b>

            <span>Embedding</span>
            <b>→</b>

            <span>Retrieval</span>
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

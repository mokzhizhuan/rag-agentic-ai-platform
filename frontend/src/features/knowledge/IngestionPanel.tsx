
import type { Workspace } from '../../hooks/useWorkspace';
import type { IngestionEngine } from '../../types';

export function IngestionPanel({
    workspace
}: {
    workspace: Workspace;
}) {
    const {
        ingestionEngine,
        setIngestionEngine,
        busy,
    } = workspace;

    const isLangChain = ingestionEngine === 'langchain';

    return (
        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                Document Ingestion Framework
            </div>

            {/* Framework selection */}
            <div className="action">
                <label>
                    Framework

                    <select
                        value={ingestionEngine}
                        disabled={busy}
                        onChange={e =>
                            setIngestionEngine(e.target.value as IngestionEngine)
                        }
                    >
                        <option value="custom">
                            Custom Python
                        </option>

                        <option value="langchain">
                            LangChain
                        </option>
                    </select>
                </label>
            </div>

            {/* Pipeline configuration */}
            <div
                className="ai-pipeline-grid"
                style={{ marginTop: 12 }}
            >
                <div>
                    <small>Text splitter</small>
                    <strong>
                        {isLangChain
                            ? 'Recursive Character'
                            : 'Custom Python'}
                    </strong>
                </div>

                <div>
                    <small>Default chunk size</small>
                    <strong>1,000 characters</strong>
                </div>

                <div>
                    <small>Default overlap</small>
                    <strong>160 characters</strong>
                </div>

                <div>
                    <small>Vector database</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>
            </div>

            {/* Ingestion workflow */}
            <div className="ai-pipeline-flow">
                <span>Extract</span>
                <b>→</b>

                {isLangChain && (
                    <>
                        <span>Clean</span>
                        <b>→</b>
                    </>
                )}

                <span>Split</span>
                <b>→</b>

                <span>Embed</span>
                <b>→</b>

                <span>Store</span>
            </div>

            {/* Framework description */}
            <small className="ai-pipeline-note">
                {isLangChain
                    ? 'Prefers natural text boundaries and removes unnecessary separators.'
                    : 'Uses the existing custom document splitting algorithm.'}
            </small>

        </div>
    );
}

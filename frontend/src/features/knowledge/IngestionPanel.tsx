
import type { Workspace } from '../../hooks/useWorkspace';
import type { IngestionEngine } from '../../types';

const FRAMEWORK_CONFIG = {
    custom: {
        splitter: 'Custom Python',
        chunkSize: '1,000 characters',
        overlap: '160 characters',
        clean: false,
        description:
            'Uses the existing custom document splitting algorithm.',
    },
    langchain: {
        splitter: 'Recursive Character',
        chunkSize: '1,000 characters',
        overlap: '160 characters',
        clean: true,
        description:
            'Prefers natural text boundaries and removes unnecessary separators.',
    },
    llamaindex: {
        splitter: 'SentenceSplitter',
        chunkSize: '192 tokens',
        overlap: '32 tokens',
        clean: true,
        description:
            'Uses token-based sentence splitting with the shared embedding and PostgreSQL storage pipeline.',
    },
};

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

    const config = FRAMEWORK_CONFIG[ingestionEngine];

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
                            setIngestionEngine(
                                e.target.value as IngestionEngine
                            )
                        }
                    >
                        <option value="custom">
                            Custom Python
                        </option>

                        <option value="langchain">
                            LangChain
                        </option>

                        <option value="llamaindex">
                            LlamaIndex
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
                    <strong>{config.splitter}</strong>
                </div>

                <div>
                    <small>Default chunk size</small>
                    <strong>{config.chunkSize}</strong>
                </div>

                <div>
                    <small>Default overlap</small>
                    <strong>{config.overlap}</strong>
                </div>

                <div>
                    <small>Vector database</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>
            </div>

            {/* Ingestion workflow */}
            <div className="ai-pipeline-flow">
                <span>Extract</span>
                <b>&rarr;</b>

                {config.clean && (
                    <>
                        <span>Clean</span>
                        <b>&rarr;</b>
                    </>
                )}

                <span>Split</span>
                <b>&rarr;</b>

                <span>Embed</span>
                <b>&rarr;</b>

                <span>Store</span>
            </div>

            {/* Framework description */}
            <small className="ai-pipeline-note">
                {config.description}
            </small>

        </div>
    );
}

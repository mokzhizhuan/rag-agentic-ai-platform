import { ragText } from './../../ragLanguage';

import type { Workspace } from '../../hooks/useWorkspace';
import type { IngestionEngine, ChunkingStrategy } from '../../types';
import { effectiveChunking } from '../../services/retrievalComparison';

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
        chunkingStrategy,
        setChunkingStrategy,
        busy,
    } = workspace;

    const strategy = effectiveChunking(ingestionEngine, chunkingStrategy);
    const config = strategy === 'standard' ? FRAMEWORK_CONFIG[ingestionEngine] : {
        splitter: strategy === 'semantic' ? 'Semantic boundaries' : 'Parent-child hierarchy',
        chunkSize: 'Up to 500 characters', overlap: 'None', clean: false,
        description: strategy === 'semantic' ? 'Embedding similarity at sentence boundaries (additional embedding calls).' : 'Child chunks with parent metadata (up to 2,000 characters).',
    };

    return (
        <div className="ai-pipeline-panel">

            <div className="ai-pipeline-title">
                {ragText("Document Ingestion Framework")}
            </div>

            {/* Framework selection */}
            <div className="r7-ingestion-control">
                <label>
                    {ragText("Framework")} <select
                        value={ingestionEngine}
                        disabled={busy}
                        onChange={e =>
                            setIngestionEngine(
                                e.target.value as IngestionEngine
                            )
                        }
                    >
                        <option value="custom">
                            {ragText("Custom Python")} </option>

                        <option value="langchain">
                            LangChain
                        </option>

                        <option value="llamaindex">
                            LlamaIndex
                        </option>
                    </select>
                </label>
            </div>

            <label className="r7-ingestion-control">
                {ragText("Chunking strategy")}
                <select value={strategy} disabled={busy || ingestionEngine !== 'custom'} onChange={e=>setChunkingStrategy(e.target.value as ChunkingStrategy)}>
                    <option value="standard">{ragText("Standard")}</option>
                    <option value="semantic">{ragText("Semantic")}</option>
                    <option value="hierarchical">{ragText("Hierarchical")}</option>
                </select>
            </label>
            {ingestionEngine !== 'custom' && <small className="muted">{ragText("Advanced chunking requires Custom Python ingestion.")}</small>}

            {/* Pipeline configuration */}
            <div
                className="ai-pipeline-grid"
                style={{ marginTop: 12 }}
            >
                <div>
                    <small>{ragText("Text splitter")}</small>
                    <strong>{ragText(String(config.splitter ?? ""))}</strong>
                </div>

                <div>
                    <small>{ragText("Default chunk size")}</small>
                    <strong>{ragText(String(config.chunkSize ?? ""))}</strong>
                </div>

                <div>
                    <small>{ragText("Default overlap")}</small>
                    <strong>{ragText(String(config.overlap ?? ""))}</strong>
                </div>

                <div>
                    <small>{ragText("Vector database")}</small>
                    <strong>PostgreSQL + pgvector</strong>
                </div>
            </div>

            {/* Ingestion workflow */}
            <div className="ai-pipeline-flow">
                <span>{ragText("Extract")}</span>
                <b>&rarr;</b>

                {config.clean && (
                    <>
                        <span>{ragText("Clean")}</span>
                        <b>&rarr;</b>
                    </>
                )}

                <span>{ragText("Split")}</span>
                <b>&rarr;</b>

                <span>{ragText("Embed")}</span>
                <b>&rarr;</b>

                <span>{ragText("Store")}</span>
            </div>

            {/* Framework description */}
            <small className="ai-pipeline-note">
                {ragText(String(config.description ?? ""))}
            </small>

        </div>
    );
}

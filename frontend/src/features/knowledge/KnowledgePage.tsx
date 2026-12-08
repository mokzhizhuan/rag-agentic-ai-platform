
import type { Workspace } from '../../hooks/useWorkspace';
import { IngestionPanel } from './IngestionPanel';

export function KnowledgePage({
    workspace
}: {
    workspace: Workspace;
}) {
    const {
        busy,
        docs,
        file,
        query,
        removeDoc,
        results,
        search,
        setFile,
        setQuery,
        setUploadFeedback,
        upload,
        uploadFeedback
    } = workspace;

    return (
        <section className="knowledge-studio">

            <h2>Knowledge Base</h2>

            {/* SECTION 1 - Document upload */}
            <article>
                <h3>Upload knowledge document</h3>

                <p className="muted">
                    Text-based PDF, DOCX, TXT, Markdown, CSV or XLSX • max 10 MB
                </p>

                <IngestionPanel workspace={workspace} />

                <div className="action">
                    <input
                        id="doc-file"
                        type="file"
                        accept=".pdf,.docx,.txt,.md,.csv,.xlsx"
                        onChange={e => {
                            setFile(e.target.files?.[0] ?? null);
                            setUploadFeedback(null);
                        }}
                    />

                    <button
                        disabled={!file || busy}
                        onClick={() => void upload()}
                    >
                        {busy ? 'Indexing...' : 'Upload & index'}
                    </button>
                </div>

                {/* Upload feedback */}
                {uploadFeedback && (
                    <div
                        role={
                            uploadFeedback.kind === 'error'
                                ? 'alert'
                                : 'status'
                        }
                        aria-live="polite"
                        style={{
                            marginTop: 12,
                            padding: '10px 12px',
                            borderRadius: 7,
                            border: `1px solid ${
                                uploadFeedback.kind === 'error'
                                    ? '#9f3648'
                                    : uploadFeedback.kind === 'success'
                                        ? '#257f68'
                                        : '#475569'
                            }`,
                            background:
                                uploadFeedback.kind === 'error'
                                    ? '#321c2a'
                                    : uploadFeedback.kind === 'success'
                                        ? '#12352f'
                                        : '#1e293b',
                            color:
                                uploadFeedback.kind === 'error'
                                    ? '#fecdd3'
                                    : uploadFeedback.kind === 'success'
                                        ? '#bbf7d0'
                                        : '#e2e8f0',
                            fontSize: 13,
                            lineHeight: 1.5,
                            overflowWrap: 'anywhere'
                        }}
                    >
                        <strong>
                            {uploadFeedback.kind === 'error'
                                ? 'Upload not completed'
                                : uploadFeedback.kind === 'success'
                                    ? 'Upload successful'
                                    : 'Processing'}
                        </strong>

                        {' — '}

                        {uploadFeedback.message}
                    </div>
                )}
            </article>

            {/* SECTION 2 - Indexed documents */}
            <article>

                <h3>My documents ({docs.length})</h3>

                {docs.map(d => (
                    <div className="doc" key={d.id}>

                        {/* Document information */}
                        <div style={{ flex: 1, minWidth: 0 }}>

                            <strong>{d.filename}</strong>

                            <p className="muted">
                                {d.status} ·{' '}
                                {d.chunk_count} chunks ·{' '}
                                {d.embedding_model} ·{' '}
                                {(d.byte_size / 1024).toFixed(1)} KB
                            </p>

                            {/* Ingestion framework */}
                            <p
                                className="muted"
                                style={{
                                    color: '#93c5fd',
                                    marginTop: 4,
                                    marginBottom: 0
                                }}
                            >
                               Ingestion: {
                                    d.ingestion_engine === 'llamaindex'
                                        ? 'LlamaIndex'
                                        : d.ingestion_engine === 'langchain'
                                            ? 'LangChain'
                                            : d.ingestion_engine === 'custom'
                                                ? 'Custom Python'
                                                : 'Unknown'
                                } · Chunking: {d.chunking_strategy ?? 'standard'}
                            </p>

                            {/* Indexing error */}
                            {d.error && (
                                <p className="error">
                                    {d.error}
                                </p>
                            )}

                        </div>

                        <button
                            onClick={() => void removeDoc(d.id)}
                        >
                            Delete
                        </button>

                    </div>
                ))}

                {docs.length === 0 && (
                    <p className="muted">
                        No indexed documents yet
                    </p>
                )}

            </article>

            {/* SECTION 3 - Semantic retrieval */}
            <article>

                <h3>Test semantic retrieval</h3>

                <div className="action">

                    <input
                        className="search"
                        value={query}
                        onChange={e => setQuery(e.target.value)}
                        placeholder="Search document content"
                    />

                    <button
                        disabled={busy || query.trim().length < 2}
                        onClick={() => void search()}
                    >
                        Search
                    </button>

                </div>

                {/* Retrieval results */}
                {results.map((m, i) => (
                    <div className="match" key={i}>

                        <strong>
                            {m.filename}
                            {m.page ? ` · p.${m.page}` : ''}
                        </strong>

                        <small>
                            Similarity: {m.similarity}
                        </small>

                        <p>{m.text}</p>

                    </div>
                ))}

            </article>

        </section>
    );
}

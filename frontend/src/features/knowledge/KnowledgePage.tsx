import { OptionalTranslation } from './../../OptionalTranslation';
import { ragText } from './../../ragLanguage';

import { useState } from 'react';
import { Pagination, usePagination } from '../shared/Pagination';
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

    const [filename, setFilename] = useState('');
    const [status, setStatus] = useState('');
    const matching = docs.filter(d => (!status || d.status === status) && d.filename.toLowerCase().includes(filename.trim().toLowerCase()));
    const pagination = usePagination(matching);

    return (
        <section className="knowledge-studio">

            <h2>{ragText("Knowledge Library")}</h2>
            <p className="muted">{ragText("Upload, search and manage your private knowledge.")}</p>
            <div className="r7-knowledge-stats" aria-label={ragText("Loaded document statistics")}>
                <div><span>{ragText("Documents loaded")}</span><strong>{docs.length}</strong></div>
                <div><span>{ragText("Ready documents")}</span><strong>{docs.filter(d => d.status === 'ready').length}</strong></div>
                <div><span>{ragText("Indexed chunks (loaded)")}</span><strong>{docs.filter(d => d.status === 'ready').reduce((total, d) => total + d.chunk_count, 0)}</strong></div>
            </div>
            <div className="rag-knowledge-columns">
            <div>

            {/* SECTION 1 - Document upload */}
            <article>
                <h3>{ragText("Upload knowledge document")}</h3>

                <p className="muted">
                    {ragText("Text-based PDF, DOCX, TXT, Markdown, CSV or XLSX • maximum 10 MiB per file")}
                </p>

                <details open className="r7-ingestion-settings"><summary>{ragText("Advanced ingestion settings")}</summary><IngestionPanel workspace={workspace} /></details>

                <div className="action r7-upload-controls">
                    <span className="rag-file-local"><span className="rag-file-trigger"><span aria-hidden="true">{ragText("Choose File")}</span><input
                        aria-label={ragText("Choose knowledge document")}
                        disabled={busy}
                        id="doc-file"
                        type="file"
                        accept=".pdf,.docx,.txt,.md,.csv,.xlsx"
                        onChange={e => {
                            setFile(e.target.files?.[0] ?? null);
                            setUploadFeedback(null);
                        }}
                    /></span><span className="rag-file-names" aria-live="polite">{file?.name || ragText("No file chosen")}</span></span>

                    <button
                        disabled={!file || busy}
                        onClick={() => void upload()}
                    >
                        {busy ? ragText("Indexing...") : ragText("Upload & index")}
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
                                ? ragText("Upload not completed")
                                : uploadFeedback.kind === 'success'
                                    ? ragText("Upload successful")
                                    : ragText("Processing")}
                        </strong>

                        {' — '}

                        {uploadFeedback.message}
                    </div>
                )}
            </article>

            {/* SECTION 3 - Semantic retrieval */}
            <article>

                <h3>{ragText("Test semantic retrieval")}</h3>

                <div className="action">

                    <input
                        className="search"
                        aria-label={ragText("Search document content")}
                        value={query}
                        onChange={e => setQuery(e.target.value)}
                        placeholder={ragText("Search document content")}
                    />

                    <button
                        disabled={busy || query.trim().length < 2}
                        onClick={() => void search()}
                    >
                        {ragText("Search")}
                    </button>

                </div>

                {/* Retrieval results */}
                {results.map((m, i) => (
                    <div className="match" key={i}>

                        <strong>
                            {m.filename}
                            {m.page ? ` · p.${m.page}` : ''}
                        </strong><OptionalTranslation text={m.filename} file />

                        <small>
                            {ragText("Similarity:")} {m.similarity}
                        </small>

                        <p>{m.text}</p>

                    </div>
                ))}

            </article>

            </div>
            <div>
            {/* SECTION 2 - Indexed documents */}
            <article>

                <details open className="rag-document-library">
                <summary>{ragText("My documents (")}{docs.length})</summary>
                <div className="rag-document-library-content">
                <p className="muted">{matching.length} {ragText("matching of")} {docs.length} {ragText("loaded documents")}</p>
                <div className="rag-library-tools">
                    <label>{ragText("Search documents")}<input type="search" value={filename} onChange={e => {setFilename(e.target.value); pagination.setPage(1);}} placeholder={ragText("Find by filename")} /></label>
                    <label>{ragText("Status")}<select value={status} onChange={e => {setStatus(e.target.value); pagination.setPage(1);}}><option value="">{ragText("All statuses")}</option>{Array.from(new Set(docs.map(d => d.status))).sort().map(value => <option key={value} value={value}>{ragText(String(value ?? ""))}</option>)}</select></label>
                </div>
                <Pagination label={ragText("Documents")} pagination={pagination}/>

                <div className="rag-document-rows">
                {pagination.rows.map(d => (
                    <div className="doc rag-compact-document" key={d.id}>

                        {/* Document information */}
                        <div style={{ flex: 1, minWidth: 0 }}>

                            <strong>{d.filename}</strong><OptionalTranslation text={d.filename} file />

                            <p className="muted">
                                <span className="r7-document-status" data-status={d.status}>{ragText(String(d.status ?? ""))}</span> ·{' '}
                                {(d.byte_size / 1024).toFixed(1)} KiB
                            </p>

                            <details className="rag-document-detail"><summary>{ragText("Document details")}</summary>
                            <p className="muted">{d.chunk_count} {ragText("chunks ·")} {d.embedding_model}</p>
                            {/* Ingestion framework */}
                            <p
                                className="muted"
                                style={{
                                    color: '#93c5fd',
                                    marginTop: 4,
                                    marginBottom: 0
                                }}
                            >
                               {ragText("Ingestion:")} {
                                    d.ingestion_engine === 'llamaindex'
                                        ? 'LlamaIndex'
                                        : d.ingestion_engine === 'langchain'
                                            ? 'LangChain'
                                            : d.ingestion_engine === 'custom'
                                                ? ragText('Custom Python')
                                                : ragText("Unknown")
                                } {ragText("· Chunking:")} {d.chunking_strategy ?? 'standard'}
                            </p>

                            </details>
                            {/* Indexing error */}
                            {d.error && (
                                <p className="error">
                                    {d.error}
                                </p>
                            )}

                        </div>

                        <button
                            className="rag-document-delete"
                            aria-label={`Delete ${d.filename}`}
                            onClick={() => void removeDoc(d.id)}
                        >
                            {ragText("Delete")} </button>

                    </div>
                ))}
                </div>

                {pagination.pages > 1 && <Pagination label={ragText("Documents")} pagination={pagination}/>}
                {matching.length === 0 && (
                    <p className="muted">
                        {docs.length ? ragText("No matching documents") : ragText("No indexed documents yet")}
                    </p>
                )}
                </div>
                </details>

            </article>

            </div>
            </div>
        </section>
    );
}

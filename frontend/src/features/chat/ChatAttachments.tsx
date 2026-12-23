import { ragText } from './../../ragLanguage';
import { useState } from 'react';
import { CHAT_ATTACHMENT_ACCEPT, appendChatAttachments } from '../../services/chatAttachmentValidation';
import type { Workspace } from '../../hooks/useWorkspace';
import { MemoryPanel } from './MemoryPanel';

export function ChatAttachments({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, setChatFiles } = workspace;
    const [attachmentError, setAttachmentError] = useState('');

    return (
        <div style={{
            padding: '8px 14px',
            borderTop: '1px solid var(--line)'
        }}>

            {/* File selection */}
            <label style={{
                display: 'inline-flex',
                gap: 8,
                alignItems: 'center',
                fontSize: 13,
                color: 'var(--ink)'
            }}>
                {ragText("📎 Add files (")}{chatFiles.length}{ragText("/3; max 5 MiB each, 10 MiB total)")} <span className="rag-file-local"><span className="rag-file-trigger"><span aria-hidden="true">{ragText("Choose Files")}</span><input
                    aria-label={ragText("Attach chat files")}
                    type="file"
                    multiple
                    accept={CHAT_ATTACHMENT_ACCEPT}
                    disabled={busy || chatFiles.length >= 3}
                    onChange={e => {
                        const selected = Array.from(
                            e.target.files || []
                        );

                        e.target.value = '';
                        if (!selected.length) return;
                        const { files, error } = appendChatAttachments(chatFiles, selected);
                        setAttachmentError(error || '');
                        if (!error) setChatFiles(files);
                    }}
                /></span><span className="rag-file-names" aria-live="polite">{chatFiles.map(f=>f.name).join(", ") || ragText("No file chosen")}</span></span>
            </label>

            {attachmentError && (
                <p role="alert" style={{ color: 'var(--bad-ink)', fontSize: 13, margin: '6px 0' }}>
                    {attachmentError} {ragText("Previous selection retained.")}
                </p>
            )}

            {/* Selected attachment files */}
            {chatFiles.length > 0 && (
                <div style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: 8,
                    marginTop: 8
                }}>
                    {chatFiles.map((file, i) => (
                        <div
                            key={i}
                            style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 10,
                                padding: '6px 10px',
                                background: 'var(--raised)',
                                border: '1px solid var(--line)',
                                borderRadius: 8,
                                color: 'var(--ink)',
                                fontSize: 13,
                                maxWidth: '100%',
                                minWidth: 0
                            }}
                        >
                            <span>📄</span>

                            <div style={{
                                minWidth: 0,
                                overflowWrap: 'anywhere'
                            }}>
                                <span style={{
                                    color: 'var(--ink)',
                                    fontWeight: 500
                                }}>
                                    {file.name}
                                </span>

                                <span style={{
                                    color: 'var(--ink-2)',
                                    fontSize: 12,
                                    marginLeft: 6
                                }}>
                                    ({(file.size / 1024).toFixed(1)} KB)
                                </span>
                            </div>

                            <button
                                type="button"
                                disabled={busy}
                                title={`Remove ${file.name}`}
                                aria-label={`Remove ${file.name}`}
                                onClick={() => {
                                    setAttachmentError('');
                                    setChatFiles(previous =>
                                        previous.filter(
                                            (_, j) => j !== i
                                        )
                                    );
                                }}
                                style={{
                                    background: 'var(--accent)',
                                    color: 'var(--ink)',
                                    border: '1px solid var(--accent-line)',
                                    borderRadius: 6,
                                    width: 28,
                                    height: 28,
                                    padding: 0,
                                    flexShrink: 0,
                                    cursor: busy
                                        ? 'not-allowed'
                                        : 'pointer',
                                    fontWeight: 700,
                                    fontSize: 16,
                                    opacity: busy ? 0.5 : 1
                                }}
                            >
                                ×
                            </button>
                        </div>
                    ))}
                </div>
            )}

            {/* Attachment retention information */}
            <small style={{
                display: 'block',
                marginTop: 8,
                color: 'var(--ink-2)',
                lineHeight: 1.5
            }}>
                {ragText("Chat attachments are temporary. Original uploaded files are not stored; source excerpts may remain in saved messages. Use Knowledge Base for persistent document indexing.")} </small>

            <MemoryPanel workspace={workspace} />
        </div>
    );
}

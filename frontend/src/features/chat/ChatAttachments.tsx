
import type { Workspace } from '../../hooks/useWorkspace';
import { MemoryPanel } from './MemoryPanel';

export function ChatAttachments({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, chatFiles, setChatFiles } = workspace;

    return (
        <div style={{
            padding: '8px 14px',
            borderTop: '1px solid #475569'
        }}>

            {/* File selection */}
            <label style={{
                display: 'inline-flex',
                gap: 8,
                alignItems: 'center',
                fontSize: 13,
                color: '#e2e8f0'
            }}>
                📎 Attach files (max 3 × 5 MB)

                <input
                    aria-label="Attach chat files"
                    type="file"
                    multiple
                    disabled={busy}
                    onChange={e => {
                        const selected = Array.from(
                            e.target.files || []
                        );

                        setChatFiles(selected);
                        e.target.value = '';
                    }}
                />
            </label>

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
                                background: '#1e293b',
                                border: '1px solid #475569',
                                borderRadius: 8,
                                color: '#f8fafc',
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
                                    color: '#f8fafc',
                                    fontWeight: 500
                                }}>
                                    {file.name}
                                </span>

                                <span style={{
                                    color: '#94a3b8',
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
                                onClick={() =>
                                    setChatFiles(previous =>
                                        previous.filter(
                                            (_, j) => j !== i
                                        )
                                    )
                                }
                                style={{
                                    background: '#4f46e5',
                                    color: '#ffffff',
                                    border: '1px solid #6366f1',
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
                color: '#94a3b8',
                lineHeight: 1.5
            }}>
                Chat attachments are temporary. Original uploaded
                files are not stored; source excerpts may remain
                in saved messages. Use Knowledge Base for
                persistent document indexing.
            </small>

            <MemoryPanel workspace={workspace} />
        </div>
    );
}

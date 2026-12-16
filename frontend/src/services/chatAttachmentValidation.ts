/** Metadata checks mirror chat/attachments.py; server extraction remains authoritative. */
export const MAX_CHAT_FILES = 3;
export const MAX_CHAT_FILE_BYTES = 5 * 1024 * 1024;
export const MAX_CHAT_TOTAL_BYTES = 10 * 1024 * 1024;
export const CHAT_ATTACHMENT_EXTENSIONS = [".bmp", ".c", ".cfg", ".cpp", ".cs", ".css", ".csv", ".docx", ".go", ".h", ".html", ".ifc", ".ini", ".ipynb", ".java", ".js", ".json", ".jsonl", ".jsx", ".log", ".md", ".pdf", ".pptx", ".ps1", ".py", ".rs", ".sh", ".sql", ".toml", ".ts", ".tsv", ".tsx", ".txt", ".xlsm", ".xlsx", ".xml", ".yaml", ".yml"] as const;
export const CHAT_ATTACHMENT_ACCEPT = CHAT_ATTACHMENT_EXTENSIONS.join(',');
const supported = new Set<string>(CHAT_ATTACHMENT_EXTENSIONS);
export type AttachmentMetadata = { name: string; size: number };

export function validateChatAttachments(files: readonly AttachmentMetadata[]): string | null {
    if (files.length > MAX_CHAT_FILES) return 'Maximum 3 files per message.';
    let total = 0;
    for (const file of files) {
        const name = file.name.replace(/\\/g, '/').split('/').pop()!.trim();
        if (!name || Array.from(name).length > 150 || name.startsWith('.')) return 'Invalid attachment filename.';
        if (!Number.isSafeInteger(file.size) || file.size < 0) return `${name}: invalid file size.`;
        if (file.size === 0) return `${name}: empty file.`;
        if (file.size > MAX_CHAT_FILE_BYTES) return `${name}: maximum size is 5 MiB.`;
        total += file.size;
        if (total > MAX_CHAT_TOTAL_BYTES) return 'Maximum combined size is 10 MiB.';
        const dot = name.lastIndexOf('.');
        const suffix = dot > 0 ? name.slice(dot).toLowerCase() : '';
        if (!supported.has(suffix)) return `${name}: unsupported attachment format.`;
    }
    return null;
}

/** Append a selection atomically; keep the existing files on validation failure. */
export function appendChatAttachments<T extends AttachmentMetadata>(current: readonly T[], selected: readonly T[]): { files: T[]; error: string | null } {
    const combined = [...current, ...selected];
    const error = validateChatAttachments(combined);
    return { files: error ? [...current] : combined, error };
}

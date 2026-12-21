import { OptionalTranslation } from './../../OptionalTranslation';
import { ragText } from './../../ragLanguage';
import { useState } from 'react';

export function EditableChatPrompt({ content, busy, maxLength = 1500, onResend }: {
    content: string;
    busy: boolean;
    maxLength?: number;
    onResend: (draft: string) => Promise<boolean>;
}) {
    const [editing, setEditing] = useState(false);
    const [draft, setDraft] = useState('');
    const attachmentNote = content.match(/\n\n\[Attachments: [^\n]*\]$/);
    const original = attachmentNote ? content.slice(0, attachmentNote.index) : content;

    if (!editing) return <>
        <p>{content}</p>
        <button type="button" disabled={busy} onClick={() => {
            setDraft(original);
            setEditing(true);
        }}>{ragText("Edit message")}</button>
    <OptionalTranslation text={original} disabled={busy} /></>;

    const length = Array.from(draft.trim()).length;
    return <form onSubmit={async event => {
        event.preventDefault();
        if (busy || length < 2 || length > maxLength) return;
        if (await onResend(draft)) setEditing(false);
    }}>
        <label>{ragText("Edit message")} <textarea autoFocus rows={3} value={draft} disabled={busy} onChange={event => setDraft(event.target.value)} />
        </label>
        {attachmentNote && <small>{ragText("Add any original files again using the attachment picker.")}</small>}
        <div className="action">
            <button type="submit" disabled={busy || length < 2 || length > maxLength}>{ragText("Save and resend")}</button>
            <button type="button" disabled={busy} onClick={() => setEditing(false)}>{ragText("Cancel edit")}</button>
        </div>
    </form>;
}

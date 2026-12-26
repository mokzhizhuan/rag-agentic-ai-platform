import { useEffect, useRef, useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { Api } from '../../services/api';
import './sourceView.css';

type Passage = {
    filename: string; page: number | null; text: string; kind?: string; row?: number; worksheet?: string; headers?: string[]; cells?: string[];
    method?: 'native' | 'ocr'; confidence?: number; doubtful?: string[]; doubtful_cells?: number[]; has_picture: boolean;
};

/** Shows where a cited passage comes from: the table row with its column names, and the page with the place outlined. */
export function SourceView({ api, documentId, chunkId }: { api: Api; documentId: number; chunkId: number }) {
    const [passage, setPassage] = useState<Passage | null>(null);
    const [picture, setPicture] = useState('');
    const [state, setState] = useState<'closed' | 'loading' | 'open' | 'failed'>('closed');
    const active = useRef<AbortController | null>(null);
    useEffect(() => () => active.current?.abort(), []);
    useEffect(() => () => { if (picture) URL.revokeObjectURL(picture); }, [picture]);
    const path = `/api/knowledge/documents/${documentId}/passages/${chunkId}/`;

    async function open() {
        const controller = new AbortController();
        active.current = controller;
        setState('loading');
        try {
            const found: Passage = await api(path, { signal: controller.signal });
            setPassage(found);
            setState('open');
            if (found.has_picture) {
                const blob = await api(`${path}picture/`, { signal: controller.signal }, 'blob', 8 * 1024 * 1024) as Blob;
                if (!controller.signal.aborted) setPicture(URL.createObjectURL(blob));
            }
        } catch {
            // Without the picture the row and text are still useful.
            if (!controller.signal.aborted) setState(now => now === 'open' ? now : 'failed');
        }
    }
    if (state === 'closed' || state === 'loading' || state === 'failed') return <div className="source-view">
        <button type="button" disabled={state === 'loading'} onClick={() => void open()}>{state === 'loading' ? ragText('Loading...') : ragText('Show in document')}</button>
        {state === 'failed' && <p role="alert">{ragText('This source is no longer available.')}</p>}
    </div>;
    const place = [passage!.page && `${ragText('Page')} ${passage!.page}`, passage!.worksheet, passage!.row && `${ragText('Row')} ${passage!.row}`].filter(Boolean).join(' · ');
    return <section className="source-view" aria-label={`${passage!.filename} ${place}`}>
        <button type="button" onClick={() => { active.current?.abort(); setPicture(''); setState('closed'); }}>{ragText('Hide')}</button>
        <p>{place}{passage!.method === 'ocr' && <> · {ragText('Read from a scan')}{passage!.confidence !== undefined && ` (${passage!.confidence}%)`}</>}</p>
        {passage!.headers && passage!.cells
            ? <div className="source-view-table" role="region" aria-label={ragText('Table row')} tabIndex={0}><table>
                <thead><tr>{passage!.headers.map((h, i) => <th scope="col" key={i}>{h}</th>)}</tr></thead>
                <tbody><tr>{passage!.cells.map((c, i) => <td key={i}>{c}{passage!.doubtful_cells?.includes(i) && <> <small>({ragText('uncertain')})</small></>}</td>)}</tr></tbody>
            </table></div>
            : <p>{passage!.text}</p>}
        {!!passage!.doubtful?.length && <p>{ragText('Uncertain words')}: {passage!.doubtful.join(', ')}</p>}
        {picture && <img src={picture} alt={`${passage!.filename}, ${place}. ${ragText('The cited place is outlined in red.')}`} />}
    </section>;
}

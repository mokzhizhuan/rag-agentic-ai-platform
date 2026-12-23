import { ragText } from './../../ragLanguage';
import { useEffect, useState } from 'react';
import './pagination.css';

export function pageBounds(total: number, requested: number, size: number) {
    const pages = Math.max(1, Math.ceil(total / size));
    const page = Math.min(pages, Math.max(1, requested));
    const start = (page - 1) * size;
    const end = Math.min(total, start + size);
    return { pages, page, start, end };
}
export function usePagination<T>(items: readonly T[]) {
    const [requested, setPage] = useState(1);
    const [size, setSize] = useState(20);
    const bounds = pageBounds(items.length, requested, size);
    useEffect(() => { if (requested !== bounds.page) setPage(bounds.page); }, [requested, bounds.page]);
    return { ...bounds, size, total: items.length, rows: items.slice(bounds.start, bounds.end), setPage,
        changeSize: (next: number) => { setSize(next); setPage(1); } };
}
type PaginationProps = ReturnType<typeof usePagination<unknown>>;
export function Pagination({ label, pagination: p }: { label: string; pagination: PaginationProps }) {
    return <div className="rag-pagination" role="group" aria-label={`${label} pagination`}>
        <span role="status">{ragText("Showing")} {p.total ? `${p.start + 1}–${p.end}` : "0"} {ragText("of")} {p.total} {ragText("loaded records")}</span>
        <label>{ragText("Per page")} <select value={p.size} onChange={e => p.changeSize(Number(e.target.value))}>
            {[5, 10, 20, 50].map(n => <option key={n} value={n}>{n}</option>)}
        </select></label>
        <div className="rag-pagination-controls">
            <button type="button" disabled={p.page === 1} onClick={() => p.setPage(1)}>{ragText("First")}</button>
            <button type="button" disabled={p.page === 1} onClick={() => p.setPage(p.page - 1)}>{ragText("Previous")}</button>
            <span>{ragText("Page")} {p.page} {ragText("of")} {p.pages}</span>
            <button type="button" disabled={p.page === p.pages} onClick={() => p.setPage(p.page + 1)}>{ragText("Next")}</button>
            <button type="button" disabled={p.page === p.pages} onClick={() => p.setPage(p.pages)}>{ragText("Last")}</button>
        </div>
    </div>;
}

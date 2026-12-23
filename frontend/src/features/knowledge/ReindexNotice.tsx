import { useEffect, useRef, useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { Api } from '../../services/api';

const path = '/api/knowledge/reindex/';
/** After an embedding model change, older documents stay unsearchable until they are updated. */
export function ReindexNotice({ api, documents, onUpdated }: { api: Api; documents: number; onUpdated: () => Promise<void> }) {
  const [outdated, setOutdated] = useState(0);
  const [total, setTotal] = useState(0);
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState('');
  const run = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    if (!run.current) void api(path, { signal: controller.signal }).then(value => { if (Number.isSafeInteger(value.outdated)) setOutdated(value.outdated); }).catch(() => undefined);
    return () => controller.abort();
  }, [api, documents]);
  useEffect(() => () => run.current?.abort(), []);
  async function update() {
    if (run.current) return;
    const controller = new AbortController(); run.current = controller;
    setRunning(true); setMessage(''); setTotal(outdated);
    let left = outdated;
    try {
      while (left > 0) {
        const value = await api(path, { method: 'POST', signal: controller.signal });
        // Stop rather than repeat the same document forever.
        if (!Number.isSafeInteger(value.outdated) || value.outdated >= left) throw new Error('No progress');
        left = value.outdated; setOutdated(left);
      }
      setMessage('All documents are searchable again.');
    } catch {
      if (!controller.signal.aborted) setMessage('The update stopped. Check that the embedding model is installed in Ollama, then continue.');
    } finally {
      run.current = null;
      if (!controller.signal.aborted) { setRunning(false); await onUpdated().catch(() => undefined); }
    }
  }
  if (!outdated && !message) return null;
  return <div className="app-callout" role="status">
    {outdated > 0 && <><p><strong>{outdated} {ragText('documents need a search update.')}</strong> {ragText('They were indexed with a different search model, so answers cannot use them yet. Your files do not need to be uploaded again.')}</p>
      {running ? <progress aria-label={ragText('Search update')} value={total - outdated} max={total}/> : <button type="button" className="primary" onClick={() => void update()}>{ragText('Update documents')}</button>}</>}
    {message && <p>{ragText(message)}</p>}
  </div>;
}

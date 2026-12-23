import { useEffect, useState, useSyncExternalStore } from 'react';
import { ragText } from '../../ragLanguage';
import { API } from '../../services/api';
import { connection } from '../../services/connection';

async function reachable(): Promise<boolean> {
  const response = await fetch(API + '/api/health/live/', { cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout(5000) });
  return response.ok;
}
/** Shown only while the backend cannot be reached. Reloads workspace data once it returns. */
export function ConnectionNotice({ onRecovered }: { onRecovered: () => void }) {
  const online = useSyncExternalStore(connection.subscribe, () => connection.online);
  const recoveries = useSyncExternalStore(connection.subscribe, () => connection.recoveries);
  const [seen] = useState(recoveries);
  const [checking, setChecking] = useState(false);
  useEffect(() => connection.watch(reachable), []);
  useEffect(() => { if (recoveries > seen) onRecovered(); }, [recoveries]);
  if (online) return null;
  const check = async () => {
    setChecking(true);
    try { connection.report(await reachable()); } catch { /* still offline; the notice stays */ }
    finally { setChecking(false); }
  };
  return <div className="app-offline" role="alert">
    <span><strong>{ragText('Connection lost.')}</strong> {ragText('Your work on this page is kept. Reconnecting automatically.')}</span>
    <button type="button" disabled={checking} onClick={() => void check()}>{checking ? ragText('Checking…') : ragText('Try now')}</button>
  </div>;
}

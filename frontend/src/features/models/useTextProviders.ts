import { useEffect, useState } from 'react';
import type { Api } from '../../services/api';

export type ProviderInfo = { id: string; label: string; access: 'local' | 'free_tier' | 'trial' | 'paid'; configured: boolean; model: string; key_url: string; secret: string; external: boolean };

export function parseProviders(value: unknown): ProviderInfo[] {
  const body = value as { schema?: unknown; providers?: unknown } | null;
  if (body?.schema !== 'text-providers-v1' || !Array.isArray(body.providers)) throw new Error('Invalid provider response.');
  return body.providers.map(row => {
    if (!row || ['id', 'label', 'model', 'key_url', 'secret'].some(key => typeof row[key] !== 'string') || typeof row.configured !== 'boolean'
      || !['local', 'free_tier', 'trial', 'paid'].includes(row.access) || (row.key_url && !row.key_url.startsWith('https://'))) throw new Error('Invalid provider response.');
    return row as ProviderInfo;
  });
}
/** null while loading or when the list is unavailable. */
export function useTextProviders(api: Api, revision = 0) {
  const [state, setState] = useState<{ providers: ProviderInfo[] | null; failed: boolean }>({ providers: null, failed: false });
  useEffect(() => {
    const controller = new AbortController();
    void api('/api/ai/providers/', { signal: controller.signal }).then(value => setState({ providers: parseProviders(value), failed: false }))
      .catch(() => { if (!controller.signal.aborted) setState({ providers: null, failed: true }); });
    return () => controller.abort();
  }, [api, revision]);
  return state;
}

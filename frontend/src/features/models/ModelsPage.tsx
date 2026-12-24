import { useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { Api } from '../../services/api';
import { useTextProviders, type ProviderInfo } from './useTextProviders';
import { isNetworkCopy } from '../../workspace';
import './models.css';

const access = { local: 'Runs on your computer', free_tier: 'Free tier', trial: 'Free trial allowance', paid: 'Paid' } as const;
const notes: Record<string, string> = {
  gemini: 'Free requests are limited per day. Check the current limit in Google AI Studio.',
  groq: 'Free requests are limited per minute and per day for each model.',
  openrouter: 'Uses models marked free. Availability changes without notice.',
  mistral: 'The free plan needs a phone number. Its requests may be used for training unless you turn that off.',
  cohere: 'Trial keys allow 1,000 calls a month and are not for production use.',
  nvidia: 'Free for evaluation and prototyping with a developer account.',
  sambanova: 'Free use is limited to about 20 requests a day for each model.',
  claude: 'Uses prepaid credit from your Claude Console account.',
  openai: 'Every request is billed to your OpenAI account.',
};

function Setup({ provider }: { provider: ProviderInfo }) {
  const script = provider.id === 'openai' ? null : `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/configure-model-provider-secrets.ps1 -Only ${provider.id}`;
  return <details className="models-setup"><summary>{provider.configured ? ragText('Replace key') : ragText('Set up')}</summary>
    <ol>
      <li><a href={provider.key_url} target="_blank" rel="noreferrer">{ragText('Create a key with the provider')}</a></li>
      {script ? <li>{ragText('In PowerShell, from the project folder, run this and paste the key when asked. The key stays hidden.')}<code>{script}</code></li>
        : <li>{ragText('Save the key as the only line in this file.')}<code>secrets/{provider.secret}.txt</code></li>}
      <li>{ragText('Restart the services so Docker can hand them the new secret.')}<code>{isNetworkCopy
        ? 'powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Start -OnlineProviders On'
        : script ? 'docker compose -f docker-compose.yml -f docker-compose.model-providers.yml up -d --force-recreate backend celery-worker'
        : 'docker compose up -d --force-recreate backend celery-worker'}</code></li>
    </ol>
  </details>;
}

export function ModelsPage({ api }: { api: Api }) {
  const [revision, setRevision] = useState(0);
  const { providers, failed } = useTextProviders(api, revision);
  return <section className="models-page">
    <div className="page-heading"><div><h2>{ragText('Models')}</h2>
      <p>{ragText('Local models work without a key. Add a hosted provider only if you want one.')}</p></div>
      <button type="button" onClick={() => setRevision(value => value + 1)}>{ragText('Check again')}</button></div>
    <p className="app-callout">{ragText('Hosted providers receive your question and the matching passages from your documents. Keep private material on a local model.')}</p>
    {failed && <p role="alert">{ragText('The provider list could not be loaded. Check the connection and try again.')}</p>}
    {!providers && !failed && <p role="status">{ragText('Loading providers…')}</p>}
    {providers && <ul className="models-list">{providers.map(provider => <li key={provider.id}>
      <div className="models-name"><strong>{provider.label}</strong><code>{provider.model}</code></div>
      <div className="models-access"><span data-access={provider.access}>{ragText(access[provider.access])}</span>{notes[provider.id] && <p>{ragText(notes[provider.id])}</p>}</div>
      <div className="models-state"><span data-ready={provider.configured}>{provider.configured ? ragText('Ready') : ragText('No key')}</span>
        {provider.id !== 'ollama' && <Setup provider={provider}/>}</div>
    </li>)}</ul>}
    <p className="muted">{ragText('Keys are stored as Docker secrets on your computer. This page can see whether a key exists, never the key itself. Free allowances were checked in December 2026 and can change.')}</p>
  </section>;
}

import { ragText } from './../../ragLanguage';

import type { ChatEngine } from '../../types';
import { hostedTextOptions, type TextProvider } from '../../services/textProviders';
import { useTextProviders } from '../models/useTextProviders';
import type { Workspace } from '../../hooks/useWorkspace';

export function ChatToolbar({
    workspace
}: {
    workspace: Workspace;
}) {

    const {
        busy,
        engine,
        mode,
        provider,
        chatFiles,
        retrievalProfile, setRetrievalProfile,
        setEngine,
        setMode,
        setProvider,
        setChatFiles,
        setLangflowResult,
        setError,
    } = workspace;

    const { providers } = useTextProviders(workspace.api);
    // Leave every provider selectable when the setup list could not be loaded.
    const missing = (id: string) => providers?.some(row => row.id === id && !row.configured) ?? false;

    const isLlamaIndex = engine === 'llamaindex';

    const isLangflow = engine === 'langflow';

    const localOnly = isLlamaIndex || isLangflow || mode === 'advanced';

    function changeEngine(next: ChatEngine) {

        if (busy || next === engine) {
            return;
        }

        setRetrievalProfile('standard');
        setEngine(next);
        setError('');

        // Clear temporary Langflow response when
        // switching between frameworks.
        setLangflowResult(null);

        if (
            next === 'llamaindex' ||
            next === 'langflow' ||
            (!['custom', 'haystack'].includes(next) && hostedTextOptions.some(({ id }) => id === provider))
        ) {
            setProvider('ollama');
        }

        if (mode === 'advanced' && next !== 'langgraph') setMode('auto');

        if (next === 'langflow') {

            setMode('rag');

            // Langflow uses indexed Knowledge Base
            // documents, not direct chat attachments.
            setChatFiles([]);
        }
    }

    return (
        <div className="action">

            <label>
                {ragText("Provider")} <select
                    value={localOnly ? 'ollama' : provider}
                    disabled={busy || localOnly}
                    onChange={e => {
                        setRetrievalProfile('standard');
                        setProvider(e.target.value as TextProvider);
                    }}
                >
                    <option value="ollama">
                        {ragText("Ollama · Local")} </option>

                    {!localOnly && (
                        <option value="openai" disabled={missing('openai')}>
                            OpenAI{missing('openai') && ` (${ragText('no key')})`}
                        </option>
                    )}
                    {!localOnly && (engine === 'custom' || engine === 'haystack') && hostedTextOptions.map(({ id, label }) => (
                        <option key={id} value={id} disabled={missing(id)}>{label}{missing(id) && ` (${ragText('no key')})`}</option>
                    ))}
                </select>
            </label>

            <label>
                {ragText("Framework")} <select
                    value={engine}
                    disabled={busy}
                    onChange={e =>
                        changeEngine(
                            e.target.value as ChatEngine
                        )
                    }
                >
                    <option value="custom">
                        {ragText("Custom Python")} </option>

                    <option value="langchain">
                        LangChain
                    </option>

                    <option value="langgraph">
                        LangGraph
                    </option>

                    <option value="llamaindex">
                        LlamaIndex
                    </option>

                    <option value="langflow">
                        Langflow
                    </option>

                    <option value="haystack">
                        {ragText("Haystack")}
                    </option>
                </select>
            </label>

            <label>
                {ragText("Mode")} <select
                    value={isLangflow ? 'rag' : mode}
                    disabled={busy || isLangflow}
                    onChange={e => {
                        const next = e.target.value as 'auto' | 'rag' | 'agent' | 'advanced';
                        if (next === 'advanced' && chatFiles.length) {
                            setError('Remove selected attachments before entering Advanced Agent mode.');
                            return;
                        }
                        if (next === 'advanced') setProvider('ollama');
                        setError('');
                        setRetrievalProfile('standard');
                        setMode(next);
                    }}
                >

                    {!isLangflow && (
                        <option value="auto">
                            {ragText("Auto · Smart routing")} </option>
                    )}

                    <option value="rag">
                        {ragText("Standard RAG")} </option>

                    {!isLangflow && (
                        <option value="agent">
                            {ragText("Agentic · Read-only")} </option>
                    )}

                    {engine === 'langgraph' && <option value="advanced">{ragText("Advanced Agent · Experimental")}</option>}
                </select>
            </label>

            <label>
                {ragText("Retrieval profile")} <select value={retrievalProfile} disabled={busy}
                    onChange={e => setRetrievalProfile(e.target.value as typeof retrievalProfile)}>
                    <option value="standard">{ragText("Standard (existing)")}</option>
                    <option value="advanced" disabled={mode !== 'rag' || provider !== 'ollama' || !!chatFiles.length || !['custom','langchain','llamaindex'].includes(engine)}>{ragText("Advanced (grounded)")}</option>
                    <option value="deep" disabled={mode !== 'rag' || provider !== 'ollama' || !!chatFiles.length || !['custom','langchain','llamaindex'].includes(engine)}>{ragText("Deep (grounded)")}</option>
                    <option value="research" disabled={mode !== 'rag' || provider !== 'ollama' || !!chatFiles.length || !['custom','langchain','llamaindex'].includes(engine)}>{ragText("Research (compares documents)")}</option>
                </select>
            </label>
            {retrievalProfile === 'research' && <small className="muted">{ragText("Splits the question, searches each part and compares your documents. The answer appears only after its sources are checked.")}</small>}
            {retrievalProfile !== 'standard' && retrievalProfile !== 'research' && <small className="muted">{ragText("Owner-wide indexed documents only. Standalone questions; answer buffered until literal validation. Select Standard for attachments or other modes.")}</small>}
            {isLlamaIndex && (
                <small className="muted">
                    {ragText("LlamaIndex currently supports local Ollama inference only.")}
                </small>
            )}

            {isLangflow && (
                <small className="muted">
                    {ragText("Langflow uses local Ollama inference and authorized Knowledge Base documents. Responses are temporary and non-streaming.")}
                </small>
            )}

        </div>
    );
}

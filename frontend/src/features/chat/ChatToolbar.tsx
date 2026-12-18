
import type { ChatEngine } from '../../types';
import { hostedTextOptions, type TextProvider } from '../../services/textProviders';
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
            (next !== 'custom' && hostedTextOptions.some(({ id }) => id === provider))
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
                Provider

                <select
                    value={localOnly ? 'ollama' : provider}
                    disabled={busy || localOnly}
                    onChange={e => {
                        setRetrievalProfile('standard');
                        setProvider(e.target.value as TextProvider);
                    }}
                >
                    <option value="ollama">
                        Ollama &middot; Local
                    </option>

                    {!localOnly && (
                        <option value="openai">
                            OpenAI &middot; API
                        </option>
                    )}
                    {!localOnly && engine === 'custom' && hostedTextOptions.map(({ id, label }) => (
                        <option key={id} value={id}>{label}</option>
                    ))}
                </select>
            </label>

            <label>
                Framework

                <select
                    value={engine}
                    disabled={busy}
                    onChange={e =>
                        changeEngine(
                            e.target.value as ChatEngine
                        )
                    }
                >
                    <option value="custom">
                        Custom Python
                    </option>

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
                </select>
            </label>

            <label>
                Mode

                <select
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
                            Auto &middot; Smart routing
                        </option>
                    )}

                    <option value="rag">
                        Standard RAG
                    </option>

                    {!isLangflow && (
                        <option value="agent">
                            Agentic &middot; Read-only
                        </option>
                    )}

                    {engine === 'langgraph' && <option value="advanced">Advanced Agent · Experimental</option>}
                </select>
            </label>

            <label>
                Retrieval profile
                <select value={retrievalProfile} disabled={busy}
                    onChange={e => setRetrievalProfile(e.target.value as typeof retrievalProfile)}>
                    <option value="standard">Standard (existing)</option>
                    <option value="advanced" disabled={mode !== 'rag' || provider !== 'ollama' || !!chatFiles.length || !['custom','langchain','llamaindex'].includes(engine)}>Advanced (grounded)</option>
                    <option value="deep" disabled={mode !== 'rag' || provider !== 'ollama' || !!chatFiles.length || !['custom','langchain','llamaindex'].includes(engine)}>Deep (grounded)</option>
                </select>
            </label>
            {retrievalProfile !== 'standard' && <small className="muted">Owner-wide indexed documents only. Standalone questions; answer buffered until literal validation. Select Standard for attachments or other modes.</small>}
            {isLlamaIndex && (
                <small className="muted">
                    LlamaIndex currently supports
                    local Ollama inference only.
                </small>
            )}

            {isLangflow && (
                <small className="muted">
                    Langflow uses local Ollama inference
                    and authorized Knowledge Base documents.
                    Responses are temporary and non-streaming.
                </small>
            )}

        </div>
    );
}

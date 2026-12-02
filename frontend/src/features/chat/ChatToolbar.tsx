
import type { AIEngine } from '../../types';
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
        setEngine,
        setMode,
        setProvider,
    } = workspace;

    const isLlamaIndex = engine === 'llamaindex';

    function changeEngine(next: AIEngine) {
        setEngine(next);

        if (next === 'llamaindex') {
            setProvider('ollama');
        }
    }

    return (
        <div className="action">

            <label>
                Provider

                <select
                    value={isLlamaIndex ? 'ollama' : provider}
                    disabled={busy || isLlamaIndex}
                    onChange={e =>
                        setProvider(
                            e.target.value as 'ollama' | 'openai'
                        )
                    }
                >
                    <option value="ollama">
                        Ollama &middot; Local
                    </option>

                    {!isLlamaIndex && (
                        <option value="openai">
                            OpenAI &middot; API
                        </option>
                    )}
                </select>
            </label>

            <label>
                Framework

                <select
                    value={engine}
                    disabled={busy}
                    onChange={e =>
                        changeEngine(e.target.value as AIEngine)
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
                </select>
            </label>

            <label>
                Mode

                <select
                    value={mode}
                    disabled={busy}
                    onChange={e =>
                        setMode(
                            e.target.value as 'auto' | 'rag' | 'agent'
                        )
                    }
                >
                    <option value="auto">
                        Auto &middot; Smart routing
                    </option>

                    <option value="rag">
                        Standard RAG
                    </option>

                    <option value="agent">
                        Agentic &middot; Read-only
                    </option>
                </select>
            </label>

            {isLlamaIndex && (
                <small className="muted">
                    LlamaIndex currently supports
                    local Ollama inference only.
                </small>
            )}

        </div>
    );
}

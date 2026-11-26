import type { AIEngine } from '../../types';
import type { Workspace } from '../../hooks/useWorkspace';
export function ChatToolbar({ workspace }: {
    workspace: Workspace;
}) {
    const { busy, engine, mode, provider, setEngine, setMode, setProvider } = workspace;
    return (<div className="action">
        <label>Provider <select value={provider} disabled={busy} onChange={e => setProvider(e.target.value as 'ollama' | 'openai')}>
            <option value="ollama">Ollama · Local</option>
            <option value="openai">OpenAI · API</option>
          </select>
        </label>
        <label>Framework <select value={engine} disabled={busy} onChange={e => setEngine(e.target.value as AIEngine)}>
            <option value="custom">Custom Python</option>
            <option value="langchain">LangChain</option>
            <option value="langgraph">LangGraph</option>
          </select>
        </label>
        <label>Mode <select value={mode} disabled={busy} onChange={e => setMode(e.target.value as 'auto' | 'rag' | 'agent')}>
            <option value="auto">Auto · Smart routing</option>
            <option value="rag">Standard RAG</option>
            <option value="agent">Agentic · Read-only</option>
          </select>
        </label>
      </div>);
}

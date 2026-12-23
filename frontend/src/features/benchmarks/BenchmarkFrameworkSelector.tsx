import { ragText } from './../../ragLanguage';
import type { BenchmarkEngine, BenchmarkOrder } from '../../types';

export const engineLabels: Record<BenchmarkEngine, string> = {
    custom: 'Custom Python',
    langchain: 'LangChain',
    langgraph: 'LangGraph',
    llamaindex: 'LlamaIndex',
    langflow: 'Langflow',
};

const available: BenchmarkEngine[] = [
    'custom',
    'langchain',
    'langgraph',
    'llamaindex',
    'langflow',
];

type Props = {
    engines: BenchmarkEngine[];
    setEngines: (engines: BenchmarkEngine[]) => void;
    order: BenchmarkOrder;
    setOrder: (order: BenchmarkOrder) => void;
    running: boolean;
};

export function BenchmarkFrameworkSelector({ engines, setEngines, order, setOrder, running }: Props) {
    return <div className="benchmark-selection">
        <strong>{ragText("Frameworks to compare")}</strong>
        <div className="benchmark-options">
            {available.map(engine => <label className="benchmark-checkbox" key={engine}>
                <input type="checkbox" checked={engines.includes(engine)} disabled={running}
                    onChange={e => setEngines(e.target.checked ? [...engines, engine] : engines.filter(x => x !== engine))} />
                {ragText(String(engineLabels[engine] ?? ""))}
                {engine === 'langflow' && <small className="benchmark-engine-note">{ragText("Non-streaming")}</small>}
            </label>)}
        </div>
        {engines.includes('langflow') && <p className="muted">{ragText("Langflow requires the backend integration and benchmark flags to be enabled. The server validates availability.")}</p>}
        {engines.length < 2 && <p className="muted">{ragText("Select at least two frameworks.")}</p>}
        <label className="benchmark-label">{ragText("Execution order")}</label>
        <select value={order} disabled={running} onChange={e => setOrder(e.target.value as BenchmarkOrder)}>
            <option value="normal">{ragText("Default order")}</option>
            <option value="reverse">{ragText("Reverse order")}</option>
            <option value="random">{ragText("Randomized order")}</option>
        </select>
        <p className="muted">{ragText("Frameworks execute sequentially. Actual order is shown with the results.")}</p>
    </div>;
}
